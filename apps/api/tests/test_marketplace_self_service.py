from base64 import b64encode
import json

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from fixtures.github_source_fixture import COMMIT, REPOSITORY_ID, fixture_files, github_transport
from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.main import app
from src.services.github_marketplace import GitHubSourceVerifier
from test_app_registry import data, registry, session_headers
from test_control_marketplace import BASE, control, login_payload
from test_developer_portal import portal

pytestmark = pytest.mark.asyncio
REPO = "independent-developer/void-extension"
ROOT = f"/repos/{REPO}"
APP_ID = 771
INSTALLATION_ID = 456


@pytest.mark.parametrize("private", [False, True], ids=["public-anonymous", "private-github-app"])
async def test_self_service_proof_and_access_rechecked_on_approval(portal, control, monkeypatch, private):
    reg = portal.registry
    client = reg.client
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {})
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_TOKEN", SecretStr("operator-token-must-not-be-used"))
    owner = session_headers(reg.publisher)
    data(await client.put("/api/v1/auth/me/developer", headers=owner, json={"enabled": True}))

    installation_active = True
    proof_valid = False
    grants = []
    fixture = github_transport(fixture_files(), repository=REPO)
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if private else None
    if signing_key is not None:
        pem = signing_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ).decode("ascii")
        monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_APP_ID", APP_ID)
        monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_APP_PRIVATE_KEY", SecretStr(pem))

    async def github(request):
        assert request.url.host == "api.github.com"
        path = request.url.path
        authorization = request.headers.get("Authorization")
        if path == f"{ROOT}/installation" or path == f"/app/installations/{INSTALLATION_ID}/access_tokens":
            assert private
            assert authorization and signing_key is not None
            claims = jwt.decode(authorization.removeprefix("Bearer "), signing_key.public_key(),
                                algorithms=["RS256"], issuer=str(APP_ID))
            assert claims["exp"] - claims["iat"] <= 360
            if path.endswith("/installation"):
                assert request.method == "GET"
                if not installation_active:
                    return httpx.Response(404)
                return httpx.Response(200, json={"id": INSTALLATION_ID, "app_id": APP_ID, "suspended_at": None})
            assert request.method == "POST"
            grants.append(json.loads(request.content))
            return httpx.Response(201, json={"token": "installation-token-only"})
        if not private:
            assert authorization is None
        elif authorization is None:
            assert path == ROOT
            return httpx.Response(404)
        else:
            assert authorization == "Bearer installation-token-only"
        if path == f"{ROOT}/contents/void-publisher.json":
            proof = json.dumps({
                "app_id": "examples.note-board",
                "publisher_id": portal.publisher_id if proof_valid else "other-publisher",
            }).encode()
            return httpx.Response(200, json={
                "type": "file", "encoding": "base64", "size": len(proof), "content": b64encode(proof).decode(),
            })
        return await fixture.handle_async_request(request)

    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(httpx.MockTransport(github))
    assert (await portal.link(repository=REPO)).status_code == 403
    proof_valid = True
    link = data(await portal.link(repository=REPO), 201)
    assert link["repository_id"] == REPOSITORY_ID
    submission = data(await portal.submit(link), 201)
    assert submission["commit_sha"] == COMMIT

    auth = data(await client.post(f"{BASE}/session", headers=control, json=login_payload()))
    headers = {**control, "X-Void-Control-Session": auth["session"]}
    artifact_url = f"{BASE}/submissions/{submission['id']}/artifact"
    assert (await client.get(artifact_url, headers=owner)).status_code == 401
    artifact = await client.get(artifact_url, headers=headers)
    assert artifact.status_code == 200
    assert artifact.headers["content-type"] == "application/zip"
    assert artifact.headers["cache-control"] == "no-store"
    assert artifact.content == portal.package
    endpoint = f"{BASE}/submissions/{submission['id']}/review"
    decision = {"decision": "approved", "artifact_digest": submission["artifact_digest"]}
    if private:
        installation_active = False
    else:
        proof_valid = False
    assert (await client.post(endpoint, headers=headers, json=decision)).status_code == 403

    installation_active = proof_valid = True
    assert data(await client.post(endpoint, headers=headers, json=decision))["status"] == "approved"
    if private:
        initial = {"repositories": ["void-extension"], "permissions": {"contents": "read"}}
        pinned = {"repository_ids": [REPOSITORY_ID], "permissions": {"contents": "read"}}
        assert grants == [initial, initial, pinned, pinned]
    else:
        assert not grants
