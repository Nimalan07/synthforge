from contextlib import asynccontextmanager
import logging
import secrets

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1 import (
    auth,
    comparison,
    copilot,
    datasets,
    dp_synthesis,
    evaluation,
    health,
    jobs,
    mlops,
    organizations,
    preprocessing,
    privacy,
    profiling,
    projects,
    synthesis,
    users,
    utility,
)
from app.core.config import settings
from app.core.csrf import CSRFMiddleware
from app.core.database import engine
from app.core.metrics import PrometheusHTTPMiddleware, metrics_response
from app.core.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        yield
    finally:
        logger.info("Shutting down SYNTHFORGE API; disposing database engine pool")
        engine.dispose()


app = FastAPI(
    title="SYNTHFORGE API",
    version="0.2.0",
    description=(
        "Enterprise Synthetic Data Generation "
        "and Privacy Evaluation Platform"
    ),
    lifespan=lifespan,
)

app.add_middleware(PrometheusHTTPMiddleware)
app.add_middleware(CSRFMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.normalized_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.ALLOWED_HOSTS)
app.add_middleware(SecurityHeadersMiddleware)


@app.exception_handler(SQLAlchemyError)
def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    return JSONResponse(
        status_code=503,
        content={"detail": "Database service temporarily unavailable"},
    )


@app.get("/")
def root():
    return {
        "message": "Welcome to SYNTHFORGE",
        "status": "running",
    }


@app.get("/api/v1/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": "0.2.0",
        "demo_mode": settings.DEMO_MODE,
    }


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics(request: Request):
    configured_token = settings.METRICS_AUTH_TOKEN.strip()
    is_prod = settings.APP_ENV.strip().lower() == "production"
    if configured_token or is_prod:
        if not configured_token:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Metrics authentication is not configured",
            )
        auth_header = request.headers.get("authorization") or ""
        if not auth_header.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Metrics scrape authentication required",
            )
        provided = auth_header[7:].strip()
        if not secrets.compare_digest(provided, configured_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid metrics scrape token",
            )
    return metrics_response()


app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(organizations.router, prefix="/api/v1")
app.include_router(projects.router, prefix="/api/v1")
app.include_router(datasets.router, prefix="/api/v1")
app.include_router(profiling.router, prefix="/api/v1")
app.include_router(preprocessing.router, prefix="/api/v1")
app.include_router(synthesis.router, prefix="/api/v1")
app.include_router(evaluation.router, prefix="/api/v1")
app.include_router(utility.router, prefix="/api/v1")
app.include_router(privacy.router, prefix="/api/v1")
app.include_router(comparison.router, prefix="/api/v1")
app.include_router(dp_synthesis.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(mlops.router, prefix="/api/v1")
app.include_router(copilot.router, prefix="/api/v1")
