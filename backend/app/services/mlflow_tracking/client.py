import os

import mlflow
from mlflow.tracking import MlflowClient

from app.core.config import settings


def apply_mlflow_auth_env() -> None:
    """Propagate configured MLflow basic-auth credentials to MLflow's client env vars."""
    username = settings.MLFLOW_TRACKING_USERNAME.strip()
    password = settings.MLFLOW_TRACKING_PASSWORD
    if username:
        os.environ["MLFLOW_TRACKING_USERNAME"] = username
    if password:
        os.environ["MLFLOW_TRACKING_PASSWORD"] = password


def configure_mlflow():
    """Configure MLflow tracking URI and active experiment from settings."""
    apply_mlflow_auth_env()
    mlflow.set_tracking_uri(settings.MLFLOW_TRACKING_URI)
    mlflow.set_experiment(settings.MLFLOW_EXPERIMENT_NAME)
    return mlflow


def get_mlflow_client() -> MlflowClient:
    """Return an MlflowClient bound to the configured tracking URI."""
    apply_mlflow_auth_env()
    return MlflowClient(tracking_uri=settings.MLFLOW_TRACKING_URI)
