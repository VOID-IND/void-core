import ipaddress
import socket
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.oauth import (
    McpAuditLog,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthToken,
)

MCP_SCOPES: Dict[str, str] = {
    "workspaces:read": "List workspaces and workspace members you have access to",
    "extensions:read": "Discover tools declared by consented applications in your workspace",
    "extensions:actions": "Read or change app records through approved actions",
    "extensions:invoke": "Run approved read-only application tools in your workspace",
    "lattice:read": "Read Core resource titles and relationships in managed workspaces",
    "lattice:write": "Connect, disconnect, and manage Lattice relationships and private views in managed workspaces",
    "knowledge:read": "Search consented application knowledge in your workspace",
    "projects:read": "Read project briefs, links, tech stacks, and documentation",
    "projects:write": "Create and update projects, links, tech stacks, and documentation",
    "competitions:read": "Read hackathons, events, tracks, rounds, and deadlines",
    "competitions:write": "Create and update hackathons, events, tracks, and rounds",
    "tasks:read": "List tasks, statuses, priorities, and assignees",
    "tasks:write": "Create, update, and assign tasks",
    "researches:read": "Read research papers and document pages",
    "researches:write": "Create, update, and rectify research papers",
    "share:write": "Create and configure shareable links for briefs and research papers",
    "offline_access": "Maintain persistent access via refresh tokens",
}

TOOL_REQUIRED_SCOPE: Dict[str, str] = {
    "list_workspaces": "workspaces:read",
    "discover_extension_tools": "extensions:read",
    "invoke_extension_tool": "extensions:invoke",
    "lattice_get_neighborhood": "lattice:read",
    "lattice_search_elements": "lattice:read",
    "lattice_find_path": "lattice:read",
    "lattice_list_events": "lattice:read",
    "lattice_list_views": "lattice:read",
    "lattice_set_relationship": "lattice:write",
    "lattice_manage_view": "lattice:write",
    "discover_extension_knowledge": "knowledge:read",
    "search_extension_knowledge": "knowledge:read",
    "list_workspace_members": "workspaces:read",
    "list_projects": "projects:read",
    "get_project": "projects:read",
    "create_project": "projects:write",
    "update_project": "projects:write",
    "list_competitions": "competitions:read",
    "get_competition": "competitions:read",
    "create_competition": "competitions:write",
    "update_competition": "competitions:write",
    "list_tasks": "tasks:read",
    "create_task": "tasks:write",
    "update_task": "tasks:write",
    "list_researches": "researches:read",
    "get_research": "researches:read",
    "create_research": "researches:write",
    "update_research": "researches:write",
    "configure_share_link": "share:write",
    "get_ai_usage_and_quotas": "workspaces:read",
}

_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def enforce_rate_limit(key: str, limit: int = 90, window_seconds: int = 60) -> None:
    """In-process sliding-window rate limiter for OAuth and MCP endpoints."""
    now = time.monotonic()
    q = _rate_buckets[key]
    cutoff = now - window_seconds
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
        )
    q.append(now)


def is_valid_redirect_uri(uri: str) -> bool:
    try:
        parsed = urlparse(uri)
    except Exception:
        return False
    if parsed.scheme == "https" and bool(parsed.netloc):
        return True
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    return False


def _assert_public_https_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(status_code=400, detail="CIMD client_id must be a valid https:// URL")
    try:
        infos = socket.getaddrinfo(parsed.hostname, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise HTTPException(status_code=400, detail="Unable to resolve CIMD host")
    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise HTTPException(status_code=400, detail="CIMD host resolves to a restricted network address")


def normalize_scopes(raw_scope: Optional[str]) -> List[str]:
    if not raw_scope:
        return list(MCP_SCOPES.keys())
    requested = [s.strip() for s in raw_scope.split() if s.strip()]
    valid = [s for s in requested if s in MCP_SCOPES]
    return valid or list(MCP_SCOPES.keys())


async def resolve_oauth_client(client_id: str, db: AsyncSession) -> Optional[OAuthClient]:
    """Resolve a client from DCR database or fetch Client ID Metadata Document (CIMD)."""
    existing = (
        await db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id))
    ).scalar_one_or_none()
    if existing:
        return existing

    # CIMD support: client_id is an https:// URL pointing to a JSON metadata document
    if client_id.startswith("https://"):
        _assert_public_https_url(client_id)
        try:
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
                resp = await client.get(client_id, headers={"Accept": "application/json"})
            if resp.status_code != 200:
                return None
            meta = resp.json()
        except Exception:
            return None

        if not isinstance(meta, dict) or meta.get("client_id") != client_id:
            return None
        redirect_uris = meta.get("redirect_uris")
        if not isinstance(redirect_uris, list) or not all(isinstance(u, str) and is_valid_redirect_uri(u) for u in redirect_uris):
            return None

        cimd_client = OAuthClient(
            client_id=client_id,
            client_name=str(meta.get("client_name") or urlparse(client_id).hostname or "External MCP Client")[:200],
            redirect_uris=redirect_uris,
            grant_types=meta.get("grant_types") or ["authorization_code", "refresh_token"],
            response_types=meta.get("response_types") or ["code"],
            token_endpoint_auth_method=str(meta.get("token_endpoint_auth_method") or "none"),
            scope=meta.get("scope"),
            is_cimd=True,
        )
        db.add(cimd_client)
        await db.flush()
        return cimd_client

    return None


async def record_mcp_audit(
    db: AsyncSession,
    *,
    user_id: Optional[uuid.UUID],
    client_id: Optional[str],
    auth_method: str,
    workspace_id: Optional[uuid.UUID],
    action: str,
    status_val: str,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        McpAuditLog(
            user_id=user_id,
            client_id=client_id,
            auth_method=auth_method,
            workspace_id=workspace_id,
            action=action,
            status=status_val,
            detail=detail,
        )
    )
    await db.flush()
