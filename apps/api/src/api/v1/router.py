from src.api.v1.lattice import router as lattice_router
from fastapi import APIRouter
from src.api.v1.auth import router as auth_router
from src.api.v1.control import router as control_router
from src.api.v1.workspaces import router as workspaces_router
from src.api.v1.projects import router as projects_router
from src.api.v1.tasks import router as tasks_router
from src.api.v1.competitions import router as competitions_router
from src.api.v1.ingestion import router as ingestion_router
from src.api.v1.calendar import router as calendar_router
from src.api.v1.search import router as search_router
from src.api.v1.sticky_notes import router as sticky_notes_router
from src.api.v1.ai import router as ai_router
from src.api.v1.shares import router as shares_router
from src.api.v1.researches import router as researches_router
from src.api.v1.mcp import router as mcp_router
from src.api.v1.oauth import router as oauth_router
from src.api.v1.discover import router as discover_router
from src.api.v1.chat import router as chat_router
from src.api.v1.push import router as push_router
from src.api.v1.app_registry import router as app_registry_router
from src.api.v1.marketplace import router as marketplace_router
from src.api.v1.developer_portal import router as developer_portal_router
from src.api.v1.extension_host import router as extension_host_router
from src.api.v1.sandbox_ui import router as sandbox_router, storage_router as sandbox_storage_router
from src.api.v1.app_runtime import router as app_runtime_router
from src.api.v1.dev_sessions import router as dev_sessions_router
from src.api.v1.extension_storage import credential_router, router as extension_storage_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(control_router)
api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(tasks_router)
api_v1_router.include_router(ingestion_router)
api_v1_router.include_router(competitions_router)
api_v1_router.include_router(calendar_router)
api_v1_router.include_router(search_router)
api_v1_router.include_router(sticky_notes_router)
api_v1_router.include_router(ai_router)
api_v1_router.include_router(shares_router)
api_v1_router.include_router(researches_router)
api_v1_router.include_router(mcp_router)
api_v1_router.include_router(oauth_router)
api_v1_router.include_router(discover_router)
api_v1_router.include_router(chat_router)
api_v1_router.include_router(push_router)
api_v1_router.include_router(app_registry_router)
api_v1_router.include_router(credential_router)
api_v1_router.include_router(extension_storage_router)
api_v1_router.include_router(extension_host_router)
api_v1_router.include_router(sandbox_router)
api_v1_router.include_router(sandbox_storage_router)
api_v1_router.include_router(app_runtime_router)
api_v1_router.include_router(dev_sessions_router)
api_v1_router.include_router(marketplace_router)
api_v1_router.include_router(developer_portal_router)

api_v1_router.include_router(lattice_router)
