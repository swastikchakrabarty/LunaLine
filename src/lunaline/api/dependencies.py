"""FastAPI dependency providers for PostgreSQL, MongoDB, Telephony, LLM, and RAG."""

from collections.abc import Generator
from typing import Any

from fastapi import Depends, Request
from pymongo import MongoClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.llm.base import DetailExtractorProtocol
from lunaline.rag.generator import FaqAnswerGeneratorProtocol
from lunaline.repositories.mongo_repo import MongoRepository
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.telephony.base import TelephonyProvider


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_pg_engine(request: Request) -> Engine:
    return request.app.state.pg_engine


def get_db_session(request: Request) -> Generator[Session, None, None]:
    factory: sessionmaker[Session] = request.app.state.pg_session_factory
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_mongo_client(request: Request) -> MongoClient[dict[str, Any]]:
    return request.app.state.mongo_client


def get_mongo_repo(request: Request) -> MongoRepository:
    return MongoRepository(request.app.state.mongo_db)


def get_telephony_provider(request: Request) -> TelephonyProvider:
    return request.app.state.telephony_provider


def get_detail_extractor(request: Request) -> DetailExtractorProtocol:
    return request.app.state.detail_extractor


def get_faq_generator(request: Request) -> FaqAnswerGeneratorProtocol:
    return request.app.state.faq_generator


def get_langsmith_client(request: Request) -> Any:
    return getattr(request.app.state, "langsmith_client", None)


def get_call_simulation_service(
    settings: Settings = Depends(get_app_settings),
    telephony: TelephonyProvider = Depends(get_telephony_provider),
    extractor: DetailExtractorProtocol = Depends(get_detail_extractor),
    mongo_repo: MongoRepository = Depends(get_mongo_repo),
    faq_generator: FaqAnswerGeneratorProtocol = Depends(get_faq_generator),
    langsmith_client: Any = Depends(get_langsmith_client),
) -> CallSimulationService:
    return CallSimulationService(
        settings=settings,
        telephony=telephony,
        extractor=extractor,
        mongo_repo=mongo_repo,
        faq_generator=faq_generator,
        langsmith_client=langsmith_client,
    )
