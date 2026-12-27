import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Record


class Account(Record, Base):
    __tablename__ = "account"
    username = col(sa.String(64), nullable=False, unique=True)
    nickname = col(sa.String(64), nullable=False)
    password_hash = col(sa.String(255), nullable=False)
    role = col(sa.String(24), default="user", nullable=False)
    status = col(sa.String(24), default="active", nullable=False)
    used_bytes = col(sa.BigInteger, nullable=False, default=0)
    __table_args__ = (sa.CheckConstraint("used_bytes >= 0", name="nonnegative_usage"),)
