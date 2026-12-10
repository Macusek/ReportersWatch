from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .auth import audit, identity, login, require_csrf, session_response
from .config import Settings
from .database import check_database, create_database
from .http_safety import HttpSafetyMiddleware
from .importer import import_job, verified_tmpfs
from .lifecycle import expired
from .models import AuthSession, JobStatus, MediaJob, Role
from .preview import draft_preview, require_review
from .queueing import enqueue_job
from .schemas import (
    ContractResponse,
    HealthResponse,
    JobListResponse,
    JobResponse,
    LoginRequest,
    ReporterProfile,
    ReporterProfilesResponse,
    ReviewResponse,
    SessionResponse,
)
from .security import token_hash

SESSION_COOKIE = APIKeyCookie(name="rw_session", scheme_name="SessionCookie", auto_error=False)
AUTH_ERRORS = {
    401: {"description": "Session missing or expired"},
    503: {"description": "Local service unavailable"},
}
MUTATION_ERRORS = {
    **AUTH_ERRORS,
    403: {"description": "Role or CSRF denied"},
    422: {"description": "Invalid media or request"},
    429: {"description": "Import or login limit"},
    413: {"description": "Request too large"},
}
CSRF_PARAMETER = {
    "name": "X-CSRF-Token",
    "in": "header",
    "required": True,
    "schema": {"type": "string"},
    "description": "Token returned by login/me",
}


def job_response(job: MediaJob) -> JobResponse:
    return JobResponse(
        id=job.id,
        status=job.status,
        selected_features=job.selected_features,
        reporter_profile_id=job.reporter_profile_id,
        created_at=job.created_at,
        expires_at=job.expires_at,
        version=job.version,
        metadata=job.media_metadata,
        status_history=job.status_history or [],
        preview_available=(
            job.status == JobStatus.IN_REVIEW
            and bool(job.draft_object_key)
            and bool(job.review_report)
            and not expired(job)
        ),
        processing_error=job.processing_error,
    )


