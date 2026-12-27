from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.infrastructure.database.session import session
from app.modules.auth.service import authenticate
from app.modules.user.model import Account

Db = Annotated[Session, Depends(session)]
bearer = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    db: Db,
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    user, login_session = authenticate(db, token.credentials if token else None)
    request.state.login_session = login_session
    return user


User = Annotated[Account, Depends(current_user)]
