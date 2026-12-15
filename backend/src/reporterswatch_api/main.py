import asyncio
import hmac
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from media_core.diagnostics import MediaErrorCode
from media_core.models import TimeRange
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .auth import audit, identity, login, require_csrf, session_response, synthetic_clip_allowed
from .config import Settings
from .database import check_database, create_database
from .diagnostics import (
    LEGACY_REVIEW_MESSAGE,
    MediaRequestError,
    legacy_fail_safe_override,
    require_protected_draft,
    stored_diagnostic,
)
from .editorial import approve, correct, current_job, export_grant, recovery_mfa
from .http_safety import HttpSafetyMiddleware
from .importer import import_job, verified_tmpfs
from .lifecycle import expired
from .manual_verification import justification, make_receipt, validate_decision, validate_scope
from .models import AuthSession, JobStatus, MediaJob, RetentionPolicy, Role
from .preview import draft_preview, require_review
from .queueing import enqueue_job
from .retention import retention_seconds, sweep_expired
from .schemas import (
    ApproveRequest,
    CodedMediaErrorResponse,
    ContractResponse,
    CorrectionRequest,
    HealthResponse,
    JobListResponse,
    JobResponse,
    LoginRequest,
    RecoveryRequest,
    ReporterProfile,
    ReporterProfilesResponse,
    RetentionResponse,
    ReviewResponse,
    SessionResponse,
    UncertaintyDecisionRequest,
    UncertaintyPreviewRequest,
    VersionRequest,
)
from .security import key_bytes, token_hash
from .worker_status import AdapterReadiness, job_stage, readiness
from .workflow import job_lock, statistics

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
    unsafe_legacy = legacy_fail_safe_override(job)
    error_code, error_message = stored_diagnostic(job.processing_error)
    ready = job.status in (JobStatus.IN_REVIEW, JobStatus.APPROVED, JobStatus.EXPORTED)
    if unsafe_legacy and ready:
        error_code, error_message = MediaErrorCode.FAIL_SAFE_MASK_PROTECTED, LEGACY_REVIEW_MESSAGE
    draft_available = (
        ready
        and bool(job.draft_object_key)
        and bool(job.review_report)
        and not expired(job)
        and not unsafe_legacy
    )
    export_available = (
        draft_available
        and job.approved_version == job.version
        and job.status in (JobStatus.APPROVED, JobStatus.EXPORTED)
    )
    return JobResponse(
        id=job.id,
        display_name=None if expired(job) or job.status == JobStatus.EXPIRED else job.display_name,
        status=job.status,
        selected_features=job.selected_features,
        reporter_profile_id=job.reporter_profile_id,
        created_at=job.created_at,
        expires_at=job.expires_at,
        version=job.version,
        metadata=job.media_metadata,
        status_history=job.status_history or [],
        preview_available=draft_available,
        processing_error=error_message,
        processing_error_code=error_code,
        approved_version=job.approved_version,
        export_available=export_available,
        warning=(
            "Bieżąca wersja jest zatwierdzona do eksportu."
            if export_available
            else "Eksport wymaga bezpiecznego wyniku i akceptacji bieżącej wersji."
        ),
        statistics=statistics(job),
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
        if config.enable_test_account:
            from .auth import seed_test_account

            with Session(engine) as db:
                seed_test_account(db)
        if config.enable_dev_accounts:
            from .dev_accounts import seed_accounts

            with Session(engine) as db:
                seed_accounts(config, db)
        stop = asyncio.Event()

        async def sweep_loop():
            from starlette.concurrency import run_in_threadpool

            while not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=2)
                except TimeoutError:
                    try:
                        await run_in_threadpool(sweep_expired, config)
                    except Exception:
                        pass

        task = asyncio.create_task(sweep_loop()) if config.env == "dev" else None
        try:
            yield
        finally:
            stop.set()
            if task:
                await task
            engine.dispose()

    application = FastAPI(
        title="ReportersWatch API",
        version="0.4.0",
        lifespan=lifespan,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
        max_body_size=config.max_upload_bytes + 65536,
        description=(
            "Academic beta. MFA, local encrypted versioned review, approval, export and recovery."
        ),
    )
    application.state.engine = engine
    application.state.settings = config
    application.add_middleware(HttpSafetyMiddleware)

    @application.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError):
        # Pydantic errors may contain submitted passwords/TOTP. Never echo input.
        return JSONResponse(status_code=422, content={"detail": "Nieprawidłowe dane żądania."})

    @application.exception_handler(MediaRequestError)
    async def coded_media_error(_: Request, error: MediaRequestError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail, "code": error.code.value},
        )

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

    @application.get("/auth/test-mode", tags=["auth"])
    def auth_test_mode(request: Request) -> dict[str, bool]:
        from .auth import test_mode

        return {"enabled": test_mode(config, request)}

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
                db, config, body, request.client.host if request.client else "unknown", request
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
        return session_response(user, token, config).model_copy(
            update={"synthetic_clip_review": synthetic_clip_allowed(config, request, user)}
        )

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
        return session_response(user, token, config).model_copy(
            update={"synthetic_clip_review": synthetic_clip_allowed(config, request, user)}
        )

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
        "/adapters",
        response_model=AdapterReadiness,
        tags=["diagnostics"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=AUTH_ERRORS,
    )
    def adapters(request: Request, db: Session = Depends(database_session)):
        identity(request, db)
        return readiness(config)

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
        if user.role == Role.EDITOR:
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
        if job is None or (user.role == Role.EDITOR and user.id != job.owner_id):
            audit(db, "JOB_READ", "DENIED", user.id, job_id)
            db.commit()
            raise HTTPException(404, "Zadanie nie istnieje lub jest niedostępne.")
        response = job_response(job)
        if job.status == JobStatus.PROCESSING and config.require_worker_readiness:
            response.processing_stage = job_stage(config, job)
        return response

    def authorized_job(job_id: UUID, request: Request, db: Session) -> MediaJob:
        user, _ = identity(request, db)
        job = db.get(MediaJob, job_id)
        if user.role == Role.ORIGINAL_RECOVERY:
            raise HTTPException(403, "Ta rola nie ma dostępu do wyników redakcyjnych.")
        if job is None or (user.role != Role.ADMIN and user.id != job.owner_id):
            raise HTTPException(404, "Zadanie nie istnieje lub jest niedostępne.")
        return job

    review_errors = {
        **AUTH_ERRORS,
        404: {"description": "Job unavailable"},
        409: {"description": "Draft unavailable", "model": CodedMediaErrorResponse},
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
            corrections=job.mask_corrections or [],
            manual_verifications=job.manual_verifications or [],
            statistics=statistics(job),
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

    def mutation_user(request, db, action):
        user, token = identity(request, db)
        try:
            require_csrf(request, token, config)
        except HTTPException:
            audit(db, action, "CSRF_DENIED", user.id)
            db.commit()
            raise
        return user

    def editable_job(job_id, request, db, action):
        user = mutation_user(request, db, action)
        if user.role == Role.ORIGINAL_RECOVERY:
            audit(db, action, "ROLE_DENIED", user.id, job_id)
            db.commit()
            raise HTTPException(403, "Ta rola nie może wykonywać operacji redakcyjnych.")
        job = current_job(db, job_id, user)
        if user.role != Role.ADMIN and job.owner_id != user.id:
            audit(db, action, "OWNER_DENIED", user.id, job.id)
            db.commit()
            raise HTTPException(404, "Zadanie jest niedostępne.")
        return user, job

    workflow_errors = {
        **MUTATION_ERRORS,
        422: {**MUTATION_ERRORS[422], "model": CodedMediaErrorResponse},
        409: {"description": "Version/state conflict", "model": CodedMediaErrorResponse},
        410: {"description": "Retention expired"},
        404: {"description": "Job unavailable"},
    }
    mutation_spec = {"parameters": [CSRF_PARAMETER]}

    def enqueue_corrected(db, job, user):
        try:
            (enqueue or enqueue_job)(config, str(job.id))
        except Exception:
            db.refresh(job)
            if job.status == JobStatus.QUEUED:
                from .lifecycle import transition

                transition(
                    job, JobStatus.FAILED, "Kolejka jest niedostępna. Wynik jest zablokowany."
                )
                audit(db, "QUEUE", "FAILED", user.id, job.id)
                db.commit()
        db.refresh(job)
        return job_response(job)

    @application.post(
        "/jobs/{job_id}/uncertainty/preview",
        tags=["editorial"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
        response_class=Response,
    )
    def uncertainty_preview(
        job_id: UUID,
        body: UncertaintyPreviewRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        with job_lock(job_id):
            user, job = editable_job(job_id, request, db, "UNCERTAINTY_PREVIEW")
            validate_scope(job, body)
            reason = justification(body.reason)
            synthetic = synthetic_clip_allowed(config, request, user)
            if synthetic:
                details = {
                    "authentication": "ISOLATED_UAT",
                    "reason_digest": hmac.digest(
                        key_bytes(config),
                        b"uncertainty-preview-reason:" + reason.encode(),
                        "sha256",
                    ).hex(),
                }
            else:
                if body.totp is None:
                    raise HTTPException(422, "Wpisz świeży kod TOTP.")
                details = recovery_mfa(db, user, job, body, config, action="UNCERTAINTY_PREVIEW")
            details.update(version=job.version, start_ms=body.start_ms, end_ms=body.end_ms)

            def granted():
                audit(db, "UNCERTAINTY_PREVIEW", "SUCCESS", user.id, job.id, details=details)
                db.commit()

            response = draft_preview(
                request,
                db,
                job,
                config,
                temp_safety_check or verified_tmpfs,
                original=True,
                original_clip=TimeRange(start_ms=body.start_ms, end_ms=body.end_ms),
                on_ready=granted,
            )
            response.headers["X-Review-Receipt"] = make_receipt(
                config, job, body, request.cookies["rw_session"]
            )
            return response

    @application.post(
        "/jobs/{job_id}/uncertainty/resolve",
        response_model=JobResponse,
        tags=["editorial"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
    )
    def uncertainty_resolve(
        job_id: UUID,
        body: UncertaintyDecisionRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        with job_lock(job_id):
            user, job = editable_job(job_id, request, db, "UNCERTAINTY_RESOLVE")
            synthetic = synthetic_clip_allowed(config, request, user)
            if not user.mfa_enabled and not synthetic:
                raise HTTPException(403, "Ręczna weryfikacja wymaga konta MFA.")
            decision = validate_decision(config, job, body, request.cookies["rw_session"])
            reason = justification(body.reason)
            audit_decision(db, job, user, synthetic, decision, body.decision, reason)
            correct(
                db,
                job,
                CorrectionRequest(version=body.version, masks=job.mask_corrections or []),
                user.id,
                manual_verifications=(decision,),
            )
            return enqueue_corrected(db, job, user)

    def audit_decision(db, job, user, synthetic, decision, operation, reason):
        audit(
            db,
            "UNCERTAINTY_RESOLVE",
            "QUEUED",
            user.id,
            job.id,
            details={
                "version": job.version + 1,
                "start_ms": decision.start_ms,
                "end_ms": decision.end_ms,
                "decision": operation,
                "box_count": len(decision.boxes) + len(decision.timed_boxes),
                "authentication": "ISOLATED_UAT" if synthetic else "MFA",
                "reason_digest": hmac.digest(
                    key_bytes(config), b"uncertainty-decision:" + reason.encode(), "sha256"
                ).hex(),
            },
        )

    @application.post(
        "/jobs/{job_id}/corrections",
        response_model=JobResponse,
        tags=["editorial"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
    )
    def corrections(
        job_id: UUID,
        body: CorrectionRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        with job_lock(job_id):
            user, job = editable_job(job_id, request, db, "CORRECTION")
            decisions = []
            if body.protected_changes:
                synthetic = synthetic_clip_allowed(config, request, user)
                if not user.mfa_enabled and not synthetic:
                    raise HTTPException(403, "Ręczna weryfikacja wymaga konta MFA.")
                if body.protected_acknowledged is not True or body.protected_reason is None:
                    raise HTTPException(422, "Potwierdź i uzasadnij wszystkie zmiany ochrony.")
                reason = justification(body.protected_reason)
                for change in body.protected_changes:
                    decisions.append(
                        validate_decision(
                            config,
                            job,
                            change,
                            request.cookies["rw_session"],
                            version=body.version,
                            staged=decisions,
                        )
                    )
                for change, decision in zip(body.protected_changes, decisions, strict=True):
                    audit_decision(db, job, user, synthetic, decision, change.decision, reason)
            correct(db, job, body, user.id, manual_verifications=decisions)
            return enqueue_corrected(db, job, user)

    @application.post(
        "/jobs/{job_id}/approve",
        response_model=JobResponse,
        tags=["editorial"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
    )
    def approval(
        job_id: UUID,
        body: ApproveRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        with job_lock(job_id):
            user, job = editable_job(job_id, request, db, "APPROVAL")
            return job_response(approve(db, job, body, user.id))

    @application.post(
        "/jobs/{job_id}/export",
        tags=["editorial"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
    )
    def export(
        job_id: UUID,
        body: VersionRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        lock = job_lock(job_id)
        lock.acquire()
        handed_off = False
        try:
            user, job = editable_job(job_id, request, db, "EXPORT")
            require_review(job)
            require_protected_draft(job)
            if (
                job.version != body.version
                or job.approved_version != body.version
                or job.status not in (JobStatus.APPROVED, JobStatus.EXPORTED)
            ):
                audit(db, "EXPORT", "DENIED", user.id, job.id, details={"version": body.version})
                db.commit()
                raise HTTPException(409, "Eksport wymaga akceptacji bieżącej wersji.")
            response = draft_preview(
                request,
                db,
                job,
                config,
                temp_safety_check or verified_tmpfs,
                attachment=True,
                expected_version=body.version,
                on_ready=lambda: export_grant(db, job, body.version, user.id),
                after_cleanup=lock.release,
            )
            handed_off = True
            return response
        finally:
            if not handed_off:
                lock.release()

    @application.post(
        "/jobs/{job_id}/recover",
        tags=["recovery"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=workflow_errors,
        openapi_extra=mutation_spec,
    )
    def recover(
        job_id: UUID,
        body: RecoveryRequest,
        request: Request,
        db: Session = Depends(database_session),
    ):
        user = mutation_user(request, db, "RECOVER")
        try:
            job = current_job(db, job_id, user)
        except HTTPException as error:
            audit(
                db,
                "RECOVER",
                "ACCESS_DENIED",
                user.id,
                job_id,
                details={"status": error.status_code},
            )
            db.commit()
            raise
        if user.role == Role.EDITOR and job.owner_id != user.id:
            audit(db, "RECOVER", "OWNER_DENIED", user.id, job.id)
            db.commit()
            raise HTTPException(404, "Zadanie jest niedostępne.")
        details = recovery_mfa(db, user, job, body, config)

        def granted():
            audit(db, "RECOVER", "SUCCESS", user.id, job.id, details=details)
            db.commit()

        return draft_preview(
            request,
            db,
            job,
            config,
            temp_safety_check or verified_tmpfs,
            original=True,
            attachment=True,
            on_ready=granted,
        )

    @application.get(
        "/settings/retention",
        response_model=RetentionResponse,
        tags=["settings"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=AUTH_ERRORS,
    )
    def get_retention(request: Request, db: Session = Depends(database_session)):
        identity(request, db)
        seconds = retention_seconds(db, config.retention_seconds)
        db.commit()
        return RetentionResponse(seconds=seconds)

    @application.put(
        "/settings/retention",
        response_model=RetentionResponse,
        tags=["settings"],
        dependencies=[Depends(SESSION_COOKIE)],
        responses=MUTATION_ERRORS,
        openapi_extra=mutation_spec,
    )
    def put_retention(
        body: RetentionResponse, request: Request, db: Session = Depends(database_session)
    ):
        user = mutation_user(request, db, "RETENTION_POLICY")
        if user.role != Role.ADMIN:
            audit(db, "RETENTION_POLICY", "ROLE_DENIED", user.id)
            db.commit()
            raise HTTPException(403, "Tylko administrator zmienia retencję.")
        retention_seconds(db, config.retention_seconds)
        policy = db.scalar(
            select(RetentionPolicy)
            .where(RetentionPolicy.id == 1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        previous = policy.seconds
        policy.seconds = body.seconds
        audit(
            db,
            "RETENTION_POLICY",
            "SUCCESS",
            user.id,
            details={"before": previous, "seconds": body.seconds},
        )
        db.commit()
        return body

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
        responses={
            **MUTATION_ERRORS,
            **{
                status: {**MUTATION_ERRORS[status], "model": CodedMediaErrorResponse}
                for status in (413, 422, 503)
            },
        },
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
