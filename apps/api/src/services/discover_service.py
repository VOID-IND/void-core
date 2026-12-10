import html
import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.services.ai_usage_service import log_gemini_usage
from src.core.security import hash_token_sha256
from src.models.access_grant import ResourceAccessGrant
from src.models.competition import Competition
from src.models.discover import DiscoverItem, DiscoverSource
from src.models.user import User
from src.services.authorization_service import AuthorizationService
from src.services.ingestion_service import (
    MAX_PAYLOAD_BYTES,
    MAX_REDIRECTS,
    extract_text_from_html,
    validate_public_url,
)

logger = logging.getLogger(__name__)


CANONICAL_TAGS = [
    "AI",
    "Agentic AI",
    "Web Dev",
    "Web3",
    "Game Dev",
    "Mobile",
    "Cybersecurity",
    "Cloud",
    "Data Science",
    "Hardware",
    "Open Source",
    "FinTech",
    "HealthTech",
]

TAG_KEYWORDS: Dict[str, List[str]] = {
    "Agentic AI": ["agentic", "ai agent", "agents", "multi-agent", "mcp", "autogen", "langgraph", "crewai"],
    "AI": ["artificial intelligence", "machine learning", "llm", "genai", "generative ai", "deep learning", "rag", "neural", "gemini", "openai", "ml ", " ai "],
    "Web Dev": ["web dev", "frontend", "backend", "full stack", "fullstack", "react", "next.js", "nextjs", "javascript", "typescript", "html", "css", "saas", "api"],
    "Web3": ["web3", "blockchain", "crypto", "ethereum", "solana", "defi", "nft", "smart contract", "solidity", "zk", "onchain", "dao"],
    "Game Dev": ["game dev", "gamedev", "game jam", "unity", "unreal", "godot", "3d game", "indie game", "pygame"],
    "Mobile": ["mobile", "android", "ios", "flutter", "react native", "swift", "kotlin"],
    "Cybersecurity": ["cybersecurity", "security", "ctf", "capture the flag", "infosec", "pentest", "vulnerability"],
    "Cloud": ["cloud", "aws", "gcp", "azure", "kubernetes", "docker", "devops", "serverless"],
    "Data Science": ["data science", "analytics", "kaggle", "pandas", "sql", "big data", "visualization"],
    "Hardware": ["hardware", "iot", "robotics", "arduino", "raspberry pi", "embedded", "fpga"],
    "Open Source": ["open source", "opensource", "foss", "oss"],
    "FinTech": ["fintech", "payments", "banking", "trading", "finance"],
    "HealthTech": ["healthtech", "biotech", "medtech", "healthcare", "medical"],
}


def _derive_source_name(url: str, provided_name: Optional[str]) -> str:
    if provided_name and provided_name.strip():
        return provided_name.strip()[:120]
    host = (urlparse(url).hostname or "").replace("www.", "").strip()
    if not host:
        return "Custom Source"
    root = host.split(".")[0]
    return root.capitalize()[:120]


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _normalize_tags(raw_tags: Any, title: str, summary: Optional[str]) -> List[str]:
    result: List[str] = []
    seen = set()

    if isinstance(raw_tags, list):
        for tag in raw_tags:
            if not isinstance(tag, str):
                continue
            cleaned = tag.strip()
            if not cleaned:
                continue
            # Match canonical casing if close
            matched = next((c for c in CANONICAL_TAGS if c.lower() == cleaned.lower()), None)
            final_tag = matched or cleaned[:32]
            if final_tag.lower() not in seen:
                seen.add(final_tag.lower())
                result.append(final_tag)

    haystack = f" {title} {summary or ''} ".lower()
    for tag_name, kws in TAG_KEYWORDS.items():
        if tag_name.lower() in seen:
            continue
        if any(kw in haystack for kw in kws):
            seen.add(tag_name.lower())
            result.append(tag_name)

    return result[:8]


def _extract_json_ld_events(raw_html: str, base_url: str) -> List[Dict[str, Any]]:
    """Extract schema.org Event / Hackathon entries from JSON-LD script blocks."""
    events: List[Dict[str, Any]] = []
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        raw_html,
        re.IGNORECASE | re.DOTALL,
    ):
        blob = match.group(1).strip()
        if not blob:
            continue
        try:
            parsed = json.loads(blob)
        except Exception:
            continue

        candidates: List[Dict[str, Any]] = []
        if isinstance(parsed, dict):
            if isinstance(parsed.get("itemListElement"), list):
                for el in parsed["itemListElement"]:
                    if isinstance(el, dict):
                        item = el.get("item") if isinstance(el.get("item"), dict) else el
                        candidates.append(item)
            elif isinstance(parsed.get("@graph"), list):
                candidates.extend(x for x in parsed["@graph"] if isinstance(x, dict))
            else:
                candidates.append(parsed)
        elif isinstance(parsed, list):
            candidates.extend(x for x in parsed if isinstance(x, dict))

        for item in candidates:
            item_type = str(item.get("@type") or "").lower()
            name = item.get("name") or item.get("headline")
            if not name or not isinstance(name, str):
                continue
            if item_type and not any(k in item_type for k in ("event", "hackathon", "competition", "creativework")):
                continue
            raw_url = item.get("url") or base_url
            event_url = urljoin(base_url, str(raw_url))
            org = item.get("organizer")
            org_name = org.get("name") if isinstance(org, dict) else (org if isinstance(org, str) else None)
            loc = item.get("location")
            loc_name = loc.get("name") if isinstance(loc, dict) else (loc if isinstance(loc, str) else None)
            events.append(
                {
                    "title": html.unescape(name.strip())[:250],
                    "event_url": event_url[:990],
                    "organizer": org_name[:175] if org_name else None,
                    "summary": html.unescape(str(item.get("description") or ""))[:600] or None,
                    "start_at": item.get("startDate"),
                    "deadline_at": item.get("endDate"),
                    "location": loc_name[:175] if loc_name else None,
                    "format": "online" if "online" in str(loc_name or "").lower() else "online",
                    "tags": [],
                }
            )
    return events


