"""FastAPI application factory and CLI entrypoint for Novel Writer."""

from __future__ import annotations

import argparse
import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import router
from .config import Settings
from .core.agents import Runtime, make_runtime
from .core.errors import AppError
from .core.jobs import EventBus, JobManager
from .core.service import NovelService
from .core.store import SessionStore, StoreError
from .core.wiki import WikiWriter

APP_VERSION = "0.1.0"


def create_app(
    settings: Settings | None = None, runtime: Runtime | None = None
) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.ensure_dirs()
    store = SessionStore(settings.data_dir)
    wiki = WikiWriter(store)
    bus = EventBus()
    jobs = JobManager(store, bus)
    runtime = runtime or make_runtime(settings)
    service = NovelService(
        store=store,
        runtime=runtime,
        wiki=wiki,
        jobs=jobs,
        bus=bus,
        settings=settings,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        jobs.recover_all()
        yield
        await jobs.shutdown()

    app = FastAPI(
        title="Novel Writer",
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.app_version = APP_VERSION
    app.state.services = service

    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    extra = os.environ.get("NOVEL_WRITER_CORS", "")
    origins += [origin.strip() for origin in extra.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    @app.get("/health")
    async def health():
        return {
            "ok": True,
            "version": APP_VERSION,
            "model": settings.model_id,
            "fake_llm": settings.fake_llm,
            "key_available": settings.key_info.available,
        }

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.payload())

    @app.exception_handler(StoreError)
    async def store_error_handler(_: Request, exc: StoreError):
        status = 404 if exc.code in {"SESSION_NOT_FOUND"} else 400
        return JSONResponse(
            status_code=status,
            content={
                "code": exc.code,
                "message": str(exc),
                "detail": "",
                "retryable": False,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "code": "REQUEST_VALIDATION",
                "message": "请求格式不正确。",
                "detail": str(exc.errors())[:2000],
                "retryable": False,
            },
        )

    app.include_router(router)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Novel Writer local backend")
    parser.add_argument(
        "--host", default=os.environ.get("NOVEL_WRITER_HOST", "127.0.0.1")
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("NOVEL_WRITER_PORT", "8765"))
    )
    parser.add_argument(
        "--data-dir", default=os.environ.get("NOVEL_WRITER_DATA_DIR", "")
    )
    parser.add_argument("--token", default=os.environ.get("NOVEL_WRITER_TOKEN", ""))
    parser.add_argument("--fake-llm", action="store_true", default=False)
    args = parser.parse_args()

    settings = Settings.from_env()
    settings.host = args.host
    settings.port = args.port
    if args.data_dir:
        from pathlib import Path

        settings.data_dir = Path(args.data_dir).expanduser().resolve()
    if args.token:
        settings.token = args.token.strip()
    if args.fake_llm:
        settings.fake_llm = True
    settings.ensure_dirs()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        access_log=False,
    )


if __name__ == "__main__":
    main()
