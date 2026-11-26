"""Migrations use DATABASE_URL, or a supplied connection in integration tests."""

import os

import app.models  # noqa: F401 -- register all tables
from alembic import context
from app.database.base import Base
from app.database.session import create_db_engine

config = context.config
target_metadata = Base.metadata


def migrate(connection) -> None:
    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(
            url=os.getenv("DATABASE_URL", config.get_main_option("sqlalchemy.url")),
            target_metadata=target_metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    connection = config.attributes.get("connection")
    if connection is not None:
        migrate(connection)
        return

    engine = create_db_engine(
        os.getenv("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
    )
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()


run_migrations()
