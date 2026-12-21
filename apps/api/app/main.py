import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router
from app.core.config import get_settings
from app.services.prompt_files import open_prompt_root


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    root_fd = open_prompt_root(settings.prompt_root)
    app.state.prompt_root_fd = root_fd
    try:
        yield
    finally:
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
