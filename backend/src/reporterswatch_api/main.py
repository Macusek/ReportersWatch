from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Response

from .config import Settings
from .database import check_database, create_database
from .models import JobStatus, Role
from .schemas import ContractResponse, HealthResponse, JobListResponse


def create_app(
    settings: Settings | None = None, database_check: Callable[[], bool] | None = None
) -> FastAPI:
    config = settings or Settings()
    engine = create_database(config) if database_check is None else None
    probe = database_check or (lambda: check_database(engine))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        if engine is not None:
            engine.dispose()

    application = FastAPI(
        title="ReportersWatch API",
        version="0.1.0",
        description=(
            "Sprint 1 foundation. No authentication, upload, anonymization or export. "
            "Jobs endpoint returns only an empty demonstration list."
        ),
        lifespan=lifespan,
    )

    def health_status() -> HealthResponse:
        available = probe()
        return HealthResponse(
            status="ok" if available else "degraded", db="ok" if available else "unavailable"
        )

    @application.get("/health", response_model=HealthResponse, tags=["diagnostics"])
    def health(status: Annotated[HealthResponse, Depends(health_status)]) -> HealthResponse:
        return status

    @application.get(
        "/ready",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
        tags=["diagnostics"],
    )
    def ready(
        response: Response, status: Annotated[HealthResponse, Depends(health_status)]
    ) -> HealthResponse:
        if status.db != "ok":
            response.status_code = 503
        return status

    @application.get("/jobs", response_model=JobListResponse, tags=["demo"])
    def jobs() -> JobListResponse:
        """Empty synthetic shell. Must gain MFA/RBAC before returning real jobs."""
        return JobListResponse(items=[], total=0)

    @application.get("/contract", response_model=ContractResponse, tags=["contract"])
    def contract() -> ContractResponse:
        return ContractResponse(roles=list(Role), statuses=list(JobStatus))

    return application


app = create_app()
