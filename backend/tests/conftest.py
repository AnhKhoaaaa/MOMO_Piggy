"""Real migrated database fixtures, portable across SQLite and CI PostgreSQL."""

import os
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from alembic import command
from app.database.session import create_db_engine, get_db
from app.main import app


@pytest.fixture(autouse=True)
def offline_llm_defaults(monkeypatch):
    """Keep the suite independent of live credentials in the developer's .env."""
    # Legacy business tests isolate Core; security has dedicated HTTP integration tests.
    monkeypatch.setenv("PIGGY_SECURITY_ENABLED", "false")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_SEMANTIC_ROUTING_ENABLED", "false")
    monkeypatch.setenv("LLM_MULTI_TASK_GRAPH_ENABLED", "false")
    monkeypatch.setenv("LLM_COMMITMENT_PLANNING_ENABLED", "false")


@pytest.fixture
def db_engine(tmp_path):
    engine = create_db_engine(
        os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'integration.db'}"
    )
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    yield engine
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
    engine.dispose()


@pytest.fixture
def db(db_engine):
    with Session(db_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def api_client(db_engine):
    def override():
        with Session(db_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