def _extract_candidate_links(raw_html: str, base_url: str) -> List[Dict[str, str]]:
    """Extract candidate hackathon/event links from anchor tags."""
    seen_urls = set()
    candidates: List[Dict[str, str]] = []
    event_hints = (
        "hackathon",
        "hackathons",
        "challenge",
        "challenges",
        "competition",
        "competitions",
        "buildathon",
        "ideathon",
        "event",
        "events",
        "ctf",
        "bounty",
        "devpost",
        "unstop",
        "hack2skill",
    )
    skip_words = ("login", "sign in", "signup", "register", "privacy", "terms", "about", "contact", "pricing", "blog", "help")

    for m in re.finditer(
        r'<a\s+[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        raw_html,
        re.IGNORECASE | re.DOTALL,
    ):
        href = m.group(1).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        inner = re.sub(r"<[^>]+>", " ", m.group(2))
        anchor_text = html.unescape(re.sub(r"\s+", " ", inner).strip())
        if len(anchor_text) < 4 or len(anchor_text) > 180:
            continue
        lower_text = anchor_text.lower()
        if any(sw == lower_text or lower_text.startswith(sw + " ") for sw in skip_words):
            continue

        abs_url = urljoin(base_url, href)
        parsed = urlparse(abs_url)
        if parsed.scheme not in ("http", "https"):
            continue
        if abs_url in seen_urls:
            continue

        combined = f"{abs_url} {anchor_text}".lower()
        score = sum(1 for h in event_hints if h in combined)
        if score > 0 or len(anchor_text.split()) >= 3:
            seen_urls.add(abs_url)
            candidates.append(
                {
                    "title": anchor_text,
                    "url": abs_url,
                    "score": str(score),
                }
            )
        if len(candidates) >= 60:
            break

    candidates.sort(key=lambda c: int(c["score"]), reverse=True)
    return candidates[:40]


async def _gemini_extract_events(
    source_name: str,
    source_url: str,
    text: str,
    links: List[Dict[str, str]],
    json_ld_events: List[Dict[str, Any]],
    user_id: Optional[uuid.UUID] = None,
    db: Optional[AsyncSession] = None,
    model: Optional[str] = None,
) -> Optional[List[Dict[str, Any]]]:
    if not settings.GEMINI_API_KEY:
        return None

    links_preview = "\n".join(f"- {ln['title']} => {ln['url']}" for ln in links[:35])
    jsonld_preview = json.dumps(json_ld_events[:10], default=str)[:4000] if json_ld_events else "None"

    prompt = (
        "You are an event/hackathon discovery parser. Extract up to 15 current or upcoming hackathons, "
        "coding competitions, buildathons, or tech events from the webpage content and links below.\n"
        "Return ONLY a JSON array of objects. Each object MUST have:\n"
        '- "title": string (concise event/hackathon name)\n'
        '- "event_url": string (exact full https/http URL to the event page; use source URL if no specific link)\n'
        '- "organizer": string or null\n'
        '- "summary": string or null (1-2 concise sentences describing theme/problem)\n'
        '- "prize_pool": string or null (e.g., "$25,000", "₹5,00,000", or null)\n'
        '- "format": one of "online", "offline", "hybrid"\n'
        '- "location": string or null\n'
        '- "deadline_at": ISO-8601 UTC string or null (submission/registration deadline)\n'
        '- "start_at": ISO-8601 UTC string or null\n'
        '- "published_at": ISO-8601 UTC string or null\n'
        '- "tags": array of relevant domain tags chosen from ["AI", "Agentic AI", "Web Dev", "Web3", "Game Dev", "Mobile", "Cybersecurity", "Cloud", "Data Science", "Hardware", "Open Source", "FinTech", "HealthTech"] (plus any specific track tags)\n\n'
        f"Source Name: {source_name}\n"
        f"Source URL: {source_url}\n"
        f"JSON-LD Events:\n{jsonld_preview}\n\n"
        f"Candidate Links:\n{links_preview}\n\n"
        f"Page Text:\n{text[:12000]}"
    )

    safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model or "")[:80]
    model_name = safe_model or "gemini-3-flash-preview"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={settings.GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            t0 = time.monotonic()
            resp = await client.post(
                endpoint,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
            )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code != 200:
                await log_gemini_usage(
                    model=model_name,
                    feature="discover_extract",
                    status_code=resp.status_code,
                    latency_ms=latency_ms,
                    error_message=resp.text[:250],
                    user_id=user_id,
                    db=db,
                )
                return None
            data = resp.json()
            await log_gemini_usage(
                model=model_name,
                feature="discover_extract",
                status_code=200,
                latency_ms=latency_ms,
                resp_json=data,
                user_id=user_id,
                db=db,
            )
            raw_json = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict) and item.get("title")]
    except Exception as exc:
        logger.warning("Gemini discover extraction failed for %s: %s", source_url, exc)
        return None
    return None


