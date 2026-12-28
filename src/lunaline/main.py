"""FastAPI application factory and lifecycle management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from lunaline.api import api_router, health_router
from lunaline.config import Settings, get_settings
from lunaline.db.mongo import create_mongo_client, get_mongo_database
from lunaline.db.postgres import create_db_engine, create_session_factory
from lunaline.llm.base import DetailExtractorProtocol
from lunaline.llm.langchain_adapter import build_detail_extractor
from lunaline.observability.tracing import build_langsmith_client
from lunaline.rag.generator import FaqAnswerGeneratorProtocol, build_faq_components
from lunaline.telephony.base import TelephonyProvider
from lunaline.telephony.mock import MockTelephonyProvider


def _build_telephony_provider(settings: Settings) -> TelephonyProvider:
    if settings.telephony_provider == "mock":
        return MockTelephonyProvider()
    raise ValueError(f"Unsupported telephony provider: {settings.telephony_provider}")


def create_app(
    settings: Settings | None = None,
    *,
    telephony_provider: TelephonyProvider | None = None,
    detail_extractor: DetailExtractorProtocol | None = None,
    faq_generator: FaqAnswerGeneratorProtocol | None = None,
    langsmith_client: object | None = None,
) -> FastAPI:
    """Build and configure the Luna Line FastAPI application."""
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        pg_engine = create_db_engine(resolved_settings.database_url)
        pg_session_factory = create_session_factory(pg_engine)
        mongo_client = create_mongo_client(
            resolved_settings.mongo_uri,
            timeout_ms=resolved_settings.mongo_server_selection_timeout_ms,
        )
        mongo_db = get_mongo_database(mongo_client, resolved_settings.mongo_db_name)
        _, default_faq_gen = build_faq_components(resolved_settings)

        application.state.settings = resolved_settings
        application.state.pg_engine = pg_engine
        application.state.pg_session_factory = pg_session_factory
        application.state.mongo_client = mongo_client
        application.state.mongo_db = mongo_db
        application.state.telephony_provider = (
            telephony_provider or _build_telephony_provider(resolved_settings)
        )
        application.state.detail_extractor = (
            detail_extractor or build_detail_extractor(resolved_settings)
        )
        application.state.faq_generator = faq_generator or default_faq_gen
        application.state.langsmith_client = (
            langsmith_client
            if langsmith_client is not None
            else build_langsmith_client(resolved_settings)
        )
        try:
            yield
        finally:
            pg_engine.dispose()
            mongo_client.close()

    application = FastAPI(
        title=resolved_settings.app_name,
        version="0.5.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    application.include_router(health_router)
    application.include_router(api_router)
    return application


app = create_app()
