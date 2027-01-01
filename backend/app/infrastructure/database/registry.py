"""导入业务实体，供 Alembic 和应用统一注册元数据。"""

from app.infrastructure.database.base import Base
from app.modules.auth import model as auth
from app.modules.knowledge import model as knowledge
from app.modules.llm import model as llm
from app.modules.manuscript import model as manuscript
from app.modules.paper import model as paper
from app.modules.parsing import model as parsing
from app.modules.project import model as project
from app.modules.reading import model as reading
from app.modules.storage import model as storage
from app.modules.task import model as task
from app.modules.translation import model as translation
from app.modules.user import model as user

__all__ = [
    "Base",
    "auth",
    "knowledge",
    "llm",
    "manuscript",
    "paper",
    "parsing",
    "project",
    "reading",
    "storage",
    "task",
    "translation",
    "user",
]
