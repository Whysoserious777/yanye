from sqlalchemy import select, update

from app.infrastructure.database.base import now
from app.modules.llm.model import ModelProfile, Preferences, Preview


def preferences(db, user):
    return db.get(Preferences, user.id)


def remove(db, profile):
    db.delete(profile)


def save_preferences(db, user, settings):
    db.merge(Preferences(owner_id=user.id, **settings.model_dump(mode="json")))


def profiles(db, user):
    return db.scalars(
        select(ModelProfile)
        .where(ModelProfile.owner_id == user.id)
        .order_by(ModelProfile.created_at)
    )


def mark_tested(db, profile, data):
    return db.execute(
        update(ModelProfile)
        .where(ModelProfile.id == profile.id, ModelProfile.revision == data.revision)
        .values(tested=True)
    )


def consume(db, user, data, digest):
    return db.execute(
        update(Preview)
        .where(
            Preview.id == str(data.preview_id),
            Preview.owner_id == user.id,
            Preview.digest == digest,
            Preview.expires_at > now(),
            Preview.used.is_(False),
        )
        .values(used=True)
        .execution_options(synchronize_session=False)
    )
