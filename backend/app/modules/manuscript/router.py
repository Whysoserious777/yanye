from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse, Response

from app.common.dependencies import Db, User
from app.core.exceptions import fail
from app.modules.llm.router import credential

from . import (
    chat_stream,
    discussion,
    editor,
    front_matter,
    generation,
    literature,
    outline,
    results,
    rewrite,
    service,
)
from .model import Manuscript, Material
from .schema import (
    Approval,
    Draft,
    Generate,
    MapSelection,
    MaterialRole,
    Notes,
    Outline,
    Parse,
    Question,
    RenameDiscussion,
    Send,
)

router = APIRouter(tags=["写作与研究材料"])


@router.get("/manuscripts/{key}/editor")
def editor_data(key: UUID, user: User, db: Db):
    draft = editor.manuscript(db, user, key)
    return {
        "version": draft.lock_version,
        "papers": draft.papers,
        "references": editor.catalog(db, draft),
        "detached": editor.detached(db, draft),
        "front_matter": draft.front_matter,
        "figures": [{"id": f.id, "name": f.name} for f in editor.figures(db, draft)],
        "style": draft.citation_style,
    }


@router.put("/manuscripts/{key}/chapters/{index}")
def edit_chapter(
    key: UUID,
    index: int,
    data: editor.Edit,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return editor.edit(db, user, key, if_match, index, data)


@router.get("/manuscripts/{key}/revisions")
def versions(key: UUID, user: User, db: Db):
    return editor.history(db, user, key)


@router.post("/manuscripts/{key}/revisions")
def name_version(
    key: UUID, data: editor.Named, user: User, db: Db, if_match: str = Header()
):
    return editor.save(db, user, key, if_match, data)


@router.get("/manuscripts/{key}/revisions/{rid}")
def show_version(key: UUID, rid: UUID, user: User, db: Db):
    row = editor.revision(db, user, editor.manuscript(db, user, key), rid)
    return dict(editor.info(row), **row.content)


@router.post("/revisions/{rid}/restore")
def restore_version(
    rid: UUID, data: editor.Confirm, user: User, db: Db, if_match: str = Header()
):
    return editor.restore(db, user, rid, if_match)


@router.post("/manuscripts/{key}/citations/suggest")
def suggest(key: UUID, data: editor.Suggest, user: User, db: Db):
    return editor.suggest(db, user, key, data)


@router.put("/manuscripts/{key}/abstracts")
def save_abstracts(
    key: UUID,
    data: front_matter.FrontMatter,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return front_matter.save(db, user, key, if_match, data)


@router.post("/manuscripts/{key}/abstracts/preview")
def abstract_preview(key: UUID, user: User, db: Db, if_match: str = Header()):
    return front_matter.generate(db, user, key, if_match)


@router.post("/manuscripts/{key}/abstracts/generate")
def generate_abstracts(
    key: UUID,
    data: Generate,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return front_matter.generate(db, user, key, if_match, data, credential(request))


@router.put("/manuscripts/{key}/references/{paper_id}")
def repair_reference(
    key: UUID,
    paper_id: UUID,
    data: editor.Bibliography,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return editor.repair(db, user, key, if_match, paper_id, data)


@router.post("/manuscripts/{key}/export")
def download(
    key: UUID,
    data: editor.Download,
    user: User,
    db: Db,
    if_match: str | None = Header(None),
):
    draft = editor.manuscript(db, user, key)
    if not data.revision_id and (if_match or "").strip('"') != str(draft.lock_version):
        fail(409, "STALE_DRAFT", "请刷新至最新版本再导出")
    mime, ext = {
        "md": ("text/markdown", "md"),
        "latex": ("application/zip", "zip"),
        "pdf": ("application/pdf", "pdf"),
        "docx": (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
    }[data.format]
    return Response(
        editor.render(db, user, draft, data),
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="manuscript.{ext}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/manuscripts/{key}/chapters/{index}/preview")
def rewrite_cost(
    key: UUID,
    index: int,
    data: rewrite.RequestEdit,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return rewrite.preview(db, user, key, if_match, index, data)


@router.post("/manuscripts/{key}/chapters/{index}/regenerate")
def rewrite_chapter(
    key: UUID,
    index: int,
    data: rewrite.Start,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return rewrite.generate(db, user, key, if_match, index, data, credential(request))


@router.post("/manuscripts/{key}/chapters/{index}/apply")
def apply_chapter(
    key: UUID, index: int, data: Generate, user: User, db: Db, if_match: str = Header()
):
    return rewrite.apply(db, user, key, if_match, index, data)


@router.post("/projects/{project_id}/literature-map")
def literature_map(project_id: UUID, data: MapSelection, user: User, db: Db):
    return literature.for_project(db, user, project_id, data.papers)


@router.get("/manuscripts/{key}/writing")
def writing(key: UUID, user: User, db: Db):
    return generation.status(db, user, key)


@router.post("/manuscripts/{key}/writing/preview")
def estimate_writing(
    key: UUID, data: generation.Options, user: User, db: Db, if_match: str = Header()
):
    return generation.preview(
        db,
        user,
        key,
        if_match,
        data.mode,
        data.total_target,
        data.chapter_targets,
        data.review_units,
    )


@router.post("/manuscripts/{key}/writing", status_code=202)
def write(
    key: UUID,
    data: generation.Start,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return generation.start(
        db,
        user,
        key,
        if_match,
        data,
        request.state.login_session.id,
        credential(request),
    )


@router.post("/manuscripts/{key}/writing/action")
def change_writing(
    key: UUID,
    data: generation.Action,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    secret = credential(request) if request.headers.get("X-Model-Key") else None
    return generation.change(
        db, user, key, if_match, data, request.state.login_session.id, secret
    )


@router.put("/manuscripts/{key}/writing/chapters/{index}")
def save_body(
    key: UUID,
    index: int,
    data: generation.Body,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return generation.edit(db, user, key, if_match, index, data)


@router.get("/manuscripts/{key}/discussions")
def threads(key: UUID, user: User, db: Db):
    return discussion.history(db, user, key)


@router.get("/manuscripts/{key}/discussions/{tid}")
def thread(key: UUID, tid: UUID, user: User, db: Db):
    return discussion.view(discussion.read(db, user, key, tid))


@router.delete("/manuscripts/{key}/discussions/{tid}")
def delete_discussion(key: UUID, tid: UUID, user: User, db: Db, revision: int):
    return discussion.remove(db, user, key, tid, revision)


@router.patch("/manuscripts/{key}/discussions/{tid}")
def rename(key: UUID, tid: UUID, data: RenameDiscussion, user: User, db: Db):
    return discussion.rename(db, user, key, tid, data)


@router.post("/manuscripts/{key}/discussions/preview")
def chat_preview(
    key: UUID, data: Question, user: User, db: Db, if_match: str = Header()
):
    return discussion.preview(db, user, key, if_match, data)


@router.post("/manuscripts/{key}/discussions")
def chat(
    key: UUID,
    data: Send,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    if "application/x-ndjson" in request.headers.get("accept", ""):
        return chat_stream.respond(user.id, key, if_match, data, credential(request))
    return discussion.send(db, user, key, if_match, data, credential(request))


@router.get("/projects/{project_id}/materials")
def materials(project_id: UUID, user: User, db: Db):
    return service.listing(db, user, project_id, Material)


@router.post("/projects/{project_id}/materials", status_code=201)
def create(
    project_id: UUID,
    user: User,
    db: Db,
    file: UploadFile | None = None,
    name: str = Form("", max_length=255),
    text: str = Form("", max_length=100000),
    role: Annotated[MaterialRole, Form()] = "note",
):
    return service.create(db, user, project_id, name, text, file, role)


@router.get("/materials/{key}")
def detail(key: UUID, user: User, db: Db):
    return service.get(db, user, Material, key)


@router.get("/materials/{key}/file")
def original(key: UUID, user: User, db: Db):
    row, path = service.original(db, user, key)
    image = row.kind == "image"
    return FileResponse(
        path,
        filename=row.name,
        media_type=row.content["mime"] if image else "application/octet-stream",
        content_disposition_type="inline" if image else "attachment",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/materials/{key}")
def revise(key: UUID, data: Notes, user: User, db: Db):
    return service.revise(db, user, key, data)


@router.get("/materials/{key}/evidence")
def evidence(key: UUID, user: User, db: Db):
    return service.evidence(db, user, key)


@router.post("/materials/{key}/approval")
def approve(key: UUID, data: Approval, user: User, db: Db):
    return service.approve(db, user, key, data)


@router.post("/materials/{key}/parse")
def parse(key: UUID, data: Parse, user: User, db: Db):
    return service.parse(db, user, key, data)


@router.post("/materials/{key}/poll")
def poll(key: UUID, user: User, db: Db):
    return service.poll(db, user, key)


@router.get("/projects/{project_id}/manuscripts")
def manuscripts(project_id: UUID, user: User, db: Db):
    return service.listing(db, user, project_id, Manuscript)


@router.post("/projects/{project_id}/manuscripts", status_code=201)
def create_draft(project_id: UUID, data: Draft, user: User, db: Db):
    return service.save(db, user, data, project_id=project_id)


@router.get("/manuscripts/{key}")
def draft(key: UUID, user: User, db: Db):
    return service.get(db, user, Manuscript, key)


@router.patch("/manuscripts/{key}")
def update_draft(key: UUID, data: Draft, user: User, db: Db, if_match: str = Header()):
    return service.save(db, user, data, key=key, version=if_match)


@router.get("/projects/{project_id}/writing-results")
def choices(project_id: UUID, user: User, db: Db):
    return results.options(db, user, project_id)


@router.post("/manuscripts/{key}/outline/preview")
def preview(key: UUID, user: User, db: Db, if_match: str = Header()):
    return outline.preview(db, user, key, if_match)


@router.post("/manuscripts/{key}/outline")
def generate(
    key: UUID,
    data: Generate,
    request: Request,
    user: User,
    db: Db,
    if_match: str = Header(),
):
    return outline.generate(db, user, key, if_match, data, credential(request))


@router.put("/manuscripts/{key}/outline")
def edit_outline(
    key: UUID, data: Outline, user: User, db: Db, if_match: str = Header()
):
    return outline.save(db, user, key, if_match, data)


@router.post("/manuscripts/{key}/outline/confirm")
def confirm(
    key: UUID, user: User, db: Db, if_match: str = Header(), use_title: bool = False
):
    return outline.save(db, user, key, if_match, use_title=use_title)
