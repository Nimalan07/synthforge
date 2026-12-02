from fastapi import FastAPI

app = FastAPI(
    title="SYNTHFORGE API",
    version="0.1.0",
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
def health():
    return {
        "status": "healthy",
        "application": "SYNTHFORGE",
        "version": "0.1.0",
    }
