from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request.

    Services own the transaction boundary (TxBoundary in the sequence diagrams):
    they end their work with `db.commit()`, or `db.rollback()` on any error, so
    debit, credit and ownership change either all commit or all roll back.
    """
    with SessionLocal() as session:
        yield session
