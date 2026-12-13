"""HTTP API for the local Novel Writer service."""

from __future__ import annotations

import asyncio
import hmac
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..core.errors import AppError
from ..core.schemas import (
    CharacterBundle,
    OutlineBundle,
    StoryBrief,
    StoryOverview,
    WritingGuidance,
)
from ..core.store import StoreError

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


def _expected_token(request: Request) -> str:
    return request.app.state.settings.token


async def require_token(
    request: Request,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> None:
    expected = _expected_token(request)
    if not expected:
        return
    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    elif token:
        provided = token
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing launch token.")


def services(request: Request):
    return request.app.state.services


def _optional(call):
    """Return None instead of 404 for a not-yet-created artifact."""
    try:
        return call()
    except AppError as exc:
        if exc.status_code == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class CreateProjectBody(BaseModel):
    seed: str = Field(min_length=1, max_length=20000)
    title: str = Field(default="", max_length=120)
    language: Literal["zh-CN", "en"] = "zh-CN"


class MessageBody(BaseModel):
    message: str = Field(min_length=1, max_length=20000)


class FeedbackBody(BaseModel):
    feedback: str = Field(default="", max_length=8000)


class BriefBody(BaseModel):
    brief: StoryBrief


class OverviewBody(BaseModel):
    overview: StoryOverview


class CharactersBody(BaseModel):
    characters: CharacterBundle


class OutlineBody(BaseModel):
    outline: OutlineBundle


class GuidanceBody(BaseModel):
    guidance: WritingGuidance


class ChapterBody(BaseModel):
    text: str = Field(min_length=1, max_length=500_000)


class ExportBody(BaseModel):
    format: Literal["txt", "pdf", "epub"]


# ---------------------------------------------------------------------------
# Health / config / sessions
# ---------------------------------------------------------------------------


@router.get("/config")
async def get_config(request: Request, _: None = Depends(require_token)):
    settings = request.app.state.settings
    return {
        "model": settings.model_id,
        "fake_llm": settings.fake_llm,
        "key": settings.key_info.public(),
        "data_dir": str(settings.data_dir),
        "default_language": "zh-CN",
        "app_version": request.app.state.app_version,
    }


@router.get("/sessions")
async def list_sessions(request: Request, _: None = Depends(require_token)):
    return {
        "sessions": [
            s.model_dump(mode="json") for s in services(request).list_projects()
        ]
    }


@router.post("/sessions", status_code=201)
async def create_session(
    body: CreateProjectBody, request: Request, _: None = Depends(require_token)
):
    state = services(request).create_project(
        seed=body.seed, title=body.title, language=body.language
    )
    return {"state": state.model_dump(mode="json")}


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    state = services(request).get_state(session_id)
    return {"state": state.model_dump(mode="json")}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    services(request).delete_project(session_id)
    return {"ok": True}


@router.get("/sessions/{session_id}/messages")
async def get_messages(
    session_id: str,
    limit: int = Query(default=80, ge=1, le=300),
    request: Request = None,  # type: ignore[assignment]
    _: None = Depends(require_token),
):
    messages = services(request).get_messages(session_id, limit=limit)
    return {"messages": [m.model_dump(mode="json") for m in messages]}


@router.get("/sessions/{session_id}/jobs")
async def get_jobs(session_id: str, request: Request, _: None = Depends(require_token)):
    jobs = services(request).get_jobs(session_id)
    return {"jobs": [j.model_dump(mode="json") for j in jobs]}


@router.get("/sessions/{session_id}/usage")
async def get_usage(
    session_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _: None = Depends(require_token),
):
    report = services(request).get_usage(session_id, limit=limit)
    return report.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Intake / chat / stage actions
# ---------------------------------------------------------------------------


@router.post("/sessions/{session_id}/intake", status_code=202)
async def intake(
    session_id: str,
    body: MessageBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).start_intake(session_id, body.message)


@router.post("/sessions/{session_id}/chat", status_code=202)
async def chat(
    session_id: str,
    body: MessageBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).start_chat(session_id, body.message)


@router.put("/sessions/{session_id}/brief")
async def save_brief(
    session_id: str, body: BriefBody, request: Request, _: None = Depends(require_token)
):
    state = await services(request).save_brief(session_id, body.brief)
    return {"state": state.model_dump(mode="json")}


@router.post("/sessions/{session_id}/stages/{stage}/generate", status_code=202)
async def generate_stage(
    session_id: str,
    stage: str,
    body: FeedbackBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).start_stage_generation(session_id, stage, body.feedback)


@router.post("/sessions/{session_id}/stages/{stage}/approve")
async def approve_stage(
    session_id: str, stage: str, request: Request, _: None = Depends(require_token)
):
    state = services(request).approve(session_id, stage)
    return {"state": state.model_dump(mode="json")}


@router.post("/sessions/{session_id}/stages/{stage}/reopen")
async def reopen_stage(
    session_id: str, stage: str, request: Request, _: None = Depends(require_token)
):
    state = services(request).reopen(session_id, stage)
    return {"state": state.model_dump(mode="json")}


@router.put("/sessions/{session_id}/overview")
async def save_overview(
    session_id: str,
    body: OverviewBody,
    request: Request,
    _: None = Depends(require_token),
):
    state = await services(request).save_overview(session_id, body.overview)
    return {"state": state.model_dump(mode="json")}


@router.put("/sessions/{session_id}/characters")
async def save_characters(
    session_id: str,
    body: CharactersBody,
    request: Request,
    _: None = Depends(require_token),
):
    state = await services(request).save_characters(session_id, body.characters)
    return {"state": state.model_dump(mode="json")}


@router.put("/sessions/{session_id}/outline")
async def save_outline(
    session_id: str,
    body: OutlineBody,
    request: Request,
    _: None = Depends(require_token),
):
    state = await services(request).save_outline(session_id, body.outline)
    return {"state": state.model_dump(mode="json")}


@router.get("/sessions/{session_id}/guidance")
async def get_guidance(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    guidance = services(request).get_guidance(session_id)
    return {"guidance": guidance.model_dump(mode="json")}


@router.put("/sessions/{session_id}/guidance")
async def save_guidance(
    session_id: str,
    body: GuidanceBody,
    request: Request,
    _: None = Depends(require_token),
):
    state, guidance = await services(request).save_guidance(
        session_id, body.guidance
    )
    return {
        "state": state.model_dump(mode="json"),
        "guidance": guidance.model_dump(mode="json"),
    }


@router.get("/sessions/{session_id}/artifacts/{kind}")
async def get_artifact(
    session_id: str, kind: str, request: Request, _: None = Depends(require_token)
):
    value = _optional(lambda: services(request).get_artifact(session_id, kind))
    return {"kind": kind, "artifact": value.model_dump(mode="json") if value else None}


@router.get("/sessions/{session_id}/outline")
async def get_outline(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    outline = _optional(lambda: services(request).get_outline(session_id))
    return {"outline": outline.model_dump(mode="json") if outline else None}


@router.get("/sessions/{session_id}/chapters")
async def list_chapters(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    store = services(request).store
    state = services(request).get_state(session_id)
    chapters = []
    for meta in state.chapter_index:
        draft = store.load_chapter(session_id, meta.number)
        chapters.append(
            {
                "meta": meta.model_dump(mode="json"),
                "has_draft": draft is not None,
            }
        )
    return {"chapters": chapters}


@router.get("/sessions/{session_id}/chapters/{number}")
async def get_chapter(
    session_id: str, number: int, request: Request, _: None = Depends(require_token)
):
    chapter = _optional(lambda: services(request).get_chapter(session_id, number))
    return {"chapter": chapter.model_dump(mode="json") if chapter else None}


@router.get("/sessions/{session_id}/chapters/{number}/proof")
async def get_proof(
    session_id: str, number: int, request: Request, _: None = Depends(require_token)
):
    proof = _optional(lambda: services(request).get_proof(session_id, number))
    return {"proof": proof.model_dump(mode="json") if proof else None}


@router.get("/sessions/{session_id}/audit")
async def get_audit(
    session_id: str, request: Request, _: None = Depends(require_token)
):
    audit = _optional(lambda: services(request).get_audit(session_id))
    return {"audit": audit.model_dump(mode="json") if audit else None}


# ---------------------------------------------------------------------------
# Chapters / proofread
# ---------------------------------------------------------------------------


@router.post("/sessions/{session_id}/chapters/{number}/generate", status_code=202)
async def generate_chapter(
    session_id: str,
    number: int,
    body: FeedbackBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).start_chapter_generation(session_id, number, body.feedback)


@router.put("/sessions/{session_id}/chapters/{number}")
async def save_chapter(
    session_id: str,
    number: int,
    body: ChapterBody,
    request: Request,
    _: None = Depends(require_token),
):
    state = await services(request).save_chapter(session_id, number, body.text)
    return {"state": state.model_dump(mode="json")}


@router.post("/sessions/{session_id}/proofread/audit", status_code=202)
async def audit(session_id: str, request: Request, _: None = Depends(require_token)):
    return services(request).start_audit(session_id)


@router.post("/sessions/{session_id}/chapters/{number}/proofread", status_code=202)
async def proofread(
    session_id: str,
    number: int,
    body: FeedbackBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).start_proofread(session_id, number, body.feedback)


@router.post("/sessions/{session_id}/chapters/{number}/accept-proof")
async def accept_proof(
    session_id: str, number: int, request: Request, _: None = Depends(require_token)
):
    state = await services(request).accept_proof(session_id, number)
    return {"state": state.model_dump(mode="json")}


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


@router.post("/sessions/{session_id}/exports")
async def export_book(
    session_id: str,
    body: ExportBody,
    request: Request,
    _: None = Depends(require_token),
):
    return services(request).export(session_id, body.format)


@router.get("/sessions/{session_id}/exports/{filename}")
async def download_export(
    session_id: str,
    filename: str,
    request: Request,
    _: None = Depends(require_token),
):
    store = services(request).store
    try:
        path = store.export_path(session_id, Path(filename).name)
    except StoreError as exc:
        raise HTTPException(status_code=404, detail=exc.args[0]) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="导出文件不存在。")
    media = {
        ".txt": "text/plain; charset=utf-8",
        ".pdf": "application/pdf",
        ".epub": "application/epub+zip",
    }.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media, filename=path.name)


# ---------------------------------------------------------------------------
# Jobs / events
# ---------------------------------------------------------------------------


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request, _: None = Depends(require_token)):
    job = await services(request).jobs.cancel(job_id)
    return {"job": job.model_dump(mode="json")}


@router.get("/sessions/{session_id}/events")
async def session_events(
    session_id: str,
    request: Request,
    _: None = Depends(require_token),
):
    svc = services(request)
    # Subscribe before taking the snapshot so an event cannot slip through
    # the gap between state read and live stream attachment.
    queue = svc.bus.subscribe(session_id)
    state = svc.get_state(session_id)
    jobs = svc.jobs.jobs_for_session(session_id)[:20]
    usage = svc.get_usage(session_id, limit=50)
    recent = svc.bus.recent(session_id)

    def pack(event_type: str, data: dict, event_id: str = "") -> str:
        prefix = f"id: {event_id}\n" if event_id else ""
        return f"{prefix}event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def stream():
        try:
            yield "retry: 2500\n\n"
            yield pack(
                "snapshot",
                {
                    "state": state.model_dump(mode="json"),
                    "jobs": [j.model_dump(mode="json") for j in jobs],
                    "usage": usage.model_dump(mode="json"),
                    "recent": recent,
                },
            )
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield pack(event.type, event.data, event.id)
        finally:
            svc.bus.unsubscribe(session_id, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
