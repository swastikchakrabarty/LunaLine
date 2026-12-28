"""FastAPI routers and dependency injection wiring."""

from lunaline.api.health import router as health_router
from lunaline.api.routes import router as api_router

__all__ = ["api_router", "health_router"]

