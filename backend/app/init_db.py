"""Create all tables. Run with: python -m app.init_db

Good enough while the schema is still a draft; switch to Alembic migrations
once the team agrees on it.
"""

import app.models  # noqa: F401  (registers the tables)
from app.core.db import Base, engine

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    print("Tables:", ", ".join(sorted(Base.metadata.tables)))
