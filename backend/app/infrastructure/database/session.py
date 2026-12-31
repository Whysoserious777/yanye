import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import DATABASE_URL

options = {}
if DATABASE_URL.startswith("sqlite"):
    options["connect_args"] = {"check_same_thread": False, "timeout": 30}
    if ":memory:" in DATABASE_URL:
        options["poolclass"] = StaticPool
engine = sa.create_engine(DATABASE_URL, pool_pre_ping=True, **options)
if engine.dialect.name == "sqlite":

    @sa.event.listens_for(engine, "connect")
    def enable_fks(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")


Sessions = sessionmaker(engine, expire_on_commit=False)


def session():
    with Sessions() as db:
        yield db


def check_database():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1 FROM account LIMIT 1"))
        conn.execute(text("SELECT 1 FROM model_profile LIMIT 1"))
        conn.execute(text("SELECT 1 FROM job LIMIT 1"))
        conn.execute(text("SELECT 1 FROM job_step LIMIT 1"))
        conn.execute(text("SELECT 1 FROM parse_run LIMIT 1"))
        conn.execute(text("SELECT 1 FROM translation LIMIT 1"))
        conn.execute(text("SELECT 1 FROM short_operation LIMIT 1"))
        conn.execute(text("SELECT 1 FROM evidence LIMIT 1"))
        conn.execute(text("SELECT 1 FROM index_run LIMIT 1"))
        conn.execute(text("SELECT 1 FROM pending_pdf_removal LIMIT 1"))
