import pytest
from test_app_registry import registry, session_headers, install_for, data
from test_app_runtime import app_manifest, enable, publish_app, module_url


def manifest():
    m = app_manifest()
    m["platformApi"]["minimum"] = "1.2.0"
    m["storage"]["quota"] = {"bytes": 32768, "records": 2}
    m["storage"]["collections"][0]["indexes"] = ["done"]
    return m


async def setup(registry, monkeypatch, document=None, package=None):
    enable(monkeypatch)
    _, release, artifact = await publish_app(registry, document or manifest(), package)
    return await install_for(registry, release, artifact, registry.workspace, registry.administrator)


def client(r, installed):
    async def call(command, status=200, actor=None):
        res = await r.client.post(module_url(r, installed, suffix="/commands"),
            headers=session_headers(actor or r.administrator), params={"revision":installed["revision"]}, json=command)
        assert res.status_code == status, res.text
        return res.json().get("data")
    return call


def create(title):
    return dict(op="create", collection="tasks", data=dict(title=title,done=False))


def batch(*ops, key="test-key", dry=False):
    return dict(op="batch", changes=list(ops), key=key, dryRun=dry)


@pytest.mark.asyncio
async def test_atomic(registry, monkeypatch):
    installed = await setup(registry, monkeypatch)
    call = client(registry, installed)
    cmd = batch(create("a"),create("b"))
    await call(cmd,403,registry.second_owner)
    await call(batch(create("a"),dict(create("b"),data={})),422)
    await call(batch(create("a"), create("b"), create("c")), 409)
    assert (await call({"op":"quota"}))["used"]["records"] == 0
    await call(dict(cmd,dryRun=True))
    assert (await call({"op":"quota"}))["used"]["records"] == 0
    result = await call(cmd)
    assert result == await call(cmd)
    await call(batch(create("c")),409)
    await call(batch(create("c"),key="full-test"),409)
    q = dict(op="query",collection="tasks",where={"done":False},sort="-updated",limit=1)
    page = await call(q)
    second = await call(dict(q,after=page["next_cursor"]))
    assert second["items"][0]["id"] != page["items"][0]["id"]
    await call(dict(q,where={"title":"b"}),422)
    change = dict(create("x"),op="replace",**result["changes"][0])
    assert (await call(batch(change,key="write-ok")))["changes"][0]["revision"] == 2
    await call(batch(change,key="old-write"),409)
    a, b = [dict(op="remove", collection="tasks", **item) for item in result["changes"]]
    await call(batch(b, a, key="stale-remove"), 409)
    removal = batch(b, dict(a, revision=2), key="batch-remove")
    await call(removal, 403, registry.second_owner)
    await call(dict(removal, dryRun=True))
    assert (await call({"op":"quota"}))["used"]["records"] == 2
    removed = await call(removal)
    assert removed == await call(removal)
    assert [r["id"] for r in removed["changes"]] == [b["id"], a["id"]]
    assert (await call({"op":"quota"}))["used"]["records"] == 0


@pytest.mark.asyncio
async def test_headless_action(registry, monkeypatch):
    m = manifest()
    m["permissions"]["scopes"] += ["tools:discover","tools:invoke","actions:invoke"]
    m["tools"] = [dict(id="write",title="Write tasks",description="Validated task creations.",
        operation=dict(type="action.v1",moduleId="main",collections=["tasks"],allow=["create","get"]))]
    installed = await setup(registry, monkeypatch, m)
    url = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/tools/{installed['id']}/write/invoke"
    async def run(command, status=200, actor=None):
        res = await registry.client.post(url, headers=session_headers(actor or registry.administrator),
            json=dict(command=command,installation_revision=installed["revision"],artifact_digest=installed["artifact_digest"]))
        assert res.status_code == status, res.text
        return res.json().get("data",{}).get("result")
    cmd = batch(create("offline"))
    await run(cmd,403,registry.member)
    await run(dict(cmd,dryRun=True))
    assert (await client(registry,installed)({"op":"quota"}))["used"]["records"] == 0
    result = await run(cmd)
    assert result == await run(cmd)
    await run(dict(op="query",collection="tasks"),403)
    row = await run(dict(op="get",collection="tasks",id=result["changes"][0]["id"]))
    assert row["data"]["title"] == "offline"
    from src.core.security import create_mcp_oauth_access_token
    from uuid import uuid4
    async def rpc(scope):
        token = create_mcp_oauth_access_token(subject=str(registry.administrator.id),client_id="action-client",
            scope=scope,audience="http://test/mcp",jti=str(uuid4()),workspace_id=str(registry.workspace.id))
        args = dict(workspace_id=str(registry.workspace.id),installation_id=installed["id"],tool_id="write",
            installation_revision=installed["revision"],artifact_digest=installed["artifact_digest"],
            command=dict(op="get",collection="tasks",id=row["id"]))
        response = await registry.client.post("/mcp",headers={"Authorization":f"Bearer {token}"},
            json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"invoke_extension_tool","arguments":args}})
        return response.json()["result"]
    assert (await rpc("extensions:invoke"))["isError"]
    response = await rpc("extensions:invoke extensions:actions")
    assert not response["isError"] and "<untrusted_external_data>" in response["content"][0]["text"]
    endpoint = registry.workspace_path(registry.workspace,f"installations/{installed['id']}/revoke")
    data(await registry.client.post(endpoint, headers=session_headers(registry.administrator),json=dict(expected_revision=1)))
    await run(cmd,404)



