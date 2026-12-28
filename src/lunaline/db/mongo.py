"""MongoDB client factory and health check helpers."""

from typing import Any

from pymongo import MongoClient
from pymongo.database import Database

from lunaline.contracts.domain import DependencyStatus


def create_mongo_client(mongo_uri: str, *, timeout_ms: int = 1500) -> MongoClient[dict[str, Any]]:
    """Create a PyMongo client with bounded server selection timeout."""
    return MongoClient(mongo_uri, serverSelectionTimeoutMS=timeout_ms)


def get_mongo_database(client: MongoClient[dict[str, Any]], db_name: str) -> Database[dict[str, Any]]:
    """Select the target MongoDB database."""
    return client[db_name]


def check_mongo_health(client: MongoClient[dict[str, Any]]) -> DependencyStatus:
    """Verify MongoDB connectivity via the admin ping command."""
    try:
        result = client.admin.command("ping")
        if result.get("ok") == 1:
            return DependencyStatus(ok=True, detail="reachable")
        return DependencyStatus(ok=False, detail=f"unexpected ping response: {result}")
    except Exception as exc:
        return DependencyStatus(ok=False, detail=str(exc))

