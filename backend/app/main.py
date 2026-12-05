from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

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
from app.core.metrics import PrometheusHTTPMiddleware, metrics_response

app = FastAPI(
    title="SYNTHFORGE API",
    version="0.2.0",
    description=(
        "Enterprise Synthetic Data Generation "
        "and Privacy Evaluation Platform"
    ),
)

app.add_middleware(PrometheusHTTPMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    }


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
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