def _heuristic_extract_events(
    source_name: str,
    source_url: str,
    text: str,
    links: List[Dict[str, str]],
    json_ld_events: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if json_ld_events:
        return json_ld_events[:15]

    results: List[Dict[str, Any]] = []
    for ln in links:
        if int(ln.get("score", "0")) <= 0:
            continue
        results.append(
            {
                "title": ln["title"][:250],
                "event_url": ln["url"][:990],
                "organizer": source_name,
                "summary": f"Discovered on {source_name}. Open the event link for full tracks and submission timeline.",
                "prize_pool": None,
                "format": "online",
                "location": None,
                "deadline_at": None,
                "start_at": None,
                "published_at": None,
                "tags": [],
            }
        )
        if len(results) >= 12:
            break
    return results


def _parse_relative_deadline(text: Optional[str]) -> Optional[datetime]:
    if not text or not isinstance(text, str):
        return None
    m = re.search(r"(\d+)\s+day", text.lower())
    if m:
        return datetime.now(timezone.utc) + timedelta(days=int(m.group(1)))
    m_hr = re.search(r"(\d+)\s+hour", text.lower())
    if m_hr:
        return datetime.now(timezone.utc) + timedelta(hours=int(m_hr.group(1)))
    return None


async def _try_devpost_api(source_url: str) -> Optional[List[Dict[str, Any]]]:
    """Try Devpost's JSON listing endpoint when scraping devpost.com."""
    host = (urlparse(source_url).hostname or "").lower()
    if "devpost.com" not in host:
        return None
    api_url = "https://devpost.com/api/hackathons?open_state[]=open&order_by=recently-added"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://devpost.com/hackathons",
    }
    try:
        async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
            resp = await client.get(api_url)
            if resp.status_code != 200:
                return None
            data = resp.json()
            raw_list = data.get("hackathons") if isinstance(data, dict) else None
            if not isinstance(raw_list, list):
                return None
            events: List[Dict[str, Any]] = []
            for h in raw_list[:15]:
                if not isinstance(h, dict) or not h.get("title"):
                    continue
                loc_obj = h.get("displayed_location")
                loc_str = loc_obj.get("location") if isinstance(loc_obj, dict) else (str(loc_obj) if loc_obj else None)
                fmt = "online"
                if loc_str and "online" not in loc_str.lower():
                    fmt = "offline"
                themes = [t.get("name") for t in (h.get("themes") or []) if isinstance(t, dict) and t.get("name")]
                prize_raw = re.sub(r"<[^>]+>", "", str(h.get("prize_amount") or "")).strip() or None
                dl = _parse_relative_deadline(h.get("time_left_to_submission"))
                events.append(
                    {
                        "title": str(h["title"]).strip()[:250],
                        "event_url": str(h.get("url") or source_url).strip()[:990],
                        "organizer": str(h.get("organization_name") or "Devpost").strip()[:175],
                        "summary": f"Submission window: {h.get('submission_period_dates') or 'Open'}. {h.get('time_left_to_submission') or ''}".strip(),
                        "prize_pool": prize_raw,
                        "format": fmt,
                        "location": loc_str,
                        "deadline_at": dl.isoformat() if dl else None,
                        "start_at": None,
                        "published_at": None,
                        "tags": themes,
                    }
                )
            return events or None
    except Exception as exc:
        logger.warning("Devpost JSON API fallback failed: %s", exc)
        return None


def _extract_json_array_from_text(raw_text: str) -> Optional[List[Dict[str, Any]]]:
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict) and item.get("title")]
        if isinstance(parsed, dict):
            for key in ("events", "hackathons", "items", "results", "data"):
                val = parsed.get(key)
                if isinstance(val, list):
                    return [item for item in val if isinstance(item, dict) and item.get("title")]
    except Exception:
        pass

    bracket_start = cleaned.find("[")
    bracket_end = cleaned.rfind("]")
    if bracket_start != -1 and bracket_end > bracket_start:
        try:
            parsed = json.loads(cleaned[bracket_start : bracket_end + 1])
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict) and item.get("title")]
        except Exception:
            return None
    return None


