"""Optional integration with the sibling reference app and locally built SDK. No app code runs in Core."""
import json
from pathlib import Path
import subprocess

import pytest
from test_app_registry import registry, data, session_headers, install_for
from test_app_runtime import module_url, enable


@pytest.mark.asyncio
@pytest.mark.parametrize("upgrade", [False, True])
async def test_reference_package(registry, monkeypatch, tmp_path, upgrade):
    org = Path(__file__).resolve().parents[4]
    app = org / "apps/orbit-axiom"
    cli = org / "void-sdk/packages/cli/dist/cli.js"
    if not cli.exists() or not (app / "void.manifest.json").exists():
        pytest.skip("Requires local reference checkout and built VOID CLI")
    manifest = json.loads((app / "void.manifest.json").read_bytes())
    if upgrade:
        manifest["platformApi"]["minimum"] = "1.2.0"
        manifest["storage"]["quota"] = {"records": 5000, "bytes": 16777216}
        manifest["storage"]["collections"][0]["indexes"] = ["state"]
        manifest["permissions"]["scopes"] += ["tools:discover","tools:invoke","actions:invoke"]
        manifest["tools"] = [dict(id="save", title="Save", description="Save document and chunks",
            operation=dict(type="action.v1", moduleId="axiom", collections=["documents","chunks"], allow=["create","replace"]))]
    (tmp_path / "void.manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "schemas").mkdir()
    for name in ("documents","chunks"):
        path = f"schemas/{name}.json"
        (tmp_path/path).write_bytes((app/path).read_bytes())
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.ts").write_text('import "./main.css"; document.title="Reference contract test";')
    (tmp_path / "src/main.css").write_text("body{margin:0}")
    for args in [["build"], ["validate"], ["pack","--out","reference.voidapp"]]:
        subprocess.run(["node", str(cli), *args], cwd=tmp_path, check=True, timeout=30)
    raw = (tmp_path / "reference.voidapp").read_bytes()
    enable(monkeypatch)
    publisher = data(await registry.create_publisher(slug="orbit",namespace="orbit"),201)
    release = data(await registry.publish(publisher["id"],manifest))
    artifact = data(await registry.upload(publisher["id"],release["id"],raw))
    from fixtures.github_source_fixture import github_transport, REPOSITORY
    from test_marketplace import MarketplaceFixture
    from src.api.v1.marketplace import github_source
    from src.core.config import settings
    from src.main import app as core
    from src.services.github_marketplace import GitHubSourceVerifier
    monkeypatch.setattr(settings,"PRIVATE_MARKETPLACE_ENABLED",True)
    monkeypatch.setattr(settings,"MARKETPLACE_GITHUB_TOKEN",None)
    monkeypatch.setattr(settings,"MARKETPLACE_GITHUB_REPOSITORIES",{manifest["id"]:REPOSITORY})
    files = {path.relative_to(tmp_path).as_posix():path.read_bytes()
             for path in tmp_path.rglob("*") if path.is_file() and path.suffix in (".json",".css",".js")}
    monkeypatch.setitem(core.dependency_overrides, github_source,
                        lambda: GitHubSourceVerifier(github_transport(files)))
    market = MarketplaceFixture(registry,release,artifact,publisher["id"],files,[])
    submission = data(await market.submit(),201)
    assert submission["status"] == "pending"
    review = f"{market.path}/{submission['id']}/review"
    approval = dict(decision="approved",artifact_digest=artifact["digest"])
    assert data(await registry.client.post(review,headers=session_headers(registry.administrator),
                                          json=approval))["status"] == "approved"
    installed = await install_for(registry,release,artifact,registry.workspace,registry.administrator)
    admin = session_headers(registry.administrator)
    params = {"revision":installed["revision"]}
    url = module_url(registry,installed,"axiom")
    assert (await registry.client.get(url+"/package",headers=admin,params=params)).content == raw
    if upgrade:
        doc = dict(title="Design",kind="diagram",state="active",rev=1,schemaVersion=1,
                   createdAt="2026-12-16",updatedAt="2026-12-16",chunks=["first"])
        chunk = dict(doc="design",key="first",seq=0,hash="00000000",items=[])
        cmd = dict(op="batch", key="save-reference",changes=[
            dict(op="create",collection="chunks",data=chunk),dict(op="create",collection="documents",data=doc)])
        endpoint = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/tools/{installed['id']}/save/invoke"
        result = data(await registry.client.post(endpoint,headers=admin,json=dict(command=cmd,
            installation_revision=installed["revision"],artifact_digest=installed["artifact_digest"])))
        page = data(await registry.client.post(url+"/commands",headers=admin,params=params,
            json=dict(op="query",collection="documents",where={"state":"active"})))
        assert page["items"][0]["id"] == result["result"]["changes"][1]["id"]
