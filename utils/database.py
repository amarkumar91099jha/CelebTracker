from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

DATABASE_URL = "sqlite:///./test.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _set_wal_mode(dbapi_connection, connection_record):
    """Enable WAL journal mode for better read/write concurrency on SQLite."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_migrations(engine_) -> None:
    """Apply lightweight schema migrations that SQLAlchemy's create_all won't handle
    (i.e. adding columns to existing tables)."""
    with engine_.connect() as conn:
        # news_sites.content_selector — added to support per-site CSS overrides
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(news_sites)")).fetchall()]
        if "content_selector" not in cols:
            conn.execute(text("ALTER TABLE news_sites ADD COLUMN content_selector TEXT"))
            conn.commit()
