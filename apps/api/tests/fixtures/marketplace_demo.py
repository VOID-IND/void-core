"""Loopback demo ASGI entry point with a synthetic GitHub source repository."""

import asyncio

import httpx

from github_source_fixture import REPOSITORY, fixture_files, github_transport

from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.main import app
from src.services.github_marketplace import GitHubSourceVerifier

if not settings.marketplace_available:
    raise RuntimeError("The synthetic GitHub fixture requires the local marketplace preview.")

app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(github_transport(fixture_files()))
demo_transport = github_transport(fixture_files())


async def build_source_response(request: httpx.Request) -> httpx.Response:
    if request.url.path == f"/repos/{REPOSITORY}/git/commits/{'8' * 40}":
        await asyncio.sleep(12)
    return await demo_transport.handle_async_request(request)


app.state.github_build_source = GitHubSourceVerifier(httpx.MockTransport(build_source_response))
