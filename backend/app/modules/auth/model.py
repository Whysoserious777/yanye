import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, timestamp


class LoginSession(Owned, Base):
    __tablename__ = "session"
    expires_at = col(timestamp, nullable=False)
    revoked_at = col(timestamp)


class Throttle(Base):
    __tablename__ = "login_throttle"
    key = col(sa.String(64), primary_key=True)
    attempts = col(sa.Integer, nullable=False, default=0)
    window_start = col(sa.BigInteger, nullable=False)
