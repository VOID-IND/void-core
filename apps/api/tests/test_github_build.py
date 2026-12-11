import asyncio
import sys

import pytest

from src.services.github_build import build_package
from src.services.github_marketplace import GitHubBuildSource


@pytest.mark.asyncio
@pytest.mark.parametrize("during_spawn", [False, True])
async def test_cancelled_build_reaps_child(monkeypatch, during_spawn):
    started = asyncio.get_running_loop().create_future()
    release_spawn = asyncio.Event()
    spawn = asyncio.create_subprocess_exec

    async def slow_spawn(*_args, **_kwargs):
        process = await spawn(sys.executable, "-c", "import time; time.sleep(60)")
        started.set_result(process)
        if during_spawn:
            await release_spawn.wait()
        return process

    monkeypatch.setattr("src.services.github_build.asyncio.create_subprocess_exec", slow_spawn)
    source = GitHubBuildSource("example/app", 1, "1" * 40, "2" * 40, {"void.manifest.json": b"{}"})
    task = asyncio.create_task(build_package(source))
    process = None
    try:
        process = await asyncio.wait_for(started, timeout=5)
        task.cancel()
        release_spawn.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=5)
        assert process.returncode is not None
    finally:
        release_spawn.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
