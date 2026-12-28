"""Shared pytest fixtures for Luna Line unit and database integration tests."""

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.db.mongo import check_mongo_health, create_mongo_client, get_mongo_database
from lunaline.db.postgres import create_db_engine, create_session_factory
from lunaline.db.seed import seed_database
from lunaline.repositories.mongo_repo import MongoRepository

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Resolve test settings targeting isolated test databases."""
    base = Settings()
    return base.model_copy(
        update={
            "app_env": "test",
            "database_url": base.test_database_url,
            "mongo_db_name": base.test_mongo_db_name,
            "mongo_server_selection_timeout_ms": 200,
        }
    )


@pytest.fixture(scope="session")
def pg_migrated(test_settings: Settings) -> Generator[Engine, None, None]:
    """Run Alembic migrations against the test PostgreSQL database."""
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_settings.database_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(test_settings.database_url, pool_size=12, max_overflow=12)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def pg_session_factory(pg_migrated: Engine) -> sessionmaker[Session]:
    """Provide a session factory bound to the migrated test PostgreSQL engine."""
    return create_session_factory(pg_migrated)


@pytest.fixture()
def seeded_pg(pg_session_factory: sessionmaker[Session]) -> sessionmaker[Session]:
    """Reset and seed PostgreSQL with exact Phase 1 counts before each test."""
    with pg_session_factory() as session:
        seed_database(session, reset=True)
    return pg_session_factory


@pytest.fixture(scope="session")
def mongo_reachable(test_settings: Settings) -> bool:
    """Check whether a real local MongoDB server is reachable."""
    client = create_mongo_client(
        test_settings.mongo_uri,
        timeout_ms=test_settings.mongo_server_selection_timeout_ms,
    )
    try:
        return check_mongo_health(client).ok
    finally:
        client.close()


@pytest.fixture()
def live_mongo_repo(
    test_settings: Settings,
    mongo_reachable: bool,
) -> Generator[MongoRepository, None, None]:
    """Provide a clean MongoRepository against a real MongoDB instance or skip."""
    if not mongo_reachable:
        pytest.skip(
            f"MongoDB unreachable at {test_settings.mongo_uri} "
            "(mongod/docker not running in this environment)"
        )
    client = create_mongo_client(
        test_settings.mongo_uri,
        timeout_ms=test_settings.mongo_server_selection_timeout_ms,
    )
    try:
        db = get_mongo_database(client, test_settings.mongo_db_name)
        db.drop_collection(MongoRepository.TRANSCRIPTS_COLLECTION)
        db.drop_collection(MongoRepository.EXTRACTED_COLLECTION)
        db.drop_collection(MongoRepository.LOGS_COLLECTION)
        repo = MongoRepository(db)
        repo.ensure_indexes()
        yield repo
    finally:
        client.close()

