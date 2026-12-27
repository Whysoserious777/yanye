from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.modules.user.schema import Name

Password = Annotated[str, Field(min_length=15, max_length=64)]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Name
    password: Password


class Register(Credentials):
    confirm_password: Password


class ChangePassword(BaseModel):
    old_password: Password
    new_password: Password
    confirm_password: Password