async def _try_unstop_api(source_url: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch open hackathons from Unstop's public search-result JSON API."""
    host = (urlparse(source_url).hostname or "").lower()
    if "unstop.com" not in host:
        return None
    api_url = "https://unstop.com/api/public/opportunity/search-result?opportunity=hackathons&per_page=15&oppstatus=open"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://unstop.com/hackathons",
    }
    try:
        async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
            resp = await client.get(api_url)
            if resp.status_code != 200:
                return None
            payload = resp.json()
            data_obj = payload.get("data") if isinstance(payload, dict) else None
            raw_list = data_obj.get("data") if isinstance(data_obj, dict) else (data_obj if isinstance(data_obj, list) else None)
            if not isinstance(raw_list, list):
                return None
            events: List[Dict[str, Any]] = []
            for item in raw_list[:15]:
                if not isinstance(item, dict) or not item.get("title"):
                    continue
                public_url = item.get("public_url") or item.get("seo_url") or ""
                if public_url and not str(public_url).startswith("http"):
                    public_url = f"https://unstop.com/{str(public_url).lstrip('/')}"
                event_url = str(public_url or source_url)[:990]

                org = item.get("organisation")
                org_name = org.get("name") if isinstance(org, dict) else (str(org) if org else "Unstop")

                prizes = item.get("prizes")
                prize_pool = None
                if isinstance(prizes, list) and prizes:
                    cash_vals = [str(p.get("cash") or p.get("prize_name") or "").strip() for p in prizes if isinstance(p, dict)]
                    cash_vals = [c for c in cash_vals if c]
                    if cash_vals:
                        prize_pool = ", ".join(cash_vals[:2])[:115]
                elif item.get("totalPrizePool") or item.get("poolPrize"):
                    prize_pool = str(item.get("totalPrizePool") or item.get("poolPrize"))[:115]

                region = str(item.get("region") or item.get("mode") or "online").lower()
                fmt = "offline" if "offline" in region else ("hybrid" if "hybrid" in region else "online")

                tags: List[str] = []
                for field in ("filters", "tags", "seoTags", "skills"):
                    arr = item.get(field)
                    if isinstance(arr, list):
                        for el in arr:
                            if isinstance(el, dict) and el.get("name"):
                                tags.append(str(el["name"]))
                            elif isinstance(el, str):
                                tags.append(el)

                deadline_raw = item.get("regnRequirements", {}).get("end_regn_dt") if isinstance(item.get("regnRequirements"), dict) else None
                deadline_raw = deadline_raw or item.get("end_date") or item.get("registrationCloseDate")

                events.append(
                    {
                        "title": str(item["title"]).strip()[:250],
                        "event_url": event_url,
                        "organizer": str(org_name).strip()[:175],
                        "summary": f"Hosted by {org_name} on Unstop ({fmt})."[:400],
                        "prize_pool": prize_pool,
                        "format": fmt,
                        "location": str(item.get("city") or item.get("location") or "")[:175] or None,
                        "deadline_at": deadline_raw,
                        "start_at": item.get("start_date"),
                        "published_at": item.get("created_at") or item.get("updated_at"),
                        "tags": tags,
                    }
                )
            return events or None
    except Exception as exc:
        logger.warning("Unstop JSON API fallback failed: %s", exc)
        return None


def _extract_embedded_next_text(raw_html: str) -> str:
    """Extract readable text/strings from __NEXT_DATA__ or Next.js RSC script payloads."""
    chunks: List[str] = []
    next_data = re.search(
        r'<script[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        raw_html,
        re.IGNORECASE | re.DOTALL,
    )
    if next_data:
        chunks.append(next_data.group(1)[:12000])
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', raw_html, re.DOTALL):
        chunks.append(m.group(1).replace('\\"', '"').replace("\\n", "\n"))
        if sum(len(c) for c in chunks) > 12000:
            break
    return "\n".join(chunks)[:12000]


async def _fetch_jina_rendered_markdown(public_url: str) -> Optional[str]:
    """Render JS-heavy SPA pages via Jina Reader when static HTML has no listings."""
    clean_url = validate_public_url(public_url)
    jina_url = f"https://r.jina.ai/{clean_url}"
    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            headers={"Accept": "text/plain", "User-Agent": "VOID-Discover/1.0"},
        ) as client:
            resp = await client.get(jina_url)
            if resp.status_code == 200 and len(resp.text.strip()) > 120:
                return resp.text[:16000]
    except Exception as exc:
        logger.warning("Jina Reader fallback failed for %s: %s", public_url, exc)
    return None


