"""Loopback demo ASGI entry point with a synthetic GitHub source repository."""

from github_source_fixture import fixture_files, github_transport

from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.main import app
from src.services.github_marketplace import GitHubSourceVerifier

if not settings.marketplace_available:
    raise RuntimeError("The synthetic GitHub fixture requires the local marketplace preview.")

app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(github_transport(fixture_files()))
app.state.github_build_source = app.dependency_overrides[github_source]()
