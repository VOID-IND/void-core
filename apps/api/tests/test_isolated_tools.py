import shutil
import pytest
from fastapi import HTTPException
from src.core.config import settings
from src.services.isolated_tools import evaluate
from test_app_registry import registry, session_headers, data
from test_app_runtime import app_package
from test_platform_v2 import manifest, setup, client


@pytest.mark.asyncio
async def test_no_host_bindings_and_bounded_guest():
    result = await evaluate("""var VoidPlanner = {plan:()=>({bindings:[
        typeof process, typeof require, typeof fetch, typeof std, typeof os, typeof WebAssembly,
        typeof XMLHttpRequest, typeof navigator, typeof document
    ]})}""", {})
    assert result["bindings"] == ["undefined"] * 9
    for expression in ["while(true){}", 'return {text:"a".repeat(300000)}',
                       'return {text:"x".repeat(100000000)}']:
        with pytest.raises(HTTPException):
            await evaluate("var VoidPlanner={plan(){"+expression+"}}", {})


@pytest.mark.asyncio
async def test_reviewed_plan(registry, monkeypatch):
    monkeypatch.setattr(settings, "ISOLATED_TOOLS_ENABLED", True)
    m = manifest()
    m["permissions"]["scopes"] += ["tools:discover","tools:invoke","actions:invoke","tools:execute"]
    schema = dict(type="object",properties={"title":{"type":"string"}},required=["title"],additionalProperties=False)
    m["tools"] = [dict(id="custom",title="New task",description="Create a task",
        operation=dict(type="planner.v1",moduleId="main",collections=["tasks"],allow=["create"],
                       inputSchema=schema,outputSchema=schema))]
    source = b"""var VoidPlanner={plan({input}) {
      if(input.title==="read")return {reads:[{op:"query",collection:"tasks"}]};
      const changes=[{op:"create",collection:input.title==="escape"?"other":"tasks",data:{title:input.title,done:false}}];
      if(input.title==="bad")changes.push({op:"create",collection:"tasks",data:{}});
      return {changes,output:input.title==="invalid"?{}:input};
    }}"""
    installed = await setup(registry, monkeypatch, m, app_package(m, extra={"app/tools.js":source}))
    url = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/tools/{installed['id']}/custom/invoke"
    async def invoke(title, status=200, *, actor=None, dry=False, **overrides):
        payload = dict(command=dict(op="plan",key="planner-test",input={"title":title},dryRun=dry),
                       installation_revision=installed["revision"],artifact_digest=installed["artifact_digest"])
        res = await registry.client.post(url,headers=session_headers(actor or registry.administrator),
                                          json={**payload,**overrides})
        assert res.status_code == status, res.text
        return res.json().get("data",{}).get("result")
    await invoke("test",403,actor=registry.second_owner)
    await invoke("test",403,actor=registry.member)
    await invoke("test",409,artifact_digest="a"*64)
    await invoke("test",409,installation_revision=2)
    await invoke("test",422,command=dict(op="get",collection="tasks",id=installed["id"]))
    await invoke("read",403)
    await invoke("escape",403)
    await invoke("invalid",422)
    await invoke("bad",422)
    assert (await invoke("test",dry=True))["dryRun"]
    assert (await client(registry,installed)({"op":"quota"}))["used"]["records"] == 0
    committed = await invoke("test")
    assert committed["output"] == {"title":"test"}
    assert committed == await invoke("test")
    await invoke("different",409)
    assert (await client(registry,installed)({"op":"quota"}))["used"]["records"] == 1
    monkeypatch.setattr(settings, "ISOLATED_TOOLS_ENABLED", False)
    await invoke("test",404)
    monkeypatch.setattr(settings, "ISOLATED_TOOLS_ENABLED", True)
    endpoint = registry.workspace_path(registry.workspace,f"installations/{installed['id']}/revoke")
    data(await registry.client.post(endpoint, headers=session_headers(registry.administrator),json=dict(expected_revision=1)))
    await invoke("test",404)


def test_hosted_gate(monkeypatch):
    from src.services.isolated_tools import enabled
    for key in ("ISOLATED_TOOLS_ENABLED", "APP_RUNTIME_ENABLED",
                "PRIVATE_APP_REGISTRY_ENABLED", "HOSTED_EXTENSION_PLATFORM_ENABLED"):
        monkeypatch.setattr(settings, key, True)
    monkeypatch.setattr(settings, "HOSTED_EXTENSION_FRONTEND_ORIGIN", "https://example.org")
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert not enabled()
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert enabled()
    monkeypatch.setattr(settings, "ISOLATED_TOOLS_ENABLED", False)
    assert not enabled()


@pytest.mark.asyncio
async def test_hosted_transport(monkeypatch):
    import subprocess
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from vercel import sandbox
    from src.services.hosted_planner import hosted_runner

    db = SimpleNamespace(scalar=AsyncMock(return_value=False))
    with pytest.raises(HTTPException) as busy:
        async with hosted_runner(db):
            pytest.fail("Should reject admission")
    assert busy.value.status_code == 429
    db.scalar.return_value = True
    stopped = []

    class TestBox:
        async def run_command(self, command, args, **options):
            assert options["kill_after"] == 3 and command == "node"
            assert "private-test" not in str(args)
            # Execute the actual production driver with a trusted test fixture.
            proc = subprocess.run([shutil.which(command), *args], input=options["input"], env={},
                                  timeout=4, capture_output=True)
            options["stdout"].write(proc.stdout)
            return proc

    @asynccontextmanager
    async def create(**options):
        assert options["network_policy"].mode == "deny-all"
        assert options["destroy"] and not options["persistent"]
        assert not options["ports"] and not options["env"]
        try:
            yield TestBox()
        finally:
            stopped.append(True)

    monkeypatch.setattr(sandbox, "create_sandbox", create)
    async with hosted_runner(db) as run:
        source = 'var VoidPlanner={plan:ctx=>({value:ctx.input,host:[typeof process,typeof require,typeof fetch,typeof WebAssembly]})}'
        assert await run(source, {"input":"private-test"}) == {"value":"private-test","host":["undefined"]*4}
        for body in ["while(true){}", 'return "z".repeat(270000)', 'return eval("1")']:
            with pytest.raises(HTTPException):
                await run("var VoidPlanner={plan(){"+body+"}}", {})
    assert stopped == [True]

    def unavailable(**kwargs):
        raise RuntimeError("provider credentials")
    monkeypatch.setattr(sandbox, "create_sandbox", unavailable)
    with pytest.raises(HTTPException) as error:
        async with hosted_runner(db):
            pytest.fail("No local fallback")
    assert error.value.status_code == 503 and "credentials" not in error.value.detail
