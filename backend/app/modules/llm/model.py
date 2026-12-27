import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, owned_fk, timestamp, uid


class ModelProfile(Owned, Base):
    __tablename__ = "model_profile"
    name = col(sa.String(80), nullable=False)
    provider = col(sa.String(30), nullable=False)
    model = col(sa.String(160), nullable=False)
    base_url = col(sa.String(500), nullable=False)
    revision = col(sa.Integer, nullable=False, default=1)
    tested = col(sa.Boolean, nullable=False, default=False)
    __table_args__ = (sa.UniqueConstraint("owner_id", "id"),)


class Preferences(Base):
    __tablename__ = "model_settings"
    owner_id = col(uid(), sa.ForeignKey("account.id"), primary_key=True)
    main_profile_id = col(uid())
    bindings = col(sa.JSON, nullable=False)
    fee_mode = col(sa.String(10), nullable=False)
    threshold = col(sa.Integer, nullable=False)
    __table_args__ = (owned_fk("main_profile_id", "model_profile"),)


class ModelCall(Owned, Base):
    __tablename__ = "model_call"
    model = col(sa.String(160), nullable=False)
    operation = col(sa.String(20), nullable=False)
    elapsed_ms = col(sa.Integer, nullable=False)
    status = col(sa.String(40), nullable=False)
    tokens = col(sa.BigInteger)


class Preview(Owned, Base):
    __tablename__ = "cost_preview"
    digest = col(sa.String(64), nullable=False)
    used = col(sa.Boolean, nullable=False, default=False)
    expires_at = col(timestamp, nullable=False)
