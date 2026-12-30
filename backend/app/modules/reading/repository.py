import sqlalchemy as sa

from app.infrastructure.database.base import now
from app.modules.parsing.model import Paragraph, Run

from .model import Evidence, ShortOperation

RISK_CODES = ("INTERRUPTED", "OUTCOME_UNKNOWN", "TIMEOUT")


def parse_run(db, version, lock=False):
    stmt = sa.select(Run).where(Run.version_id == version.id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def run(db, parse_id):
    return db.get(Run, parse_id) if parse_id else None


def paragraphs(db, parse_id):
    return db.scalars(
        sa.select(Paragraph)
        .where(Paragraph.parse_id == parse_id)
        .order_by(Paragraph.ordinal)
    ).all()


def current(db, op_id):
    return db.scalar(
        sa.select(ShortOperation)
        .where(ShortOperation.id == str(op_id))
        .with_for_update()
    )


def operation(db, owner, op_id, lock=False):
    stmt = sa.select(ShortOperation).where(
        ShortOperation.owner_id == owner, ShortOperation.id == str(op_id)
    )
    return db.scalar(stmt.with_for_update() if lock else stmt)


def active_summaries(db, version_id):
    return db.scalars(
        sa.select(ShortOperation)
        .where(
            ShortOperation.version_id == version_id,
            ShortOperation.kind == "summary",
            ShortOperation.state.in_(("waiting_parse", "ready", "running")),
        )
        .order_by(ShortOperation.created_at.desc(), ShortOperation.id.desc())
    ).all()


def latest_summary(db, version_id):
    return db.scalar(
        sa.select(ShortOperation)
        .where(
            ShortOperation.version_id == version_id,
            ShortOperation.kind == "summary",
            ShortOperation.state == "succeeded",
        )
        .order_by(ShortOperation.created_at.desc(), ShortOperation.id.desc())
        .limit(1)
    )


def latest(db, version_id, kind):
    return db.scalar(
        sa.select(ShortOperation)
        .where(
            ShortOperation.version_id == version_id,
            ShortOperation.kind == kind,
        )
        .order_by(ShortOperation.created_at.desc(), ShortOperation.id.desc())
        .limit(1)
    )


def risky_summary(db, version_id):
    # 只有最近一次尝试结果未知时才要求确认；成功或普通失败后不再反复提醒。
    op = latest(db, version_id, "summary")
    return bool(op and op.state == "failed" and op.error_code in RISK_CODES)


def evidence(db, owner, ids):
    if not ids:
        return {}
    rows = db.scalars(
        sa.select(Evidence).where(Evidence.owner_id == owner, Evidence.id.in_(ids))
    )
    return {row.id: row for row in rows}


def recover(db):
    # 模型请求可能已发出，服务中断后不能自动重发，交给用户确认后再重试。
    return db.execute(
        sa.update(ShortOperation)
        .where(
            ShortOperation.kind == "summary",
            ShortOperation.state == "running",
            sa.or_(
                ShortOperation.lease_until.is_(None),
                ShortOperation.lease_until <= now(),
            ),
        )
        .values(state="failed", error_code="INTERRUPTED", lease_until=None)
    ).rowcount
