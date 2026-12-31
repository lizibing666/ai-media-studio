import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router
from app.core.config import get_settings
from app.db.migrate import run_migrations
from app.db.session import get_engine
from app.services.prompt_files import open_prompt_root
from app.services.workflow_reaper import start_reaper, stop_reaper


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.auto_migrate:
        run_migrations()
    root_fd = open_prompt_root(settings.prompt_root)
    app.state.prompt_root_fd = root_fd
    reaper = None
    try:
        if settings.workflow_reaper_enabled or settings.workflow_lease_mode_enabled:
            reaper = start_reaper(get_engine(), settings)
        app.state.workflow_reaper = reaper
        yield
    finally:
        stop_reaper()
        app.state.workflow_reaper = None
        if getattr(app.state, "prompt_root_fd", None) == root_fd:
            app.state.prompt_root_fd = None
        os.close(root_fd)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
