import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, now, timestamp, uid


class ShortOperation(Owned, Base):
    """不进入任务中心的短操作，可先等待内部解析再调用模型。"""

    __tablename__ = "short_operation"
    __table_args__ = (
        sa.Index("ix_short_operation_active", "version_id", "kind", "state"),
    )
    version_id = col(
        uid(), sa.ForeignKey("paper_version.id"), nullable=False, index=True
    )
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"), index=True)
    kind = col(sa.String(24), nullable=False)
    state = col(sa.String(24), nullable=False, default="ready")
    # 只保存语言等业务参数，不保存凭据、原文或问题正文。
    params = col(sa.JSON, nullable=False, default=dict)
    result = col(sa.JSON)
    error_code = col(sa.String(40))
    profile_id = col(uid())
    revision = col(sa.Integer)
    grant_id = col(uid())
    lease_until = col(timestamp)
    updated_at = col(timestamp, nullable=False, default=now, onupdate=now)


class Evidence(Owned, Base):
    """可回到原件页码与段落的证据，字符区间左闭右开。"""

    __tablename__ = "evidence"
    version_id = col(
        uid(), sa.ForeignKey("paper_version.id"), nullable=False, index=True
    )
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"))
    paragraph_ordinal = col(sa.Integer)
    page_no = col(sa.Integer)
    bbox = col(sa.JSON)
    section_path = col(sa.Text)
    quote = col(sa.Text, nullable=False)
    start_char = col(sa.Integer)
    end_char = col(sa.Integer)
    kind = col(sa.String(24), nullable=False)
    __table_args__ = (
        sa.Index("ix_evidence_version", "version_id", "paragraph_ordinal"),
    )


class Conversation(Owned, Base):
    __tablename__ = "reading_conversation"
    version_id = col(
        uid(),
        sa.ForeignKey("paper_version.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = col(sa.String(80), nullable=False)
    archived = col(sa.Boolean, default=False, nullable=False)
    updated_at = col(timestamp, default=now, nullable=False)


class Turn(Base):
    __tablename__ = "reading_turn"
    conversation_id = col(
        uid(),
        sa.ForeignKey("reading_conversation.id", ondelete="CASCADE"),
        primary_key=True,
    )
    number = col(sa.Integer, primary_key=True)
    question = col(sa.Text, nullable=False)
    selection = col(sa.JSON)
    result = col(sa.JSON, nullable=False)
    created_at = col(timestamp, default=now, nullable=False)
