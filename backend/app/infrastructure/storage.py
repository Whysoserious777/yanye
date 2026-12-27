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
