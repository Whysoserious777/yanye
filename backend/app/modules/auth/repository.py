from sqlalchemy import select

from app.infrastructure.database.base import now
from app.modules.auth.model import LoginSession, Throttle


def active_session(db, payload):
    return db.scalar(
        select(LoginSession).where(
            LoginSession.id == payload["sid"],
            LoginSession.owner_id == payload["sub"],
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > now(),
        )
    )


def revoke_others(db, user, login_session):
    db.query(LoginSession).filter(
        LoginSession.owner_id == user.id,
        LoginSession.id != login_session.id,
        LoginSession.revoked_at.is_(None),
    ).update({"revoked_at": now()})


def lock_throttle(db, key, stamp):
    from sqlalchemy.dialects.postgresql import insert as pg
    from sqlalchemy.dialects.sqlite import insert as sqlite

    insert = sqlite if db.get_bind().dialect.name == "sqlite" else pg
    db.execute(
        insert(Throttle)
        .values(key=key, attempts=0, window_start=stamp)
        .on_conflict_do_nothing()
    )
    row = db.scalar(select(Throttle).where(Throttle.key == key).with_for_update())
    return row
