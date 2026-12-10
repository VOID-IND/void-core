import calendar
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import async_session_maker
from src.core.security import hash_token_sha256
from src.models.ai_usage import GeminiUsageLog
from src.models.user import User
from src.models.workspace import WorkspaceMembership
from src.services.authorization_service import AuthorizationService

logger = logging.getLogger(__name__)


# Reference Google AI Studio limits per model (Free Tier vs Tier 1 Pay-as-you-go)
MODEL_QUOTAS: Dict[str, Dict[str, Dict[str, int]]] = {
    "gemini-3-flash-preview": {
        "free": {"rpm": 15, "rpd": 1500, "tpm": 250_000},
        "tier1": {"rpm": 1000, "rpd": 10000, "tpm": 1_000_000},
    },
    "gemini-2.5-flash": {
        "free": {"rpm": 10, "rpd": 250, "tpm": 250_000},
        "tier1": {"rpm": 1000, "rpd": 10000, "tpm": 1_000_000},
    },
    "gemini-2.0-flash": {
        "free": {"rpm": 15, "rpd": 1500, "tpm": 1_000_000},
        "tier1": {"rpm": 2000, "rpd": 10000, "tpm": 4_000_000},
    },
    "gemini-3.5-flash": {
        "free": {"rpm": 15, "rpd": 1500, "tpm": 250_000},
        "tier1": {"rpm": 1000, "rpd": 10000, "tpm": 1_000_000},
    },
    "gemini-4-hydrogen": {
        "free": {"rpm": 5, "rpd": 100, "tpm": 250_000},
        "tier1": {"rpm": 500, "rpd": 5000, "tpm": 1_000_000},
    },
    "gemini-3.8-flash": {
        "free": {"rpm": 5, "rpd": 100, "tpm": 250_000},
        "tier1": {"rpm": 500, "rpd": 5000, "tpm": 1_000_000},
    },
}

DEFAULT_MODEL_QUOTA = {
    "free": {"rpm": 15, "rpd": 500, "tpm": 250_000},
    "tier1": {"rpm": 1000, "rpd": 10000, "tpm": 1_000_000},
}


def get_key_fingerprint() -> str:
    key = (settings.GEMINI_API_KEY or "").strip()
    if not key:
        return "unconfigured"
    return hash_token_sha256(key)[:16]


def get_masked_key() -> Optional[str]:
    key = (settings.GEMINI_API_KEY or "").strip()
    if not key:
        return None
    if len(key) <= 8:
        return "••••"
    return f"{key[:4]}••••{key[-4:]}"


async def log_gemini_usage(
    *,
    model: str,
    feature: str,
    status_code: int,
    latency_ms: int,
    resp_json: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
    user_id: Optional[uuid.UUID] = None,
    db: Optional[AsyncSession] = None,
) -> None:
    """Persist Gemini API call telemetry (tokens from usageMetadata, status, latency)."""
    try:
        usage = (resp_json or {}).get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))

        entry = GeminiUsageLog(
            user_id=user_id,
            key_fingerprint=get_key_fingerprint(),
            model=model[:80],
            feature=feature[:40],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            status_code=status_code,
            latency_ms=max(0, latency_ms),
            error_message=error_message[:400] if error_message else None,
        )

        if db is not None:
            db.add(entry)
            await db.flush()
        else:
            async with async_session_maker() as session:
                session.add(entry)
                await session.commit()
    except Exception as exc:
        logger.warning("Failed to log Gemini usage: %s", exc)


def _normalize_service_key(feature: str) -> str:
    if feature in ("discover_extract", "discover_search", "discover"):
        return "discover"
    return feature


SERVICE_LABELS: Dict[str, str] = {
    "void_agent": "Void Agent",
    "discover": "Discover",
    "ingestion": "URL / Text Ingestion",
}


