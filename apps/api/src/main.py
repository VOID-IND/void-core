import asyncio
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from src.core.config import settings
from src.core.database import async_session_maker
from src.api.v1.app_registry import PLATFORM_API_VERSION
from src.api.v1.router import api_v1_router
from src.api.v1.mcp import router as mcp_root_router
from src.api.v1.oauth import router as oauth_root_router
from src.services.scheduling_service import SchedulingService
from src.services.build_queue import build_worker_loop
from src.services.github_marketplace import GitHubSourceVerifier

logger = logging.getLogger(__name__)


async def _reminder_worker_loop() -> None:
    """Background loop polling PostgreSQL scheduled_jobs via FOR UPDATE SKIP LOCKED."""
    while True:
        try:
            async with async_session_maker() as session:
                await SchedulingService.process_due_jobs(session)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Reminder worker iteration error: %s", exc)
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    workers = []
    if settings.local_extension_platform and settings.LATTICE_DISTRIBUTED_ENABLED:
        from src.services.lattice_live import listen
        workers.append(asyncio.create_task(listen()))
    if not os.getenv("VERCEL"):
        workers.append(asyncio.create_task(_reminder_worker_loop()))
    if settings.local_extension_platform and settings.github_builds_available:
        source = getattr(_app.state, "github_build_source", GitHubSourceVerifier())
        workers.append(asyncio.create_task(build_worker_loop(async_session_maker, source, PLATFORM_API_VERSION)))
    try:
        yield
    finally:
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)


app = FastAPI(
    title="VOID Operating System API",
    description="Backend API for personal project, task, knowledge, competition & collaboration operating system.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.FRONTEND_ORIGIN.rstrip("/"),
        settings.HOSTED_EXTENSION_FRONTEND_ORIGIN,
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom validation error handler
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "data": None,
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Invalid request parameters",
                "details": [
                    {"type": error["type"], "loc": error["loc"], "msg": error["msg"]}
                    for error in exc.errors()
                ],
            }
        }
    )

# Root Health Check
@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": "void-api",
        "version": "0.1.0",
        "database": "supabase-postgres"
    }


@app.get("/health/extensions", tags=["Health"], include_in_schema=False)
async def extension_health_check():
    if not settings.hosted_extension_platform:
        return JSONResponse({"status": "disabled"}, status_code=404, headers={"Cache-Control": "no-store"})
    try:
        async with async_session_maker() as session:
            ready, tool_invocations = (await session.execute(text(
                "SELECT to_regclass('publisher_build_logs') IS NOT NULL, "
                "to_regclass('extension_tool_invocations') IS NOT NULL"
            ))).one()
    except SQLAlchemyError:
        ready = tool_invocations = False
    return JSONResponse(
        {"status": "ready" if ready else "unavailable", "tool_invocations": tool_invocations},
        status_code=200 if ready else 503,
        headers={"Cache-Control": "no-store"},
    )

# Mount API V1
app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)
app.include_router(mcp_root_router)
app.include_router(oauth_root_router)
