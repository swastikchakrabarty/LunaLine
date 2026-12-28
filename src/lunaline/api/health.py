"""Health endpoints probing PostgreSQL, MongoDB, and telephony readiness."""

from typing import Any

from fastapi import APIRouter, Depends, Response, status
from pymongo import MongoClient
from sqlalchemy import Engine

from lunaline.api.dependencies import (
    get_app_settings,
    get_mongo_client,
    get_pg_engine,
    get_telephony_provider,
)
from lunaline.config import Settings
from lunaline.contracts.domain import HealthResponse
from lunaline.db.mongo import check_mongo_health
from lunaline.db.postgres import check_postgres_health
from lunaline.telephony.base import TelephonyProvider

router = APIRouter(tags=["health"])


@router.get("/health/live")
def liveness(
    settings: Settings = Depends(get_app_settings),
    telephony: TelephonyProvider = Depends(get_telephony_provider),
) -> dict[str, str]:
    """Process liveness check without external database probes."""
    return {
        "status": "alive",
        "app": settings.app_name,
        "telephony_provider": telephony.provider_name,
    }


@router.get("/health", response_model=HealthResponse)
@router.get("/health/ready", response_model=HealthResponse)
def readiness(
    response: Response,
    settings: Settings = Depends(get_app_settings),
    pg_engine: Engine = Depends(get_pg_engine),
    mongo_client: MongoClient[dict[str, Any]] = Depends(get_mongo_client),
    telephony: TelephonyProvider = Depends(get_telephony_provider),
) -> HealthResponse:
    """Verify PostgreSQL and MongoDB connectivity; return 503 when degraded."""
    pg_status = check_postgres_health(pg_engine)
    mongo_status = check_mongo_health(mongo_client)
    all_ok = pg_status.ok and mongo_status.ok and telephony.is_ready()

    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if all_ok else "degraded",
        app=settings.app_name,
        telephony_provider=telephony.provider_name,
        postgres=pg_status,
        mongo=mongo_status,
    )

