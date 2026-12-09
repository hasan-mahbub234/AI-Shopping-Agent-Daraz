import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.account import get_chrome_account
from app.agent.runner import TaskRunner
from app.api.addresses import router as addresses_router
from app.api.chat import router as chat_router
from app.api.settings import router as settings_router
from app.api.tasks import router as tasks_router
from app.config import get_settings
from app.db import engine, init_db

settings = get_settings()
logging.basicConfig(
    level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    await init_db()
    runner = TaskRunner(settings)
    app.state.runner = runner
    await runner.start()
    yield
    await runner.stop()
    await engine.dispose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(tasks_router, prefix=settings.api_v1_prefix)
app.include_router(addresses_router, prefix=settings.api_v1_prefix)
app.include_router(chat_router, prefix=settings.api_v1_prefix)
app.include_router(settings_router, prefix=settings.api_v1_prefix)


@app.get("/health")
async def health() -> dict:
    runner: TaskRunner = app.state.runner
    return {
        "ok": True,
        "llm": runner.brain.enabled,
        "model": settings.llm_model if runner.brain.enabled else None,
        "headless": settings.headless,
        "chrome_account": await get_chrome_account(),  # set on the Account page
        "running_task": str(runner.current) if runner.current else None,
    }