class AiUsageService:
    """Aggregates Gemini token/request usage, remaining quota estimates, and live logs."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_dashboard(
        self,
        user_id: uuid.UUID,
        tier: str = "free",
        period: str = "today",
        target_date: Optional[str] = None,
        target_month: Optional[str] = None,
        workspace_id: Optional[uuid.UUID] = None,
        filter_user_id: Optional[uuid.UUID] = None,
        feature_filter: Optional[str] = None,
        model_filter: Optional[str] = None,
        log_sort: str = "date_desc",
        current_user: Optional[User] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Dict[str, Any]:
        selected_tier = "tier1" if tier == "tier1" else "free"
        fp = get_key_fingerprint()

        allowed_user_ids: List[uuid.UUID] = [user_id]
        workspace_members_map: Dict[uuid.UUID, User] = {}

        if workspace_id and current_user and auth_service:
            role = await auth_service.get_workspace_role(current_user.id, workspace_id)
            if not role:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied to this workspace.",
                )
            mem_res = await self.db.execute(
                select(User)
                .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
                .where(WorkspaceMembership.workspace_id == workspace_id)
            )
            members = list(mem_res.scalars().all())
            for u in members:
                workspace_members_map[u.id] = u
            if members:
                allowed_user_ids = [u.id for u in members]
        elif current_user:
            workspace_members_map[current_user.id] = current_user

        if filter_user_id:
            if filter_user_id in allowed_user_ids:
                query_user_ids = [filter_user_id]
            else:
                query_user_ids = []
        else:
            query_user_ids = allowed_user_ids

        now = datetime.now(timezone.utc)
        one_min_ago = now - timedelta(minutes=1)

        # Resolve target date and month (UTC)
        if period == "date" and target_date:
            try:
                day_dt = datetime.strptime(target_date.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                day_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            day_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)

        if period == "month" and target_month:
            try:
                month_dt = datetime.strptime(target_month.strip(), "%Y-%m").replace(tzinfo=timezone.utc)
            except ValueError:
                month_dt = day_dt.replace(day=1)
        else:
            month_dt = day_dt.replace(day=1)

        days_in_month = calendar.monthrange(month_dt.year, month_dt.month)[1]
        month_start = month_dt
        if month_dt.month == 12:
            month_end = month_dt.replace(year=month_dt.year + 1, month=1, day=1)
        else:
            month_end = month_dt.replace(month=month_dt.month + 1, day=1)

        day_start = day_dt
        day_end = day_start + timedelta(days=1)

        # Fetch all logs within the selected month (or including today if today is outside)
        query_start = min(month_start, now.replace(hour=0, minute=0, second=0, microsecond=0))
        query_end = max(month_end, now + timedelta(days=1))

        if not query_user_ids:
            logs = []
        else:
            stmt = (
                select(GeminiUsageLog)
                .where(
                    GeminiUsageLog.created_at >= query_start,
                    GeminiUsageLog.created_at < query_end,
                    GeminiUsageLog.user_id.in_(query_user_ids),
                )
                .order_by(GeminiUsageLog.created_at.desc())
            )
            res = await self.db.execute(stmt)
            logs = list(res.scalars().all())

        def _init_model_stat(m_name: str) -> Dict[str, Any]:
            limits = MODEL_QUOTAS.get(m_name, DEFAULT_MODEL_QUOTA)[selected_tier]
            monthly_budget = limits["rpd"] * days_in_month
            return {
                "model": m_name,
                "requests_today": 0,
                "requests_month": 0,
                "requests_last_min": 0,
                "requests_30d": 0,
                "prompt_tokens_today": 0,
                "completion_tokens_today": 0,
                "total_tokens_today": 0,
                "total_tokens_month": 0,
                "total_tokens_30d": 0,
                "tokens_last_min": 0,
                "quota_hits_today": 0,
                "quota_hits_month": 0,
                "rpm_limit": limits["rpm"],
                "rpd_limit": limits["rpd"],
                "tpm_limit": limits["tpm"],
                "monthly_rpd_budget": monthly_budget,
                "remaining_rpd": limits["rpd"],
                "remaining_month": monthly_budget,
                "last_used_at": None,
            }

        model_stats: Dict[str, Dict[str, Any]] = {}
        for known_model in (
            "gemini-3-flash-preview",
            "gemini-2.5-flash",
            "gemini-3.5-flash",
            "gemini-4-hydrogen",
            "gemini-3.8-flash",
            "gemini-2.0-flash",
        ):
            model_stats[known_model] = _init_model_stat(known_model)

        requests_period = 0
        tokens_period = 0
        prompt_tokens_period = 0
        completion_tokens_period = 0
        quota_hits_period = 0
        requests_month_total = 0
        tokens_month_total = 0
        daily_map: Dict[str, Dict[str, Any]] = {}
        user_map: Dict[str, Dict[str, Any]] = {}
        service_map: Dict[str, Dict[str, Any]] = {}
        filtered_logs: List[GeminiUsageLog] = []

        def _matches_feature(log_feature: str) -> bool:
            if not feature_filter or feature_filter == "all":
                return True
            if feature_filter == "discover":
                return log_feature in ("discover_extract", "discover_search", "discover")
            return log_feature == feature_filter

        def _matches_model(log_model: str) -> bool:
            if not model_filter or model_filter == "all":
                return True
            return log_model == model_filter

        for log in logs:
            m = log.model
            if m not in model_stats:
                model_stats[m] = _init_model_stat(m)

            st = model_stats[m]
            created = log.created_at if log.created_at.tzinfo else log.created_at.replace(tzinfo=timezone.utc)
            if st["last_used_at"] is None:
                st["last_used_at"] = created.isoformat()

            in_month = month_start <= created < month_end
            in_day = day_start <= created < day_end

            if in_month:
                st["requests_month"] += 1
                st["total_tokens_month"] += log.total_tokens
                st["requests_30d"] += 1
                st["total_tokens_30d"] += log.total_tokens
                requests_month_total += 1
                tokens_month_total += log.total_tokens
                if log.status_code == 429:
                    st["quota_hits_month"] += 1

                d_key = created.strftime("%Y-%m-%d")
                if d_key not in daily_map:
                    daily_map[d_key] = {
                        "date": d_key,
                        "requests": 0,
                        "total_tokens": 0,
                        "quota_hits": 0,
                    }
                daily_map[d_key]["requests"] += 1
                daily_map[d_key]["total_tokens"] += log.total_tokens
                if log.status_code == 429:
                    daily_map[d_key]["quota_hits"] += 1

            if in_day:
                st["requests_today"] += 1
                st["prompt_tokens_today"] += log.prompt_tokens
                st["completion_tokens_today"] += log.completion_tokens
                st["total_tokens_today"] += log.total_tokens
                if log.status_code == 429:
                    st["quota_hits_today"] += 1

            if created >= one_min_ago:
                st["requests_last_min"] += 1
                st["tokens_last_min"] += log.total_tokens

            in_selected = in_month if period == "month" else in_day
            if in_selected:
                matches_feat = _matches_feature(log.feature)
                matches_mod = _matches_model(log.model)

                # Service breakdown reflects active period, user, and model filters
                if matches_mod:
                    svc_key = _normalize_service_key(log.feature)
                    if svc_key not in service_map:
                        service_map[svc_key] = {
                            "service": svc_key,
                            "label": SERVICE_LABELS.get(svc_key, svc_key.replace("_", " ").title()),
                            "requests": 0,
                            "prompt_tokens": 0,
                            "completion_tokens": 0,
                            "total_tokens": 0,
                        }
                    service_map[svc_key]["requests"] += 1
                    service_map[svc_key]["prompt_tokens"] += log.prompt_tokens
                    service_map[svc_key]["completion_tokens"] += log.completion_tokens
                    service_map[svc_key]["total_tokens"] += log.total_tokens

                # User breakdown reflects active period, service, and model filters
                if matches_feat and matches_mod:
                    uid_str = str(log.user_id) if log.user_id else "system"
                    u_obj = workspace_members_map.get(log.user_id) if log.user_id else None
                    if uid_str not in user_map:
                        user_map[uid_str] = {
                            "user_id": uid_str,
                            "display_name": u_obj.display_name if u_obj else "Workspace User",
                            "email": u_obj.email if u_obj else None,
                            "requests": 0,
                            "prompt_tokens": 0,
                            "completion_tokens": 0,
                            "total_tokens": 0,
                        }
                    user_map[uid_str]["requests"] += 1
                    user_map[uid_str]["prompt_tokens"] += log.prompt_tokens
                    user_map[uid_str]["completion_tokens"] += log.completion_tokens
                    user_map[uid_str]["total_tokens"] += log.total_tokens

                    requests_period += 1
                    tokens_period += log.total_tokens
                    prompt_tokens_period += log.prompt_tokens
                    completion_tokens_period += log.completion_tokens
                    if log.status_code == 429:
                        quota_hits_period += 1
                    filtered_logs.append(log)

        for st in model_stats.values():
            st["remaining_rpd"] = max(0, st["rpd_limit"] - st["requests_today"])
            st["remaining_month"] = max(0, st["monthly_rpd_budget"] - st["requests_month"])

        ordered_models = sorted(
            model_stats.values(),
            key=lambda x: (
                x["requests_month"] if period == "month" else x["requests_today"],
                x["requests_month"],
                -x["rpd_limit"],
            ),
            reverse=True,
        )

        if log_sort == "tokens_desc":
            filtered_logs.sort(key=lambda l: (l.total_tokens, l.created_at), reverse=True)
        elif log_sort == "tokens_asc":
            filtered_logs.sort(key=lambda l: (l.total_tokens, l.created_at))
        elif log_sort == "date_asc":
            filtered_logs.sort(key=lambda l: l.created_at)
        else:
            filtered_logs.sort(key=lambda l: l.created_at, reverse=True)

        recent_logs = [
            {
                "id": str(l.id),
                "user_id": str(l.user_id) if l.user_id else None,
                "user_name": (
                    workspace_members_map[l.user_id].display_name
                    if l.user_id and l.user_id in workspace_members_map
                    else "User"
                ),
                "user_email": (
                    workspace_members_map[l.user_id].email
                    if l.user_id and l.user_id in workspace_members_map
                    else None
                ),
                "model": l.model,
                "feature": l.feature,
                "prompt_tokens": l.prompt_tokens,
                "completion_tokens": l.completion_tokens,
                "total_tokens": l.total_tokens,
                "status_code": l.status_code,
                "latency_ms": l.latency_ms,
                "error_message": l.error_message,
                "created_at": (
                    l.created_at if l.created_at.tzinfo else l.created_at.replace(tzinfo=timezone.utc)
                ).isoformat(),
            }
            for l in filtered_logs[:80]
        ]

        daily_breakdown = sorted(daily_map.values(), key=lambda x: x["date"], reverse=True)
        user_breakdown = sorted(user_map.values(), key=lambda x: x["total_tokens"], reverse=True)
        service_breakdown = sorted(service_map.values(), key=lambda x: x["total_tokens"], reverse=True)
        workspace_members = [
            {
                "user_id": str(u.id),
                "display_name": u.display_name or u.email or "User",
                "email": u.email,
            }
            for u in sorted(workspace_members_map.values(), key=lambda x: (x.display_name or "").lower())
        ]

        return {
            "key_configured": bool(settings.GEMINI_API_KEY),
            "masked_key": get_masked_key(),
            "key_fingerprint": fp,
            "tier": selected_tier,
            "period": period,
            "selected_date": day_start.strftime("%Y-%m-%d"),
            "selected_month": month_start.strftime("%Y-%m"),
            "days_in_month": days_in_month,
            "summary": {
                "requests_today": requests_period,
                "tokens_today": tokens_period,
                "prompt_tokens_period": prompt_tokens_period,
                "completion_tokens_period": completion_tokens_period,
                "quota_hits_today": quota_hits_period,
                "requests_month": requests_month_total,
                "tokens_month": tokens_month_total,
                "models_tracked": len(ordered_models),
            },
            "models": ordered_models,
            "daily_breakdown": daily_breakdown,
            "user_breakdown": user_breakdown,
            "service_breakdown": service_breakdown,
            "workspace_members": workspace_members,
            "logs": recent_logs,
        }

    async def probe_key(self) -> Dict[str, Any]:
        """Verify GEMINI_API_KEY against Google's models endpoint and list accessible models."""
        if not settings.GEMINI_API_KEY:
            return {
                "valid": False,
                "error": "GEMINI_API_KEY is not configured in .env.",
                "accessible_models": [],
            }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"https://generativelanguage.googleapis.com/v1beta/models?key={settings.GEMINI_API_KEY}"
                )
                if resp.status_code != 200:
                    return {
                        "valid": False,
                        "error": f"Google API returned HTTP {resp.status_code}",
                        "accessible_models": [],
                    }
                models = []
                for m in resp.json().get("models", []):
                    methods = m.get("supportedGenerationMethods") or []
                    if "generateContent" in methods:
                        mid = str(m.get("name", "")).replace("models/", "")
                        if mid.startswith("gemini-"):
                            models.append(mid)
                return {
                    "valid": True,
                    "error": None,
                    "accessible_models": models[:30],
                }
        except Exception as exc:
            return {
                "valid": False,
                "error": str(exc)[:200],
                "accessible_models": [],
            }
