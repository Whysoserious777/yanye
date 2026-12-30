import http.client
from io import BytesIO
from urllib.parse import parse_qsl
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import FILE_LIMIT
from app.core.exceptions import BusinessError, fail
from app.infrastructure import http as outbound
from app.modules.paper import service as papers
from app.modules.paper.schema import Metadata
from app.modules.search.schema import Hit, Query
from app.modules.storage.schema import PdfInput
from app.modules.user.model import Account

from .client import agent_search


def public_link(url):
    if url:
        try:
            location = outbound.validate_url(url)
            # 临时签名和访问凭据不得作为普通来源链接返回或入库。
            for name, _ in parse_qsl(location.query, keep_blank_values=True):
                if name.lower() in {
                    "signature",
                    "sig",
                    "token",
                    "access_token",
                    "api_key",
                    "key",
                    "auth",
                    "apikey",
                } or name.lower().startswith(("x-amz-", "x-goog-")):
                    return False
            return True
        except outbound.ExternalError:
            pass
    return False


def search(data: Query, user: Account, db: Session):
    owner = user.id
    db.commit()
    try:
        response = agent_search(data.model_dump())
        items = []
        for raw in response["items"]:
            fields = dict(raw)
            fields["title"] = fields["title"][:500]
            fields["authors"] = (fields.get("authors") or [])[:5000]
            if len(fields.get("doi") or "") > 300:
                fields["doi"] = None
            hit = Hit.model_validate(fields)
            if not public_link(hit.open_pdf_url):
                hit.open_pdf_url = None
            if not public_link(hit.landing_url):
                hit.landing_url = None
            hit.links = list(
                dict.fromkeys(
                    url
                    for url in [hit.landing_url, *hit.links, hit.open_pdf_url]
                    if public_link(url)
                )
            )
            hit.ticket = hit.signature(owner)
            items.append(hit)
        return {
            "request_id": response["request_id"],
            "items": items,
            "statuses": response["statuses"],
        }
    except (
        OSError,
        http.client.HTTPException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
    ):
        fail(502, "SEARCH_UNAVAILABLE", "检索服务暂不可用，请稍后重试")


def fetch_pdf(db, user, paper):
    def result(code, message):
        return {
            "paper": papers.paper_view(db, paper),
            "download_status": code,
            "message": message,
        }

    if papers.has_current(db, paper):
        return result("existing", "已在论文库，保留已有全文")
    url = paper.open_pdf_url
    if not url:
        return result("metadata", "题录已保存，该来源未提供可获取的全文")
    db.commit()
    try:
        data = outbound.request(url, FILE_LIMIT)
        file = PdfInput(BytesIO(data), "paper.pdf")
        if not papers.store_download(db, user, paper, file):
            return result("existing", "保留已有全文")
        return result("saved", "已保存题录和全文")
    except outbound.ExternalError as error:
        why = (
            "单文件超过大小上限"
            if error.code == "FILE_TOO_LARGE"
            else "来源不可访问或未提供公开 PDF"
        )
        return result(error.code, "题录已保存，全文未保存：" + why)
    except BusinessError as exc:
        db.rollback()
        if exc.code == "NOT_FOUND":
            raise
        return result(exc.code, "题录已保存，全文未保存：" + exc.message)
    except OSError:
        db.rollback()
        return result("STORAGE_ERROR", "题录已保存，全文写入失败")


def save(hit: Hit, user: Account, db: Session):
    hit.verify(user.id)
    meta = Metadata(
        title=hit.title,
        authors=", ".join(hit.authors)[:5000],
        year=hit.year,
        doi=hit.doi,
        source=hit.source,
        source_id=hit.source_id,
    )
    paper = papers.save_source(db, user, meta, hit)
    return fetch_pdf(db, user, paper)


def retry_fetch(paper_id: UUID, user: Account, db: Session):
    return fetch_pdf(db, user, papers.require_paper(db, user, paper_id))
