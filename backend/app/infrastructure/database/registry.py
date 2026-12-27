"""导入业务实体，供 Alembic 和应用统一注册元数据。"""

from app.infrastructure.database.base import Base
from app.modules.auth import model as auth
from app.modules.llm import model as llm
from app.modules.paper import model as paper
from app.modules.project import model as project
from app.modules.storage import model as storage
from app.modules.user import model as user

__all__ = ["Base", "auth", "llm", "paper", "project", "storage", "user"]
