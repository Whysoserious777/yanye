import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned


class FileObject(Owned, Base):
    __tablename__ = "file_object"
    digest = col(sa.String(64), nullable=False)
    size_bytes = col(sa.BigInteger, nullable=False)
    storage_key = col(sa.String(160), nullable=False, unique=True)
    __table_args__ = (
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "digest"),
    )


class PendingRemoval(Base):
    __tablename__ = "pending_pdf_removal"
    storage_key = col(sa.String(160), primary_key=True)
    owner_id = col(sa.Uuid(as_uuid=False), nullable=False)
    retry_at = col(sa.DateTime(timezone=True), nullable=False, index=True)
