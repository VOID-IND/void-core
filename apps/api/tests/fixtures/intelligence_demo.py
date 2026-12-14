"""Local Canvas browser demo using a deterministic model transport."""

from html import unescape
import json
from types import SimpleNamespace

import httpx
from sqlalchemy.engine import make_url

from src.core.config import settings
from src.core.database import engine
from src.main import app  # noqa: F401 - ASGI entry point
from src.services import ai_service

database = make_url(settings.DATABASE_URL)
if not settings.local_extension_platform or database.host != "127.0.0.1" or database.database != "void_canvas_demo":
    raise RuntimeError("The Intelligence demo requires the disposable loopback Canvas database.")

engine.echo = False


def respond(request: httpx.Request) -> httpx.Response:
    if request.method == "GET" and request.url.path == "/v1beta/models":
        return httpx.Response(200, json={"models": []})
    if request.method != "POST" or not request.url.path.endswith(":generateContent"):
        return httpx.Response(404)
    prompt = json.loads(request.content)["contents"][-1]["parts"][-1]["text"]
    start = "<untrusted_external_data>\n"
    end = "\n</untrusted_external_data>"
    if prompt.startswith(start) and prompt.endswith(end):
        evidence = json.loads(unescape(prompt[len(start):-len(end)]))
        first = evidence[0]
        if "relation" in first:
            reply = f"[{first['label']}] {first['source']} → {first['relation']} → {first['target']}"
        else:
            reply = f"[{first['citation']}] {first['title']}\n\n{first['excerpt']}"
    else:
        reply = "No matching application records."
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": reply}]}}]})


ai_service.settings = SimpleNamespace(GEMINI_API_KEY="local-deterministic-model", PRIVATE_APP_REGISTRY_ENABLED=True)
ai_service.httpx = SimpleNamespace(AsyncClient=lambda **kwargs: httpx.AsyncClient(
    transport=httpx.MockTransport(respond), **kwargs,
))
