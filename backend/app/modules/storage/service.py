import hashlib
from datetime import timedelta

from app.core.config import FILE_LIMIT, STORAGE_LIMIT
from app.core.exceptions import fail
from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.repository import add, owned
from app.infrastructure.storage import pdf_path, remove_pdf
from app.modules.storage.model import FileObject
from app.modules.user.service import lock_owner

from . import repository
from .schema import file_view


def locate_file(db, user, upload):
    if not upload:
        lock_owner(db, user.id)
        return None, None
    stream = upload.file
    digest = hashlib.sha256()
    if stream.read(5) != b"%PDF-":
        fail(422, "INVALID_PDF", "请选择有效的 PDF 文件")
    stream.seek(0)
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
    size = stream.tell()
    if size > FILE_LIMIT:
        fail(413, "FILE_TOO_LARGE", "单文件超过大小上限")
    stream.seek(max(0, size - 1024))
    if b"%%EOF" not in stream.read():
        fail(422, "INVALID_PDF", "PDF 内容不完整")
    stream.seek(0)
    fingerprint = digest.hexdigest()
    lock_owner(db, user.id)
    existing = repository.by_digest(db, user, fingerprint)
    if existing:
        return existing, False
    if user.used_bytes + size > STORAGE_LIMIT:
        fail(
            413,
            "QUOTA_EXCEEDED",
            f"剩余 {max(0, STORAGE_LIMIT - user.used_bytes)} 字节，本次需要 {size} 字节",
        )
    return FileObject(
        owner_id=user.id,
        digest=fingerprint,
        size_bytes=size,
        storage_key=f"{user.id}/{new_id()}.pdf",
    ), True


def persist_file(db, user, file):
    user.used_bytes += file.size_bytes
    add(db, file)


def file_path(db, user, file_id):
    return pdf_path(owned(db, user, FileObject, file_id))


def storage(user, db, page):
    return {
        **repository.list_files(db, user, page, file_view),
        "used_bytes": user.used_bytes,
        "limit_bytes": STORAGE_LIMIT,
        "max_file_bytes": FILE_LIMIT,
    }


def release_unused(db, owner, ids):
    return repository.release_unused(db, owner, ids) if ids else []


def cleanup(db, keys=None):
    # 数据库提交后才操作文件。文件被占用或进程中断时，Worker 可以安全重试。
    complete = True
    for item in repository.pending(db, keys):
        try:
            remove_pdf(item.owner_id, item.storage_key)
        except (OSError, ValueError):
            item.retry_at = now() + timedelta(minutes=1)
            complete = False
        else:
            repository.finish_removal(db, item)
    db.commit()
    return complete