def create_app(
    settings: Settings | None = None,
    database_check: Callable[[], bool] | None = None,
    temp_safety_check: Callable[[Path], bool] | None = None,
    enqueue: Callable[[Settings, str], None] | None = None,
) -> FastAPI:
    config = settings or Settings()
    if temp_safety_check is not None and config.env != "test":
        raise ValueError("Temporary buffer verification can only be injected in tests")
    if enqueue is not None and config.env != "test":
        raise ValueError("Queue override is available only in tests")
    engine = create_database(config)
    probe = database_check or (lambda: check_database(engine))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if config.enable_dev_accounts:
            from .dev_accounts import seed_accounts

            with Session(engine) as db:
                seed_accounts(config, db)
        yield
        engine.dispose()

    application = FastAPI(
        title="ReportersWatch API",
        version="0.3.0",
        lifespan=lifespan,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
        max_body_size=config.max_upload_bytes + 65536,
        description=(
            "Academic prototype. MFA, queued processing and protected draft review. No export."
        ),
    )
    application.state.engine = engine
    application.state.settings = config
    application.add_middleware(HttpSafetyMiddleware)

    @application.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError):
        # Pydantic errors may contain submitted passwords/TOTP. Never echo input.
        return JSONResponse(status_code=422, content={"detail": "Nieprawidłowe dane żądania."})

    @application.exception_handler(Exception)
    async def unexpected_error(_: Request, error: Exception):
        return JSONResponse(
            status_code=503, content={"detail": "Usługa jest chwilowo niedostępna."}
        )

    def database_session():
        with Session(engine) as db:
            yield db

    def health_status():
        available = probe()
        return HealthResponse(
            status="ok" if available else "degraded", db="ok" if available else "unavailable"
        )

    @application.get("/health", response_model=HealthResponse, tags=["diagnostics"])
    def health():
        return health_status()

    @application.get(
        "/ready",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
        tags=["diagnostics"],
    )
    def ready(response: Response):
        status = health_status()
        if status.db != "ok":
            response.status_code = 503
        return status

    @application.post(
        "/auth/login", response_model=SessionResponse, tags=["auth"], responses=MUTATION_ERRORS
    )
    def auth_login(
        body: LoginRequest,
        request: Request,
        response: Response,
        db: Session = Depends(database_session),
    ):
        try:
            token, user = login(
                db, config, body, request.client.host if request.client else "unknown"
            )
        except ValueError:
            raise HTTPException(
                503, "Lokalna konfiguracja bezpieczeństwa jest niedostępna."
            ) from None
        response.set_cookie(
            "rw_session",
            token,
            max_age=config.session_seconds,
            httponly=True,
            secure=False,
            samesite="strict",
            path="/",
        )
        response.headers["Cache-Control"] = "no-store"
        return session_response(user, token, config)

    @application.get(
        "/auth/me",
        response_model=SessionResponse,
        tags=["auth"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=AUTH_ERRORS,
    )
    def me(request: Request, response: Response, db: Session = Depends(database_session)):
        user, token = identity(request, db)
        response.headers["Cache-Control"] = "no-store"
        return session_response(user, token, config)

    @application.post(
        "/auth/logout",
        status_code=204,
        tags=["auth"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=MUTATION_ERRORS,
        openapi_extra={"parameters": [CSRF_PARAMETER]},
    )
    def logout(request: Request, response: Response, db: Session = Depends(database_session)):
        user, token = identity(request, db)
        require_csrf(request, token, config)
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash(token)))
        audit(db, "LOGOUT", "SUCCESS", user.id)
        db.commit()
        response.delete_cookie("rw_session", path="/", httponly=True, samesite="strict")

    @application.get(
        "/reporter-profiles",
        response_model=ReporterProfilesResponse,
        tags=["profiles"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=AUTH_ERRORS,
    )
    def profiles(request: Request, db: Session = Depends(database_session)):
        identity(request, db)
        return ReporterProfilesResponse(items=[ReporterProfile()], total=1)

    @application.get(
        "/jobs",
        response_model=JobListResponse,
        tags=["jobs"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=AUTH_ERRORS,
    )
    def jobs(request: Request, db: Session = Depends(database_session)):
        user, _ = identity(request, db)
        statement = select(MediaJob).order_by(MediaJob.created_at.desc())
        if user.role != Role.ADMIN:
            statement = statement.where(MediaJob.owner_id == user.id)
        items = [job_response(job) for job in db.scalars(statement)]
        return JobListResponse(items=items, total=len(items))

    @application.get(
        "/jobs/{job_id}",
        response_model=JobResponse,
        tags=["jobs"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses={**AUTH_ERRORS, 404: {"description": "Job unavailable"}},
    )
    def get_job(job_id: UUID, request: Request, db: Session = Depends(database_session)):
        user, _ = identity(request, db)
        job = db.get(MediaJob, job_id)
        if job is None or (user.role != Role.ADMIN and user.id != job.owner_id):
            audit(db, "JOB_READ", "DENIED", user.id, job_id)
            db.commit()
            raise HTTPException(404, "Zadanie nie istnieje lub jest niedostępne.")
        return job_response(job)

    def authorized_job(job_id: UUID, request: Request, db: Session) -> MediaJob:
        user, _ = identity(request, db)
        job = db.get(MediaJob, job_id)
        if job is None or (user.role != Role.ADMIN and user.id != job.owner_id):
            raise HTTPException(404, "Zadanie nie istnieje lub jest niedostępne.")
        return job

    review_errors = {
        **AUTH_ERRORS,
        404: {"description": "Job unavailable"},
        409: {"description": "Draft unavailable"},
        410: {"description": "Retention expired"},
    }

    @application.get(
        "/jobs/{job_id}/review",
        response_model=ReviewResponse,
        tags=["review"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=review_errors,
    )
    def review(job_id: UUID, request: Request, db: Session = Depends(database_session)):
        job = authorized_job(job_id, request, db)
        require_review(job)
        return ReviewResponse(
            **job.review_report,
            job_id=job.id,
            version=job.version,
            preview_url=f"/jobs/{job.id}/preview",
        )

    @application.get(
        "/jobs/{job_id}/preview",
        tags=["review"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses={
            **review_errors,
            206: {"description": "Single byte range"},
            416: {"description": "Invalid byte range"},
        },
        openapi_extra={
            "parameters": [
                {"name": "Range", "in": "header", "required": False, "schema": {"type": "string"}}
            ]
        },
    )
    def preview(job_id: UUID, request: Request, db: Session = Depends(database_session)):
        job = authorized_job(job_id, request, db)
        return draft_preview(request, db, job, config, temp_safety_check or verified_tmpfs)

    multipart_schema = {
        "parameters": [CSRF_PARAMETER],
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file", "features"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "features": {
                                "type": "array",
                                "minItems": 1,
                                "items": {"type": "string", "enum": ["FACE", "TEXT", "VOICE"]},
                            },
                            "reporter_profile_id": {"type": "string", "enum": ["demo-reporter"]},
                        },
                    }
                }
            },
        },
    }

    @application.post(
        "/jobs",
        response_model=JobResponse,
        status_code=201,
        tags=["jobs"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=MUTATION_ERRORS,
        openapi_extra=multipart_schema,
    )
    async def upload(request: Request, db: Session = Depends(database_session)):
        user, token = identity(request, db)
        require_csrf(request, token, config)
        if user.role not in (Role.EDITOR, Role.ADMIN):
            audit(db, "IMPORT", "DENIED", user.id)
            db.commit()
            raise HTTPException(403, "Ta rola nie może importować materiałów.")
        job = await import_job(
            request, db, user, config, temp_safety_check or verified_tmpfs, enqueue or enqueue_job
        )
        return job_response(job)

    @application.get("/contract", response_model=ContractResponse, tags=["contract"])
    def contract():
        return ContractResponse(roles=list(Role), statuses=list(JobStatus))

    return application


app = create_app()