@pytest.mark.asyncio
async def test_published_children(registry, monkeypatch):
    from test_app_runtime import app_package
    m = manifest()
    m["storage"]["collections"].append(dict(name="nodes",schemaPath="schemas/nodes.json",schemaVersion=1))
    m["elements"].append(dict(m["elements"][0],type="service",collection="nodes",parentCollection="tasks",
        publishedField="visible",ports=["references_record"]))
    m["permissions"]["scopes"] += ["lattice:inspect","lattice:write"]
    installed = await setup(registry,monkeypatch,m,app_package(m,extra={"schemas/nodes.json":b'{"type":"object"}'}))
    call = client(registry,installed)
    doc = (await call(batch(create("root"))))["changes"][0]["id"]
    child = dict(op="create",collection="nodes",data={"parentId":doc,"title":"child","visible":False})
    entity = (await call(batch(child,key="add-node")))["changes"][0]
    async def graph(status=200,**kwargs):
        res = await registry.client.post(module_url(registry,installed,suffix="/graph"),
            headers=session_headers(registry.administrator),params=dict(revision=1),json=kwargs)
        assert res.status_code == status, res.text
        return res.json().get("data")
    assert len((await graph(op="search"))["items"]) == 1
    child["data"]["visible"] = True
    await call(batch(dict(child,op="replace",**entity),key="make-visible"))
    opened = await graph(op="open",id=doc,element=entity["id"])
    assert opened["record"] == doc
    change = dict(source=entity["id"],previous=None,target=doc,port="references_record")
    await graph(op="change",change=change)
    await graph(409,op="change",change=change)
    assert any(e["port"] == "references_record" for e in (await graph(op="inspect",id=entity["id"]))["edges"])
    await graph(op="change",change=dict(change,previous=doc,target=None))
    await call(batch(dict(op="remove",collection="tasks",id=doc,revision=1),key="root-delete"))
    assert not (await graph(op="search"))["items"]


@pytest.mark.asyncio
async def test_private_context(registry, monkeypatch, db_sessions):
    from src.models import WorkspaceMembership
    from sqlalchemy import update
    async with db_sessions() as db:
        await db.execute(update(WorkspaceMembership).where(WorkspaceMembership.user_id==registry.member.id).values(role="admin"))
        await db.commit()
    m = manifest()
    m["permissions"]["scopes"].append("user:read")
    installed = await setup(registry, monkeypatch, m)
    async def prefs(op, actor=None, status=200, **args):
        response = await registry.client.post(module_url(registry, installed, suffix="/preferences"),
            headers=session_headers(actor or registry.administrator), params={"revision":installed["revision"]},
            json=dict(op=op, **args))
        assert response.status_code == status, response.text
        return response.json().get("data")
    assert (await prefs("context"))["user"] == {"id":str(registry.administrator.id),
        "displayName":registry.administrator.display_name}
    await prefs("set",value={"theme":"night"})
    await prefs("set",slot="recovery",value={"draft":"demo"})
    assert (await prefs("get",registry.member))["value"] is None
    await prefs("get",registry.second_owner,403)
    assert (await prefs("get"))["value"] == {"theme":"night"}
    await prefs("set",status=422,value={"secret":"x"*17000})
    await prefs("clear",slot="recovery")
    assert (await prefs("get",slot="recovery"))["value"] is None
    endpoint = registry.workspace_path(registry.workspace,f"installations/{installed['id']}/revoke")
    data(await registry.client.post(endpoint, headers=session_headers(registry.administrator),json=dict(expected_revision=1)))
    await prefs("get",status=404)


