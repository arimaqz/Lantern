import os

from sqlalchemy import create_engine

from alembic import context
from lantern.config import _database_url_from_env
from lantern.db.schema import metadata

if os.environ.get("LANTERN_TEST_MODE"):
    from lantern.testing.db_guard import assert_disposable_test_database

    database_url = assert_disposable_test_database()
else:
    database_url = _database_url_from_env()

if context.is_offline_mode():
    context.configure(url=database_url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(database_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
