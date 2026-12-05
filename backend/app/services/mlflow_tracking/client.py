import mlflow
from mlflow.tracking import MlflowClient

from app.core.config import settings


def configure_mlflow():
    """Configure MLflow tracking URI and active experiment from settings."""
    mlflow.set_tracking_uri(settings.MLFLOW_TRACKING_URI)
    mlflow.set_experiment(settings.MLFLOW_EXPERIMENT_NAME)
    return mlflow


def get_mlflow_client() -> MlflowClient:
    """Return an MlflowClient bound to the configured tracking URI."""
    return MlflowClient(tracking_uri=settings.MLFLOW_TRACKING_URI)
