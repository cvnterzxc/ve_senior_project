import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers the tables)
from app.core.config import settings
from app.core.db import Base


@pytest.fixture(scope="session")
def engine():
    """PostgreSQL from docker-compose. Tests that need it are skipped if it is down."""
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("PostgreSQL is not running (docker compose up -d)")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """A session whose work is rolled back after the test, leaving the database clean.

    Services may still call `db.begin()`/`commit()`: with "create_savepoint"
    those become savepoints inside the outer transaction.
    """
    with engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        yield session
        session.close()
        outer.rollback()
