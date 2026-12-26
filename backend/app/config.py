import os
from pathlib import Path
from secrets import token_urlsafe

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./local.db")
FILE_ROOT = Path(os.getenv("FILE_ROOT", "./private")).resolve()
JWT_KEY = os.getenv("JWT_SIGNING_KEY", token_urlsafe(48))
STORAGE_LIMIT = int(os.getenv("STORAGE_LIMIT_BYTES", "500000000"))
FILE_LIMIT = int(os.getenv("MAX_FILE_BYTES", "30000000"))
if len(JWT_KEY.encode()) < 32 or min(STORAGE_LIMIT, FILE_LIMIT) <= 0:
    raise RuntimeError("签名密钥至少 32 字节，存储与文件上限必须为正数")
