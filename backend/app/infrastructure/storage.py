from uuid import UUID

from app.core.config import FILE_ROOT
from app.core.exceptions import fail


def write_pdf(file, upload):
    # 仅写入服务端生成的路径，文件成功落盘后才提交数据库事务。
    path = FILE_ROOT / file.storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        while chunk := upload.file.read(1024 * 1024):
            output.write(chunk)


def pdf_path(file):
    path = FILE_ROOT / file.storage_key
    if not path.is_file():
        fail(404, "FILE_UNAVAILABLE", "原文件不可用")
    return path


def remove_pdf(owner_id, storage_key):
    # 仅处理系统生成的账号目录和 UUID 文件名，拒绝越界路径与符号链接。
    folder = FILE_ROOT / str(UUID(owner_id))
    path = FILE_ROOT / storage_key
    if (
        storage_key != f"{owner_id}/{UUID(path.stem)}.pdf"
        or folder.resolve() != folder
        or path.is_symlink()
    ):
        raise ValueError("原件路径不符合系统规则")
    path.unlink(missing_ok=True)
