from fastapi import FastAPI

from app.api.v1 import (
    datasets,
    evaluation,
    health,
    organizations,
    preprocessing,
    profiling,
    projects,
    synthesis,
    users,
)
from app.core.config import settings

app = FastAPI(
    title="SYNTHFORGE API",
    version="0.2.0",
    description=(
        "Enterprise Synthetic Data Generation "
        "and Privacy Evaluation Platform"
    ),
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


app.include_router(health.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(organizations.router, prefix="/api/v1")
app.include_router(projects.router, prefix="/api/v1")
app.include_router(datasets.router, prefix="/api/v1")
app.include_router(profiling.router, prefix="/api/v1")
app.include_router(preprocessing.router, prefix="/api/v1")
app.include_router(synthesis.router, prefix="/api/v1")
app.include_router(evaluation.router, prefix="/api/v1")
