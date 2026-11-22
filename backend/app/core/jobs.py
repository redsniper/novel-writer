"""Async job runner and in-memory event bus.

Only one job may run per session. Jobs are persisted on every lifecycle
transition; a process restart marks unfinished jobs as ``interrupted`` rather
than pretending they are still running.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ..config import new_id, sanitize_error, utc_now
from .agents import ModelError, ModelUnavailable
from .errors import AppError
from .schemas import JobRecord
from .store import SessionStore, StoreError


@dataclass
class Event:
    id: str
    type: str
    session_id: str
    data: dict
    created_at: str = field(default_factory=utc_now)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "session_id": self.session_id,
            "data": self.data,
            "created_at": self.created_at,
        }


class EventBus:
    """Fan-out with a short replay buffer for reconnects."""

    def __init__(self, history: int = 80) -> None:
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self._history: dict[str, deque[Event]] = defaultdict(
            lambda: deque(maxlen=history)
        )

    def publish(self, session_id: str, event_type: str, data: dict) -> Event:
        event = Event(
            id=new_id("evt"), type=event_type, session_id=session_id, data=data
        )
        self._history[session_id].append(event)
        for queue in list(self._subscribers.get(session_id, [])):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # A slow browser must not block the generation job.
                pass
        return event

    def subscribe(self, session_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers[session_id].append(queue)
        return queue

    def unsubscribe(self, session_id: str, queue: asyncio.Queue) -> None:
        if queue in self._subscribers.get(session_id, []):
            self._subscribers[session_id].remove(queue)

    def recent(self, session_id: str) -> list[dict]:
        return [event.as_dict() for event in self._history.get(session_id, [])]


@dataclass
class JobContext:
    """Handed to a job runner for progress and streaming."""

    job: JobRecord
    bus: EventBus

    async def progress(self, message: str, percent: int | None = None) -> None:
        self.job.message = message
        if percent is not None:
            self.job.progress = max(0, min(100, percent))
        self.bus.publish(
            self.job.session_id,
            "job",
            {
                "job": self.job.model_dump(mode="json"),
                "message": message,
                "progress": self.job.progress,
            },
        )

    async def log(self, message: str) -> None:
        self.bus.publish(
            self.job.session_id,
            "log",
            {"job_id": self.job.id, "message": message},
        )

    async def delta(self, text: str) -> None:
        if not text:
            return
        self.bus.publish(
            self.job.session_id,
            "delta",
            {"job_id": self.job.id, "text": text},
        )

    def check_cancelled(self) -> None:
        if self.job.status == "cancelled":
            raise asyncio.CancelledError()


JobRunner = Callable[[JobContext], Awaitable[dict[str, Any]]]


class JobManager:
    def __init__(self, store: SessionStore, bus: EventBus) -> None:
        self.store = store
        self.bus = bus
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._loaded_sessions: set[str] = set()

    # -- persistence/lifecycle -------------------------------------------
    def load(self, session_id: str) -> None:
        if session_id in self._loaded_sessions:
            return
        records = self.store.load_jobs(session_id)
        changed = False
        for record in records:
            if record.status in {"queued", "running"}:
                record.status = "interrupted"
                record.error = "应用在任务完成前退出，已标记为中断。请重试。"
                record.finished_at = utc_now()
                changed = True
            self._jobs[record.id] = record
        self._loaded_sessions.add(session_id)
        if changed:
            self._save_session(session_id)

    def recover_all(self) -> None:
        for summary in self.store.list_sessions():
            try:
                self.load(summary.id)
            except StoreError:
                continue

    def _save_session(self, session_id: str) -> None:
        records = [job for job in self._jobs.values() if job.session_id == session_id]
        records.sort(key=lambda job: job.created_at)
        try:
            self.store.save_jobs(session_id, records)
        except StoreError:
            pass

    def jobs_for_session(self, session_id: str) -> list[JobRecord]:
        self.load(session_id)
        records = [job for job in self._jobs.values() if job.session_id == session_id]
        return sorted(records, key=lambda job: job.created_at, reverse=True)

    def active_for_session(self, session_id: str) -> JobRecord | None:
        self.load(session_id)
        for job in self._jobs.values():
            if job.session_id == session_id and job.status in {"queued", "running"}:
                return job
        return None

    def get(self, job_id: str) -> JobRecord:
        job = self._jobs.get(job_id)
        if not job:
            raise AppError("任务不存在。", status_code=404, code="JOB_NOT_FOUND")
        return job

    # -- execution --------------------------------------------------------
    def start(
        self,
        *,
        session_id: str,
        kind: str,
        title: str,
        runner: JobRunner,
    ) -> JobRecord:
        self.load(session_id)
        active = self.active_for_session(session_id)
        if active:
            raise AppError(
                "这个项目已有任务在进行，请等待完成或取消后再试。",
                status_code=409,
                code="JOB_RUNNING",
                detail=f"当前任务：{active.title}",
                retryable=True,
            )
        job = JobRecord(
            id=new_id("job"),
            session_id=session_id,
            kind=kind,
            title=title,
            status="queued",
            message="排队中…",
        )
        self._jobs[job.id] = job
        self._save_session(session_id)
        self.bus.publish(session_id, "job", {"job": job.model_dump(mode="json")})
        task = asyncio.create_task(self._run(job, runner), name=f"job-{job.id}")
        self._tasks[job.id] = task
        task.add_done_callback(lambda _task: self._tasks.pop(job.id, None))
        return job

    async def _run(self, job: JobRecord, runner: JobRunner) -> None:
        job.status = "running"
        job.started_at = utc_now()
        job.message = "开始…"
        self._save_session(job.session_id)
        self.bus.publish(job.session_id, "job", {"job": job.model_dump(mode="json")})
        context = JobContext(job=job, bus=self.bus)
        try:
            result = await runner(context)
            job.status = "succeeded"
            job.progress = 100
            job.message = "完成"
            job.result = result or {}
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.message = "已取消"
            job.error = "任务已取消。"
            raise
        except ModelUnavailable as exc:
            job.status = "failed"
            job.error = sanitize_error(exc)
        except ModelError as exc:
            job.status = "failed"
            job.error = sanitize_error(exc)
        except AppError as exc:
            job.status = "failed"
            job.error = exc.message
            job.result = {"error": exc.payload()}
        except StoreError as exc:
            job.status = "failed"
            job.error = sanitize_error(exc)
        except Exception as exc:  # noqa: BLE001 - last-resort job guard
            job.status = "failed"
            job.error = sanitize_error(exc)
        finally:
            job.finished_at = utc_now()
            if job.status == "succeeded":
                job.message = "完成"
            elif job.status == "failed":
                job.message = "失败"
            self._save_session(job.session_id)
            self.bus.publish(
                job.session_id,
                "job",
                {"job": job.model_dump(mode="json")},
            )
            if job.status == "failed" and job.error:
                self.bus.publish(
                    job.session_id,
                    "error",
                    {"job_id": job.id, "message": job.error},
                )

    async def cancel(self, job_id: str) -> JobRecord:
        job = self.get(job_id)
        task = self._tasks.get(job_id)
        if task and not task.done():
            job.status = "cancelled"
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        elif job.status in {"queued", "running"}:
            job.status = "interrupted"
            job.finished_at = utc_now()
            job.message = "已中断"
            self._save_session(job.session_id)
            self.bus.publish(
                job.session_id, "job", {"job": job.model_dump(mode="json")}
            )
        return self.get(job_id)

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