@pytest.mark.asyncio
async def test_cross_app_reconnect_and_revocation(registry, monkeypatch, db_sessions):
    from src.models.task import Task
    from test_app_runtime import app_package
    enable(monkeypatch)
    source = manifest()
    source["permissions"]["scopes"] += ["lattice:inspect","lattice:write"]
    source["elements"][0]["ports"] = ["references_task","references_record"]
    publisher, release, artifact = await publish_app(registry, source)
    a = await install_for(registry,release,artifact,registry.workspace,registry.administrator)
    m = app_manifest(id="acme.other")
    other = data(await registry.publish(publisher["id"],m))
    pkg = data(await registry.upload(publisher["id"],other["id"],app_package(m)))
    data(await registry.offer(publisher["id"],other["id"]))
    b = await install_for(registry,other,pkg,registry.workspace,registry.administrator)
    src = (await client(registry,a)(batch(create("source"))))["changes"][0]["id"]
    targets = (await client(registry,b)(batch(create("one"),create("two"))))["changes"]
    one,two = [row["id"] for row in targets]
    headers = session_headers(registry.administrator)

    async def graph(status=200,**body):
        response = await registry.client.post(module_url(registry,a,suffix="/graph"),
            headers=headers,params=dict(revision=1),json=body)
        assert response.status_code==status,response.text
        return response.json().get("data")

    edge = dict(source=src,port="references_record",previous=None,target=one)
    await graph(op="change",change=edge)
    await graph(op="change",change=dict(edge,previous=one,target=two))
    await graph(404,op="open",id=two)
    await graph(404,op="change",change=dict(edge,source=one,target=src))
    assert (await graph(op="navigate",id=two))["installation"]==b["id"]
    async with db_sessions.begin() as db:
        task = Task(workspace_id=registry.workspace.id,created_by=registry.administrator.id,title="linked")
        foreign = Task(workspace_id=registry.second_workspace.id,created_by=registry.second_owner.id,title="private")
        db.add_all([task,foreign])
    await graph(404,op="change",change=dict(edge,port="references_task",target=str(foreign.id)))
    await graph(op="change",change=dict(edge,port="references_task",target=str(task.id)))
    async with db_sessions.begin() as db:
        await db.delete(await db.get(Task,task.id))
    endpoint = registry.workspace_path(registry.workspace,f"installations/{b['id']}/revoke")
    data(await registry.client.post(endpoint,headers=headers,json=dict(expected_revision=1)))
    await graph(404,op="navigate",id=two)
    assert not (await graph(op="inspect",id=src))["edges"]


def test_bounded_schema():
    from src.services.extension_storage_schema import collection_validator, validate_record
    schema = b'{"type":"object","properties":{"ids":{"type":"array","maxItems":8,"uniqueItems":true,"items":{"type":"integer","multipleOf":2,"exclusiveMinimum":0}}}}'
    collection_validator(schema)
    validate_record(b'{"ids":[2,4]}',schema)
    for bad in [b'{"ids":[2,2]}',b'{"ids":[0]}',b'{"ids":[3]}']:
        with pytest.raises(ValueError):
            validate_record(bad,schema)
    with pytest.raises(ValueError):
        collection_validator(schema.replace(b'"maxItems":8',b'"maxItems":129'))


@pytest.mark.asyncio
async def test_direct_credential_rotation_and_partition(registry, monkeypatch):
    from test_app_registry import mint, storage_auth, STORAGE
    installed = await setup(registry, monkeypatch)
    cmd = batch(create("direct"))
    async def send(scopes, status=200):
        token = await mint(registry, installed, scopes)
        response = await registry.client.post(f"{STORAGE}/commands", headers=storage_auth(token), json=cmd)
        assert response.status_code == status, response.text
        return response.json().get("data")
    await send(["storage:read"],403)
    original = await send(["storage:write"])
    assert original == await send(["storage:write"])
    frame = client(registry, installed)
    assert (await frame({"op":"quota"}))["used"]["records"] == 1
    assert not (await frame({"op":"query","collection":"tasks"}))["items"]
