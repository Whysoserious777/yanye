from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import mapped_column as col


def now():
    return datetime.now(UTC)


def new_id():
    return str(uuid4())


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


def owned_fk(name, target):
    return sa.ForeignKeyConstraint(
        ["owner_id", name], [target + ".owner_id", target + ".id"]
    )