async def _gemini_search_discover_events(
    source_name: str,
    source_url: str,
    user_id: Optional[uuid.UUID] = None,
    db: Optional[AsyncSession] = None,
    model: Optional[str] = None,
) -> Optional[List[Dict[str, Any]]]:
    """Use Gemini Google Search Grounding when a site blocks direct scraping (403) or is JS-rendered."""
    if not settings.GEMINI_API_KEY:
        return None

    host = (urlparse(source_url).hostname or "").replace("www.", "").strip()
    prompt = (
        f"Search Google for currently open, upcoming, or recently featured hackathons and coding competitions listed on {host} ({source_url}).\n"
        f"Query ideas: site:{host} hackathon OR competitions OR challenges.\n"
        "Return ONLY a valid JSON array (no extra commentary) of up to 12 real hackathons/events from that site. Each object MUST have:\n"
        '- "title": string\n'
        '- "event_url": string (direct https URL to the hackathon on that site)\n'
        '- "organizer": string or null\n'
        '- "summary": string (1-2 concise sentences about theme/problem)\n'
        '- "prize_pool": string or null\n'
        '- "format": "online" | "offline" | "hybrid"\n'
        '- "location": string or null\n'
        '- "deadline_at": ISO-8601 UTC string (e.g. "2026-12-28T23:59:00Z") or null\n'
        '- "start_at": ISO-8601 UTC string or null\n'
        '- "published_at": ISO-8601 UTC string or null\n'
        '- "tags": array of domain tags from ["AI", "Agentic AI", "Web Dev", "Web3", "Game Dev", "Mobile", "Cybersecurity", "Cloud", "Data Science", "Hardware", "Open Source", "FinTech", "HealthTech"]\n'
    )

    safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model or "")[:80]
    candidates = ([safe_model] if safe_model else []) + [
        m for m in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-3-flash-preview") if m != safe_model
    ]
    for model_name in candidates:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={settings.GEMINI_API_KEY}"
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                t0 = time.monotonic()
                resp = await client.post(
                    endpoint,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "tools": [{"googleSearch": {}}],
                    },
                )
                latency_ms = int((time.monotonic() - t0) * 1000)
                if resp.status_code != 200:
                    await log_gemini_usage(
                        model=model_name,
                        feature="discover_search",
                        status_code=resp.status_code,
                        latency_ms=latency_ms,
                        error_message=resp.text[:250],
                        user_id=user_id,
                        db=db,
                    )
                    logger.warning("Gemini Search (%s) returned HTTP %s: %s", model_name, resp.status_code, resp.text[:200])
                    continue
                data = resp.json()
                await log_gemini_usage(
                    model=model_name,
                    feature="discover_search",
                    status_code=200,
                    latency_ms=latency_ms,
                    resp_json=data,
                    user_id=user_id,
                    db=db,
                )
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                raw_text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict))
                parsed = _extract_json_array_from_text(raw_text)
                if parsed:
                    return parsed
        except Exception as exc:
            logger.warning("Gemini Search Grounding failed (%s) for %s: %s", model_name, source_url, exc)
    return None


