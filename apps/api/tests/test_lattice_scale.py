"""Opt-in local HTTP benchmark. The fixture rolls back its disposable dataset."""
import os
from statistics import median
from time import perf_counter
from uuid import UUID

import pytest
from sqlalchemy import insert

from src.models import Project, Research
from test_app_registry import registry, data, session_headers


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("LATTICE_SCALE") != "1", reason="Opt-in PostgreSQL benchmark")
async def test_large_graph(registry, db_sessions):
    workspace = registry.workspace.id
    common = dict(workspace_id=workspace, created_by=registry.administrator.id)
    async with db_sessions.begin() as db:
        await db.execute(insert(Project), [
            dict(common, id=UUID(int=i), name=f"Group {i}", slug=f"p{i}") for i in range(1, 101)])
        for start in range(0, 10000, 1000):
            await db.execute(insert(Research), [
                dict(common, id=UUID(int=i+101), project_id=UUID(int=i//100+1),
                     title=f"Study {i}", slug=f"s{i}") for i in range(start, start+1000)])
    url = f"/api/v1/lattice/{workspace}"
    headers = session_headers(registry.administrator)
    samples = {}

    async def read(category, path="", **params):
        start = perf_counter()
        result = data(await registry.client.get(url + path, headers=headers, params=params))
        samples.setdefault(category, []).append((perf_counter() - start) * 1000)
        return result

    seen = set()
    params = {"limit": 200}
    while True:
        graph = await read("page", **params)
        assert len(graph["nodes"]) <= 200
        for node in graph["nodes"]:
            assert node["id"] not in seen
            seen.add(node["id"])
        if not graph["next_cursor"]:
            break
        params["after"] = graph["next_cursor"]
    assert len(seen) == 10100
    for i in range(20):
        assert len((await read("search", search=f"Study {9900+i}"))["nodes"]) == 1
        assert len((await read("focus", focus=str(UUID(int=i+1))))["edges"]) == 100
        route = await read("trace", "/path", start=str(UUID(int=101+i*100)), end=str(UUID(int=199+i*100)))
        assert len(route["nodes"]) == 3
    for i in range(20):
        previous, target = (1, 2) if i % 2 == 0 else (2, 1)
        start = perf_counter()
        data(await registry.client.post(url, headers=headers, json=dict(
            source=str(UUID(int=101)), port="research_project", previous=str(UUID(int=previous)),
            target=str(UUID(int=target)))))
        samples.setdefault("reconnect", []).append((perf_counter() - start) * 1000)
    for category, values in samples.items():
        print(category, len(values), "median/p95/max ms", *[round(v, 1) for v in
              (median(values), sorted(values)[int(.95*len(values)+.999)-1], max(values))])

    # Exercise a deep chain without loading a workspace-wide edge list into Python.
    from fastapi import HTTPException
    from src.models.task import Task, TaskDependency
    from src.services.task_service import TaskService
    async with db_sessions.begin() as db:
        tasks = [Task(**common, title=str(i)) for i in range(1001)]
        db.add_all(tasks)
        await db.flush()
        await db.execute(insert(TaskDependency), [
            dict(dependent_task_id=a.id, prerequisite_task_id=b.id)
            for a, b in zip(tasks, tasks[1:])])
        start = perf_counter()
        with pytest.raises(HTTPException, match="Circular") as rejected:
            await TaskService(db).add_dependency(tasks[-1], tasks[0])
        assert rejected.value.status_code == 400
        print("1000-edge cycle rejection ms", round((perf_counter()-start)*1000, 1))


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("LATTICE_SCALE") != "1", reason="Opt-in PostgreSQL benchmark")
@pytest.mark.parametrize("size", [100, 500, 1000])
async def test_first_page_at_scale(registry, db_sessions, size):
    workspace = registry.workspace.id
    common = dict(workspace_id=workspace, created_by=registry.administrator.id)
    async with db_sessions.begin() as db:
        project = Project(**common, name="Hub", slug="hub")
        db.add(project)
        await db.flush()
        await db.execute(insert(Research), [
            dict(common, project_id=project.id, title=f"Study {i}", slug=f"s{i}") for i in range(size-1)])
    headers = session_headers(registry.administrator)
    url = f"/api/v1/lattice/{workspace}"
    times = []
    for _ in range(5):
        started = perf_counter()
        result = data(await registry.client.get(url, headers=headers, params={"focus":str(project.id)}))
        times.append((perf_counter()-started)*1000)
        assert len(result["edges"]) == min(160, size-1)
        assert bool(result["next_cursor"]) == (size > 161)
    print(size, "node hub median first page ms", round(median(times), 1))
