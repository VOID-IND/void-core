"""Run from apps/api. Creates a private socket-only cluster and independent loopback API processes."""
import asyncio
import math
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
from time import perf_counter

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def exercise(ports, workers):
    from sqlalchemy import insert, text
    from src.core.database import async_session_maker as sessions, engine
    from src.core.security import create_access_token
    from src.models import User, Workspace, WorkspaceMembership, Project, Research, ResourceAccessGrant

    engine.echo = False
    async with sessions.begin() as db:
        users = [User(display_name=f"Session {n}", is_email_verified=True) for n in range(13)]
        db.add_all(users)
        await db.flush()
        ws = Workspace(name="Scale", slug="scale", owner_id=users[0].id)
        other = Workspace(name="Private", slug="private", owner_id=users[-1].id)
        db.add_all([ws, other])
        await db.flush()
        db.add_all(WorkspaceMembership(user_id=u.id, workspace_id=ws.id, role="member" if i==11 else "admin")
                   for i,u in enumerate(users[1:12],1))
        common = dict(workspace_id=ws.id, created_by=users[0].id)
        projects = [Project(**common, name=f"Area {i}", slug=f"area-{i}") for i in range(100)]
        db.add_all(projects)
        db.add(Project(workspace_id=other.id, created_by=users[-1].id, name="FOREIGN", slug="foreign"))
        await db.flush()
        grant = ResourceAccessGrant(workspace_id=ws.id, user_id=users[11].id, role="viewer",
                                    resource_id=projects[0].id, resource_type="project")
        db.add(grant)
        for start in range(0,10000,1000):
            await db.execute(insert(Research), [dict(**common, title=f"Study {i}", slug=f"s-{i}",
                             project_id=projects[i//100].id) for i in range(start,start+1000)])
        papers = (await db.scalars(text("SELECT id FROM researches WHERE title IN ('Study 0','Study 1')"))).all()
    headers = [{"Authorization":"Bearer "+create_access_token(str(user.id))} for user in users]
    roots = [f"http://127.0.0.1:{port}" for port in ports]
    urls = [f"{root}/api/v1/lattice/{ws.id}" for root in roots]
    async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
        async def listeners():
            async with sessions() as db:
                return (await db.scalars(text("SELECT pid FROM pg_stat_activity WHERE application_name='void_lattice_listener'"))).all()
        if os.getenv("LATTICE_SERVERLESS") == "1":
            await serverless(http, roots, urls, headers, projects, papers, grant, sessions, listeners)
            await engine.dispose()
            return
        for _ in range(100):
            if len(await listeners()) == len(ports):
                break
            await asyncio.sleep(.1)
        else:
            raise RuntimeError("All listeners must be connected")
        visits = [0] * len(ports)
        async def read(i, worker, **params):
            visits[worker] += 1
            res = await http.get(urls[worker], headers=headers[i], params=params)
            assert res.status_code == 200, res.status_code
            assert "FOREIGN" not in res.text
            return res.json()["data"]
        assert (await http.get(urls[0],headers=headers[-1])).status_code==403
        async def watch(i, worker, **params):
            page = await read(i,worker,**params)
            pending = asyncio.create_task(read(i, worker, since=page["watch"], **params))
            await asyncio.sleep(.35)
            assert not pending.done()
            return pending
        async def write(i, step):
            a,b = (0,1) if step%2==0 else (1,0)
            res = await http.post(urls[i], headers=headers[i], json=dict(
                source=str(papers[i]), port="research_project", previous=str(projects[a].id),
                target=str(projects[b].id)))
            assert res.status_code==200, res.status_code
        pending = await watch(2,1,focus=str(papers[0]))
        start = perf_counter()
        await write(0,0)
        page = await asyncio.wait_for(pending,4)
        assert page["edges"][0]["target"]==str(projects[1].id)
        print("Worker A to B ms",round((perf_counter()-start)*1000),flush=True)
        await write(0,1)
        pending = await watch(11,0)
        async with sessions() as db:
            await db.execute(text("UPDATE projects SET name='Discard' WHERE id=:id"),{"id":projects[0].id})
            await db.rollback()
        async with sessions.begin() as db:
            await db.execute(text("UPDATE projects SET name='Hidden' WHERE id=:id"),{"id":projects[1].id})
        await asyncio.sleep(.4)
        assert not pending.done()
        async with sessions.begin() as db:
            await db.delete(await db.get(ResourceAccessGrant, grant.id))
        assert (await asyncio.wait_for(pending,4))["nodes"]==[]
        pending = await watch(3,0,focus=str(projects[0].id))
        old = await listeners()
        async with sessions.begin() as db:
            for pid in old:
                await db.execute(text("SELECT pg_terminate_backend(:pid)"),{"pid":pid})
            await db.execute(text("UPDATE projects SET name='Recovered' WHERE id=:id"),{"id":projects[0].id})
        assert any(n["title"]=="Recovered" for n in (await asyncio.wait_for(pending,6))["nodes"])
        assert len(set(await listeners())-set(old))==len(ports)
        print("Hidden writes, rollback, revocation, listener recovery passed",flush=True)
        duration = int(os.getenv("LATTICE_SECONDS","120"))
        live = os.getenv("LATTICE_WATCHERS") == "1"
        samples = {}
        errors = []
        start = perf_counter()
        async def monitor():
            while True:
                rss = subprocess.check_output(
                    ["ps", "-o", "rss=", "-p", ",".join(str(w.pid) for w in workers)], text=True
                )
                async with sessions() as db:
                    connections = await db.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()"))
                print("sample", round(perf_counter()-start), "rss MiB", [round(int(v)/1024,1) for v in rss.split()],
                      "connections", connections, "visits", visits, "errors", len(errors), flush=True)
                await asyncio.sleep(30)
        async def session(i):
            count = 0
            fingerprint = None
            # Four readers watch their paper on the process opposite the writer.
            watching = live and 2 <= i <= 5
            while perf_counter()-start < duration - (1 if watching else 0):
                then=perf_counter()
                kind = "write" if i<2 else "member" if i==11 else ["page","search","focus"][i%3]
                try:
                    if watching:
                        kind = "watch" if fingerprint else "initial"
                        opts = {"since": fingerprint} if fingerprint else {}
                        result = await read(i, (i + 1) % len(ports), focus=str(papers[i % 2]), **opts)
                        assert result.get("watch") and result["watch"] != fingerprint
                        assert len(result["edges"]) == 1, "Inconsistent focused page"
                        target = result["edges"][0]["target"]
                        assert target in {str(projects[j].id) for j in (0,1)}
                        assert {n["id"] for n in result["nodes"]} == {target, str(papers[i % 2])}
                        source = next(n for n in result["nodes"] if n["kind"] == "research")
                        assert source["current"]["research_project"]["id"] == target
                        fingerprint = result["watch"]
                    elif kind=="write":
                        await write(i,count)
                    elif kind=="member":
                        assert not (await read(i,(i+count)%len(ports)))["nodes"]
                    elif kind=="focus":
                        assert (await read(i,(i+count)%len(ports),focus=str(projects[2+count%98].id)))["edges"]
                    elif kind=="search":
                        assert (await read(i,(i+count)%len(ports),search=f"Study {9000+count%1000}"))["nodes"]
                    else:
                        assert len((await read(i,(i+count)%len(ports)))["nodes"])==160
                    samples.setdefault(kind,[]).append((perf_counter()-then)*1000)
                    count+=1
                except Exception as exc:
                    errors.append((i, type(exc).__name__, str(exc)[:60]))
                await asyncio.sleep(0 if watching else .35 if i<2 else .2)
            return count
        monitor_task = asyncio.create_task(monitor())
        try:
            counts = await asyncio.gather(*(session(i) for i in range(12)))
        finally:
            monitor_task.cancel()
            try:
                await monitor_task
            except asyncio.CancelledError:
                pass
        assert all(visits)
        print("Read requests per replica", visits)
        print("Seconds",round(perf_counter()-start,1),"successes per user",counts,"errors",len(errors),errors[:3])
        for kind,values in samples.items():
            ordered=sorted(values)
            print(kind,len(values),"p50/p95/p99 ms",*[round(ordered[math.ceil(len(values)*q)-1],1) for q in (.5,.95,.99)])
        assert min(counts)>0 and not errors
    await engine.dispose()


async def serverless(http, roots, urls, headers, projects, papers, grant, sessions, listeners):
    from src.models import ResourceAccessGrant
    from sqlalchemy import text

    for root in roots:
        for _ in range(100):
            try:
                if (await http.get(root + "/health")).is_success:
                    break
            except httpx.ConnectError:
                pass
            await asyncio.sleep(.1)
        else:
            raise RuntimeError("Function entry point did not start")
    assert await listeners() == []
    assert (await http.get(urls[0], headers=headers[-1])).status_code == 403
    assert (await http.get(urls[0])).status_code == 401

    async def get(replica, user=0, **params):
        response = await http.get(urls[replica], headers=headers[user], params=params, timeout=5)
        assert response.status_code == 200, response.status_code
        assert response.headers["cache-control"] == "no-store"
        assert len(response.content) < 4_500_000
        payload = response.json()["data"]
        assert "watch" not in payload
        return payload, len(response.content)

    page, size = await get(0, limit=200)
    assert len(page["nodes"]) == 200
    for index in range(len(roots)):
        same, tiny = await get(index, limit=200, since=page["revision"])
        assert same == {"unchanged": True}
    print("Hosted page / unchanged bytes", size, tiny)
    member, _ = await get(1, 11)
    assert len(member["nodes"]) == 1
    async with sessions.begin() as db:
        await db.delete(await db.get(ResourceAccessGrant, grant.id))
    cleared, _ = await get(0, 11, since=member["revision"])
    assert cleared["nodes"] == []
    opts = {"focus": str(papers[0])}
    page, _ = await get(0, **opts)
    for i in range(20):
        previous, target = projects[i%2], projects[1-i%2]
        response = await http.post(urls[i%len(roots)], headers=headers[0], json={
            "source": str(papers[0]), "port": "research_project", "previous": str(previous.id),
            "target": str(target.id)})
        assert response.status_code == 200
        page, _ = await get((i+1)%len(roots), since=page["revision"], **opts)
        assert page["edges"][0]["target"] == str(target.id)
    await asyncio.sleep(.15)
    async with sessions() as db:
        idle = await db.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()"))
        assert idle == 0, idle
    print("Hosted continuity, revocation, isolation, no pinned sessions passed")


def main():
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="void-load-") as tmp:
        cluster=tmp+"/pg"
        subprocess.run(["initdb","-D",cluster,"-U","postgres","-A","trust"],check=True,stdout=subprocess.DEVNULL)
        subprocess.run(["pg_ctl","-D",cluster,"-o",f"-h '' -k {tmp} -p 55499","-l",tmp+"/postgres.log","start","-w"],check=True)
        workers=[]
        try:
            url=f"postgresql://postgres@/postgres?host={tmp}&port=55499"
            os.environ.update(DATABASE_URL_SYNC=url,DATABASE_URL=url.replace("postgresql:","postgresql+asyncpg:"),
                JWT_SECRET_KEY=secrets.token_hex(32),ENVIRONMENT="development",FRONTEND_ORIGIN="http://127.0.0.1:3320",
                LATTICE_DISTRIBUTED_ENABLED="true",PRIVATE_APP_REGISTRY_ENABLED="true",GITHUB_BUILDS_ENABLED="false",
                PRIVATE_MARKETPLACE_ENABLED="false",CENTRAL_MARKETPLACE_ENABLED="false",HOSTED_EXTENSION_PLATFORM_ENABLED="false",
                SUPABASE_URL="",SUPABASE_SERVICE_ROLE_KEY="",GEMINI_API_KEY="",SMTP_HOST="",RESEND_API_KEY="")
            subprocess.run([sys.executable,"-m","alembic","upgrade","head"],check=True)
            entry = "src.main:app"
            if os.getenv("LATTICE_SERVERLESS") == "1":
                os.environ.update(VERCEL="1", VERCEL_ENV="production", ENVIRONMENT="production")
                entry = "api.index:app"
            ports=[]
            replicas = int(os.getenv("LATTICE_REPLICAS", "2"))
            if not 2 <= replicas <= 8:
                raise ValueError("Choose 2 to 8 replicas")
            for _ in range(replicas):
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1",0))
                    ports.append(sock.getsockname()[1])
                workers.append(subprocess.Popen([sys.executable,"-m","uvicorn",entry,"--host","127.0.0.1",
                    "--port",str(ports[-1]),"--no-access-log"],stdout=subprocess.DEVNULL))
            asyncio.run(exercise(ports, workers))
        finally:
            for worker in workers:
                worker.terminate()
                worker.wait(timeout=25)
            subprocess.run(["pg_ctl","-D",cluster,"stop","-m","fast","-w"],check=True)


if __name__=="__main__":
    main()
