from fastapi import HTTPException, status

from app.core.config import settings


def ensure_feature_enabled_in_demo(feature: str) -> None:
    """Raise HTTP 501 with a consistent structured payload when a feature is disabled in DEMO_MODE."""
    if settings.DEMO_MODE:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail={
                "code": "demo_mode_unsupported",
                "feature": feature,
                "message": f"{feature} is disabled in serverless demo mode.",
            },
        )
