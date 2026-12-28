"""PostgreSQL engine, session factory, and health check helpers."""

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from lunaline.contracts.domain import DependencyStatus


def create_db_engine(database_url: str, *, pool_size: int = 10, max_overflow: int = 10) -> Engine:
    """Create a SQLAlchemy engine configured for concurrent PostgreSQL access."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def check_postgres_health(engine: Engine) -> DependencyStatus:
    """Verify PostgreSQL connectivity with a lightweight SELECT 1 probe."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return DependencyStatus(ok=True, detail="reachable")
    except Exception as exc:  # pragma: no cover - verified when PG is stopped
        return DependencyStatus(ok=False, detail=str(exc))

