from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.core.config import FILE_LIMIT, STORAGE_LIMIT

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


def profile(user):
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "role": user.role,
        "used_bytes": user.used_bytes,
        "limit_bytes": STORAGE_LIMIT,
        "max_file_bytes": FILE_LIMIT,
    }


class Profile(BaseModel):
    nickname: Name
