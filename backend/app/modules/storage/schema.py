from dataclasses import dataclass
from typing import BinaryIO


@dataclass
class PdfInput:
    file: BinaryIO
    filename: str | None


def version_view(version, size):
    return {
        "id": version.id,
        "paper_id": version.paper_id,
        "filename": version.filename,
        "version_no": version.version_no,
        "size_bytes": size,
        "created_at": version.created_at,
    }


def file_view(file, record, title, current):
    return {
        **version_view(record, file.size_bytes),
        "file_id": file.id,
        "title": title,
        "is_current": record.id == current,
    }
