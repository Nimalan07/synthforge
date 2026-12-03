from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import (
    comparison,
    datasets,
    dp_synthesis,
    evaluation,
    health,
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

app = FastAPI(
    title="SYNTHFORGE API",
    version="0.2.0",
    description=(
        "Enterprise Synthetic Data Generation "
        "and Privacy Evaluation Platform"
    ),
)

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
app.include_router(utility.router, prefix="/api/v1")
app.include_router(privacy.router, prefix="/api/v1")
app.include_router(comparison.router, prefix="/api/v1")
app.include_router(dp_synthesis.router, prefix="/api/v1")
