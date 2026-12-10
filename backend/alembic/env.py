"""Alembic environment: migrates the database in CCO_DATABASE_URL, or the URL Alembic is given.

Migrations use plain SQLAlchemy types only, so later changes to app code cannot break them.
"""

from typing import Any

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.config import get_settings
from app.db import normalize_url
from app.models import Base, UTCDateTime

config = context.config
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option(
        "sqlalchemy.url", normalize_url(get_settings().database_url).replace("%", "%%")
    )

target_metadata = Base.metadata


def render_item(type_: str, obj: Any, _autogen_context: Any) -> str | bool:
    """Write UTCDateTime columns as sa.DateTime(timezone=True) in generated migrations."""
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            render_item=render_item,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