class DiscoverService:
    """SSRF-guarded multi-website hackathon & event discovery engine."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _assert_workspace_access(
        self,
        user: User,
        workspace_id: Optional[uuid.UUID],
        auth_service: Optional[AuthorizationService] = None,
    ) -> None:
        if workspace_id is None:
            return
        auth = auth_service or AuthorizationService(self.db)
        role = await auth.get_workspace_role(user.id, workspace_id)
        if not role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to this workspace.",
            )

    async def list_sources(
        self,
        user: User,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> List[DiscoverSource]:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        stmt = select(DiscoverSource)
        if workspace_id is not None:
            stmt = stmt.where(DiscoverSource.workspace_id == workspace_id)
        else:
            stmt = stmt.where(DiscoverSource.user_id == user.id, DiscoverSource.workspace_id.is_(None))
        res = await self.db.execute(stmt.order_by(DiscoverSource.created_at.desc()))
        return list(res.scalars().all())

    async def create_source(
        self,
        user: User,
        url: str,
        name: Optional[str] = None,
        is_active: bool = True,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> DiscoverSource:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        clean_url = validate_public_url(url)
        dup_stmt = select(DiscoverSource).where(DiscoverSource.url == clean_url)
        if workspace_id is not None:
            dup_stmt = dup_stmt.where(DiscoverSource.workspace_id == workspace_id)
        else:
            dup_stmt = dup_stmt.where(DiscoverSource.user_id == user.id, DiscoverSource.workspace_id.is_(None))
        existing = await self.db.execute(dup_stmt)
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This website URL is already saved in this workspace's Discover sources.",
            )

        src = DiscoverSource(
            user_id=user.id,
            workspace_id=workspace_id,
            name=_derive_source_name(clean_url, name),
            url=clean_url,
            is_active=is_active,
        )
        self.db.add(src)
        await self.db.flush()
        await self.db.refresh(src)
        return src

    async def update_source(
        self,
        user: User,
        source_id: uuid.UUID,
        name: Optional[str] = None,
        url: Optional[str] = None,
        is_active: Optional[bool] = None,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> DiscoverSource:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        stmt = select(DiscoverSource).where(DiscoverSource.id == source_id)
        if workspace_id is not None:
            stmt = stmt.where(DiscoverSource.workspace_id == workspace_id)
        else:
            stmt = stmt.where(DiscoverSource.user_id == user.id)
        res = await self.db.execute(stmt)
        src = res.scalar_one_or_none()
        if not src:
            raise HTTPException(status_code=404, detail="Discover source not found.")
        if src.workspace_id is not None:
            await self._assert_workspace_access(user, src.workspace_id, auth_service)

        if url is not None:
            clean_url = validate_public_url(url)
            dup_stmt = select(DiscoverSource).where(
                DiscoverSource.url == clean_url,
                DiscoverSource.id != source_id,
            )
            if src.workspace_id is not None:
                dup_stmt = dup_stmt.where(DiscoverSource.workspace_id == src.workspace_id)
            else:
                dup_stmt = dup_stmt.where(DiscoverSource.user_id == user.id, DiscoverSource.workspace_id.is_(None))
            dup = await self.db.execute(dup_stmt)
            if dup.scalar_one_or_none():
                raise HTTPException(status_code=409, detail="Another source already uses this URL.")
            src.url = clean_url
            if name is None and not src.name:
                src.name = _derive_source_name(clean_url, None)

        if name is not None and name.strip():
            src.name = name.strip()[:120]
        if is_active is not None:
            src.is_active = is_active

        await self.db.flush()
        await self.db.refresh(src)
        return src

    async def delete_source(
        self,
        user: User,
        source_id: uuid.UUID,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> None:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        stmt = select(DiscoverSource).where(DiscoverSource.id == source_id)
        if workspace_id is not None:
            stmt = stmt.where(DiscoverSource.workspace_id == workspace_id)
        else:
            stmt = stmt.where(DiscoverSource.user_id == user.id)
        res = await self.db.execute(stmt)
        src = res.scalar_one_or_none()
        if not src:
            raise HTTPException(status_code=404, detail="Discover source not found.")
        if src.workspace_id is not None:
            await self._assert_workspace_access(user, src.workspace_id, auth_service)
        await self.db.delete(src)
        await self.db.flush()

    async def _fetch_raw_html(self, url: str) -> Tuple[str, str]:
        current_url = validate_public_url(url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=5.0),
            follow_redirects=False,
            headers=headers,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                resp = await client.get(current_url)
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        raise HTTPException(status_code=400, detail="Redirect missing Location header.")
                    current_url = validate_public_url(urljoin(current_url, location))
                    continue

                if resp.status_code >= 400:
                    raise HTTPException(
                        status_code=400,
                        detail=f"HTTP {resp.status_code} returned by {urlparse(current_url).hostname}.",
                    )

                raw_bytes = resp.content[:MAX_PAYLOAD_BYTES]
                decoded = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
                return decoded, current_url

        raise HTTPException(status_code=400, detail="Too many redirects while fetching source.")

    async def sync_source(
        self,
        user: User,
        source: DiscoverSource,
        model: Optional[str] = None,
    ) -> Tuple[int, int, Optional[str]]:
        """Fetch and extract events for a single source. Returns (created, updated, error_msg)."""
        now = datetime.now(timezone.utc)
        final_url = source.url
        extracted: Optional[List[Dict[str, Any]]] = None
        fetch_error: Optional[str] = None

        # Tier 0: Platform JSON endpoints first (0 Gemini tokens)
        extracted = await _try_devpost_api(source.url)
        if not extracted:
            extracted = await _try_unstop_api(source.url)

        # Tier 1: Direct SSRF-guarded HTML fetch + JSON-LD / Next.js / Gemini
        if not extracted:
            candidate_urls = [source.url]
            parsed_src = urlparse(source.url)
            if parsed_src.path in ("", "/"):
                candidate_urls.append(urljoin(source.url, "/hackathons"))

            for target_url in candidate_urls:
                try:
                    raw_html, final_url = await self._fetch_raw_html(target_url)
                    text, _meta = extract_text_from_html(raw_html)
                    embedded_next = _extract_embedded_next_text(raw_html)
                    combined_text = f"{text}\n\n{embedded_next}".strip() if embedded_next else text
                    json_ld_events = _extract_json_ld_events(raw_html, final_url)
                    candidate_links = _extract_candidate_links(raw_html, final_url)

                    if json_ld_events:
                        extracted = json_ld_events
                    else:
                        extracted = await _gemini_extract_events(
                            source.name, final_url, combined_text, candidate_links, json_ld_events, user_id=user.id, db=self.db, model=model
                        )
                        if not extracted:
                            extracted = _heuristic_extract_events(
                                source.name, final_url, combined_text, candidate_links, json_ld_events
                            )
                    if extracted:
                        fetch_error = None
                        break
                except HTTPException as exc:
                    fetch_error = str(exc.detail)
                except Exception as exc:
                    fetch_error = str(exc)[:300]

        # Tier 1c: Headless SPA Reader (Jina) for client-side JS-rendered sites
        if not extracted:
            rendered_md = await _fetch_jina_rendered_markdown(final_url)
            if not rendered_md and urlparse(source.url).path in ("", "/"):
                rendered_md = await _fetch_jina_rendered_markdown(urljoin(source.url, "/hackathons"))
            if rendered_md:
                extracted = await _gemini_extract_events(
                    source.name, final_url, rendered_md, [], [], user_id=user.id, db=self.db, model=model
                )
                if extracted:
                    fetch_error = None

        # Tier 2: Gemini Google Search Grounding fallback when site blocks bots (403) or is JS-only
        if not extracted:
            grounded_events = await _gemini_search_discover_events(source.name, source.url, user_id=user.id, db=self.db, model=model)
            if grounded_events:
                extracted = grounded_events
                fetch_error = None

        if not extracted and fetch_error:
            source.last_synced_at = now
            source.last_sync_status = "error"
            source.last_sync_error = fetch_error
            await self.db.flush()
            return 0, 0, f"{source.name}: {fetch_error}"

        extracted = extracted or []

        created_count = 0
        updated_count = 0
        for ev in extracted:
            title = str(ev.get("title") or "").strip()[:250]
            if not title:
                continue
            raw_event_url = str(ev.get("event_url") or final_url).strip()
            event_url = urljoin(final_url, raw_event_url)[:990]
            key_basis = event_url if event_url != final_url else f"{source.id}:{title.lower()}"
            external_key = hash_token_sha256(key_basis)[:64]

            deadline_at = _parse_iso_datetime(ev.get("deadline_at"))
            start_at = _parse_iso_datetime(ev.get("start_at"))
            published_at = _parse_iso_datetime(ev.get("published_at")) or now
            summary = str(ev.get("summary") or "").strip()[:1200] or None
            organizer = str(ev.get("organizer") or source.name).strip()[:175] or source.name
            prize_pool = str(ev.get("prize_pool") or "").strip()[:115] or None
            fmt = str(ev.get("format") or "online").lower()
            if fmt not in ("online", "offline", "hybrid"):
                fmt = "online"
            location = str(ev.get("location") or "").strip()[:175] or None
            tags = _normalize_tags(ev.get("tags"), title, summary)

            item_stmt = select(DiscoverItem).where(DiscoverItem.external_key == external_key)
            if source.workspace_id is not None:
                item_stmt = item_stmt.where(DiscoverItem.workspace_id == source.workspace_id)
            else:
                item_stmt = item_stmt.where(DiscoverItem.user_id == user.id, DiscoverItem.workspace_id.is_(None))
            existing_res = await self.db.execute(item_stmt)
            item = existing_res.scalar_one_or_none()
            if item:
                item.title = title
                item.event_url = event_url
                item.organizer = organizer
                if summary:
                    item.summary = summary
                if prize_pool:
                    item.prize_pool = prize_pool
                item.format = fmt
                if location:
                    item.location = location
                if deadline_at:
                    item.deadline_at = deadline_at
                if start_at:
                    item.start_at = start_at
                if tags:
                    item.tags = tags
                updated_count += 1
            else:
                item = DiscoverItem(
                    user_id=user.id,
                    workspace_id=source.workspace_id,
                    source_id=source.id,
                    source_name=source.name,
                    source_url=source.url,
                    external_key=external_key,
                    title=title,
                    event_url=event_url,
                    organizer=organizer,
                    summary=summary,
                    prize_pool=prize_pool,
                    format=fmt,
                    location=location,
                    deadline_at=deadline_at,
                    start_at=start_at,
                    published_at=published_at,
                    discovered_at=now,
                    tags=tags,
                    status="new",
                )
                self.db.add(item)
                created_count += 1

        source.last_synced_at = now
        source.last_sync_status = "ok" if (created_count + updated_count) > 0 else "empty"
        source.last_sync_error = None if (created_count + updated_count) > 0 else "No hackathon listings matched on this page (site may require client-side JS rendering)."
        source.last_item_count = created_count + updated_count
        await self.db.flush()
        return created_count, updated_count, None

    async def sync_all_sources(
        self,
        user: User,
        model: Optional[str] = None,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Dict[str, Any]:
        sources = await self.list_sources(user, workspace_id=workspace_id, auth_service=auth_service)
        active = [s for s in sources if s.is_active]
        total_created = 0
        total_updated = 0
        errors: List[str] = []
        for src in active:
            c, u, err = await self.sync_source(user, src, model=model)
            total_created += c
            total_updated += u
            if err:
                errors.append(err)
        return {
            "sources_synced": len(active),
            "items_discovered": total_created,
            "items_updated": total_updated,
            "errors": errors,
        }

    async def list_items(
        self,
        user: User,
        status_filter: Optional[str] = None,
        tags_filter: Optional[List[str]] = None,
        source_id: Optional[uuid.UUID] = None,
        query: Optional[str] = None,
        sort: str = "latest",
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> List[Dict[str, Any]]:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        stmt = select(DiscoverItem)
        if workspace_id is not None:
            stmt = stmt.where(DiscoverItem.workspace_id == workspace_id)
        else:
            stmt = stmt.where(DiscoverItem.user_id == user.id, DiscoverItem.workspace_id.is_(None))
        if source_id:
            stmt = stmt.where(DiscoverItem.source_id == source_id)

        if status_filter == "not_interested":
            stmt = stmt.where(DiscoverItem.status == "not_interested")
        elif status_filter == "interested":
            stmt = stmt.where(DiscoverItem.status.in_(["interested", "imported"]))
        else:
            # Active discover feed excludes "not_interested"
            stmt = stmt.where(DiscoverItem.status != "not_interested")

        res = await self.db.execute(stmt)
        items = list(res.scalars().all())
        now = datetime.now(timezone.utc)

        # In-memory search + multi-tag filter + days_left computation
        normalized_filter_tags = {t.strip().lower() for t in (tags_filter or []) if t.strip()}
        q_lower = (query or "").strip().lower()

        enriched: List[Dict[str, Any]] = []
        for it in items:
            item_tags = list(it.tags or [])
            if normalized_filter_tags:
                item_tag_set = {t.lower() for t in item_tags}
                if not normalized_filter_tags.intersection(item_tag_set):
                    continue

            if q_lower:
                blob = f"{it.title} {it.summary or ''} {it.organizer or ''} {it.source_name} {' '.join(item_tags)}".lower()
                if q_lower not in blob:
                    continue

            days_left: Optional[int] = None
            if it.deadline_at:
                dl = it.deadline_at if it.deadline_at.tzinfo else it.deadline_at.replace(tzinfo=timezone.utc)
                days_left = int((dl - now).total_seconds() // 86400)

            enriched.append(
                {
                    "id": it.id,
                    "source_id": it.source_id,
                    "source_name": it.source_name,
                    "source_url": it.source_url,
                    "title": it.title,
                    "event_url": it.event_url,
                    "organizer": it.organizer,
                    "summary": it.summary,
                    "prize_pool": it.prize_pool,
                    "format": it.format,
                    "location": it.location,
                    "deadline_at": it.deadline_at,
                    "start_at": it.start_at,
                    "published_at": it.published_at,
                    "discovered_at": it.discovered_at,
                    "days_left": days_left,
                    "tags": item_tags,
                    "status": it.status,
                    "imported_competition_id": it.imported_competition_id,
                }
            )

        if sort == "days_left_desc":
            # Most days left to least days left (items without deadline go last)
            enriched.sort(
                key=lambda x: (
                    x["days_left"] is not None,
                    x["days_left"] if x["days_left"] is not None else -999999,
                ),
                reverse=True,
            )
        elif sort == "days_left_asc":
            # Least days left (upcoming >= 0 first, then overdue/no deadline)
            enriched.sort(
                key=lambda x: (
                    0 if (x["days_left"] is not None and x["days_left"] >= 0) else 1,
                    x["days_left"] if x["days_left"] is not None else 999999,
                )
            )
        else:
            # Default: Latest to Oldest
            enriched.sort(
                key=lambda x: x["published_at"] or x["discovered_at"],
                reverse=True,
            )

        return enriched

    async def set_interest(
        self,
        user: User,
        item_id: uuid.UUID,
        new_status: str,
        workspace_id: Optional[uuid.UUID] = None,
        auth_service: Optional[AuthorizationService] = None,
    ) -> DiscoverItem:
        await self._assert_workspace_access(user, workspace_id, auth_service)
        stmt = select(DiscoverItem).where(DiscoverItem.id == item_id)
        if workspace_id is not None:
            stmt = stmt.where(DiscoverItem.workspace_id == workspace_id)
        else:
            stmt = stmt.where(DiscoverItem.user_id == user.id)
        res = await self.db.execute(stmt)
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="Discover item not found.")
        if item.workspace_id is not None:
            await self._assert_workspace_access(user, item.workspace_id, auth_service)
        item.status = new_status
        await self.db.flush()
        await self.db.refresh(item)
        return item

    async def track_in_workspace(
        self,
        user: User,
        item_id: uuid.UUID,
        workspace_id: uuid.UUID,
        auth_service: AuthorizationService,
    ) -> DiscoverItem:
        role = await auth_service.get_workspace_role(user.id, workspace_id)
        if not role or role == "guest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient workspace permissions to track competitions.",
            )

        res = await self.db.execute(
            select(DiscoverItem).where(
                DiscoverItem.id == item_id,
                (DiscoverItem.workspace_id == workspace_id) | (DiscoverItem.user_id == user.id),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="Discover item not found.")

        base_slug = re.sub(r"[^a-z0-9]+", "-", item.title.lower().strip()).strip("-")[:140] or "event"
        slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

        comp = Competition(
            workspace_id=workspace_id,
            name=item.title[:195],
            slug=slug,
            organizer=item.organizer,
            short_description=item.summary,
            official_website=item.event_url,
            registration_url=item.event_url,
            status="discovered",
            format=item.format,
            location=item.location,
            submission_deadline=item.deadline_at,
            competition_start_at=item.start_at,
            prize_pool=item.prize_pool,
            created_by=user.id,
        )
        self.db.add(comp)
        await self.db.flush()

        grant = ResourceAccessGrant(
            workspace_id=workspace_id,
            user_id=user.id,
            resource_type="competition",
            resource_id=comp.id,
            role="owner",
            created_by=user.id,
        )
        self.db.add(grant)

        item.status = "imported"
        item.imported_competition_id = comp.id
        await self.db.flush()
        await self.db.refresh(item)
        return item
