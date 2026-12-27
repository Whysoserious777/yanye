import os
import time
from pathlib import Path
from secrets import token_urlsafe

from dotenv import load_dotenv


def load_or_create_dev_key(path: Path) -> str:
    """在本机持久化开发签名密钥，避免每次重启或每个 worker 生成不同的密钥。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as output:
            output.write(token_urlsafe(48) + "\n")
            output.flush()
            os.fsync(output.fileno())
    last_error = None
    for _ in range(100):
        try:
            raw = path.read_text(encoding="ascii")
        except OSError as exc:
            last_error = exc
        else:
            # 只在完整换行写入后使用，避免并发启动时读到其他进程写了一半的密钥。
            value = raw.strip()
            if raw.endswith("\n") and len(value.encode()) >= 32:
                return value
        time.sleep(0.02)
    raise RuntimeError(f"无法读取开发签名密钥：{path}") from last_error


load_dotenv(Path(__file__).resolve().parents[2] / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./local.db")
FILE_ROOT = Path(os.getenv("FILE_ROOT", "./private")).resolve()
JWT_KEY = os.getenv("JWT_SIGNING_KEY")
if JWT_KEY is None:
    DEV_JWT_KEY_FILE = Path(
        os.getenv(
            "DEV_JWT_KEY_FILE",
            Path(__file__).resolve().parents[2] / ".local" / "jwt-signing-key",
        )
    ).expanduser()
    JWT_KEY = load_or_create_dev_key(DEV_JWT_KEY_FILE)
STORAGE_LIMIT = int(os.getenv("STORAGE_LIMIT_BYTES", "500000000"))
FILE_LIMIT = int(os.getenv("MAX_FILE_BYTES", "30000000"))
if len(JWT_KEY.encode()) < 32 or min(STORAGE_LIMIT, FILE_LIMIT) <= 0:
    raise RuntimeError("签名密钥至少 32 字节，存储与文件上限必须为正数")
