from alembic import context
from app import models  # noqa: F401  (register tables)
from app.config import get_settings
from app.database import Base, make_engine

target_metadata = Base.metadata


def run_migrations_online() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or f"sqlite:///{get_settings().database_path}"
    engine = make_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=True)  # batch mode: SQLite ALTER support
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
