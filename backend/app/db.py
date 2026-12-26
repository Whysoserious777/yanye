from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.orm import mapped_column as col
from sqlalchemy.pool import StaticPool

from .config import DATABASE_URL


def now():
    return datetime.now(UTC)


def new_id():
    return str(uuid4())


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


class Base(DeclarativeBase):
    pass


def uid():
    return sa.Uuid(as_uuid=False)


timestamp = sa.DateTime(timezone=True)


class Record:
    id = col(uid(), primary_key=True, default=new_id)
    created_at = col(timestamp, nullable=False, default=now)


class Owned(Record):
    owner_id = col(uid(), sa.ForeignKey("account.id"), nullable=False, index=True)


class Account(Record, Base):
    __tablename__ = "account"
    username = col(sa.String(64), nullable=False, unique=True)
    nickname = col(sa.String(64), nullable=False)
    password_hash = col(sa.String(255), nullable=False)
    role = col(sa.String(24), default="user", nullable=False)
    status = col(sa.String(24), default="active", nullable=False)
    used_bytes = col(sa.BigInteger, nullable=False, default=0)
    __table_args__ = (sa.CheckConstraint("used_bytes >= 0", name="nonnegative_usage"),)


class LoginSession(Owned, Base):
    __tablename__ = "session"
    expires_at = col(timestamp, nullable=False)
    revoked_at = col(timestamp)


class Throttle(Base):
    __tablename__ = "login_throttle"
    key = col(sa.String(64), primary_key=True)
    attempts = col(sa.Integer, nullable=False, default=0)
    window_start = col(sa.BigInteger, nullable=False)


class Project(Owned, Base):
    __tablename__ = "project"
    title = col(sa.String(200), nullable=False)
    goal = col(sa.Text, nullable=False, default="")
    __table_args__ = (sa.UniqueConstraint("owner_id", "id"),)


class FileObject(Owned, Base):
    __tablename__ = "file_object"
    digest = col(sa.String(64), nullable=False)
    size_bytes = col(sa.BigInteger, nullable=False)
    storage_key = col(sa.String(160), nullable=False, unique=True)
    __table_args__ = (
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "digest"),
    )


def owned_fk(name, target):
    return sa.ForeignKeyConstraint(
        ["owner_id", name], [target + ".owner_id", target + ".id"]
    )


class Paper(Owned, Base):
    __tablename__ = "paper"
    title = col(sa.String(500), nullable=False)
    authors = col(sa.Text, nullable=False, default="")
    year = col(sa.Integer)
    doi = col(sa.String(300))
    updated_at = col(timestamp, nullable=False, default=now, onupdate=now)
    __table_args__ = (
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "doi"),
    )


class PaperSource(Owned, Base):
    __tablename__ = "paper_source"
    paper_id = col(uid(), nullable=False)
    source = col(sa.String(80), nullable=False)
    source_id = col(sa.String(300), nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        sa.UniqueConstraint("owner_id", "source", "source_id"),
    )


class PaperVersion(Owned, Base):
    __tablename__ = "paper_version"
    paper_id = col(uid(), nullable=False)
    file_id = col(uid(), nullable=False)
    filename = col(sa.String(255), nullable=False)
    version_no = col(sa.Integer, nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        owned_fk("file_id", "file_object"),
        sa.UniqueConstraint("paper_id", "version_no"),
        sa.UniqueConstraint("paper_id", "file_id"),
        sa.UniqueConstraint("owner_id", "paper_id", "id"),
    )


# 单独登记当前版本，用三列外键约束归属，同时避免两张表相互依赖。
class CurrentVersion(Base):
    __tablename__ = "current_version"
    owner_id = col(uid(), nullable=False)
    paper_id = col(uid(), primary_key=True)
    version_id = col(uid(), nullable=False)
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id", "version_id"],
            ["paper_version.owner_id", "paper_version.paper_id", "paper_version.id"],
        ),
    )


class ProjectPaper(Owned, Base):
    __tablename__ = "project_paper"
    paper_id = col(uid(), nullable=False)
    project_id = col(uid(), nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        owned_fk("project_id", "project"),
        sa.UniqueConstraint("project_id", "paper_id"),
    )


def lock_owner(db: Session, owner_id: str):
    # SQLite 不支持行锁，先发一条无副作用的更新以串行化本地写入。
    if db.get_bind().dialect.name == "sqlite":
        db.execute(
            sa.update(Account)
            .where(Account.id == owner_id)
            .values(used_bytes=Account.used_bytes)
        )
    return db.scalar(
        sa.select(Account)
        .where(Account.id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
