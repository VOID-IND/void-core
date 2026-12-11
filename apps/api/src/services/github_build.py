"""Assemble verified Git data using the trusted VDK in a disposable child process."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import shutil
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from src.services.app_artifact import MAX_ARTIFACT_BYTES
from src.services.github_marketplace import GitHubBuildSource

BUILDER = "void-vdk-pack-v1"
BUILD_TIMEOUT = 10


class BuildUnavailable(ValueError):
    pass


class BuildFailed(ValueError):
    pass


@dataclass(frozen=True)
class BuildProvenance:
    repository: str
    repository_id: int
    commit_sha: str
    tree_sha: str
    artifact_digest: str
    builder: str = BUILDER


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    await process.wait()


async def build_package(source: GitHubBuildSource) -> tuple[bytes, BuildProvenance]:
    node = shutil.which("node")
    vdk = Path(__file__).resolve().parents[4] / "packages" / "vdk"
    dependency = vdk / "node_modules" / "fflate"
    if node is None or not dependency.is_dir():
        raise BuildUnavailable("The local builder requires Node with permission support and installed VDK dependencies.")

    # The subprocess receives only trusted VDK code and verified data files, without the host environment.
    with TemporaryDirectory(prefix="void-build-") as directory:
        scratch = Path(directory).resolve()
        package = scratch / "source"
        runner = scratch / "runner"
        (runner / "bin").mkdir(parents=True)
        shutil.copyfile(vdk / "bin" / "void-vdk.mjs", runner / "bin" / "void-vdk.mjs")
        shutil.copyfile(vdk / "index.mjs", runner / "index.mjs")
        shutil.copytree(dependency, runner / "node_modules" / "fflate")
        for name, raw in source.files.items():
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts:
                raise BuildFailed("The build source contains an invalid path.")
            destination = package.joinpath(*path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
        output = scratch / "release.voidapp"
        spawned = asyncio.create_task(
            asyncio.create_subprocess_exec(
                str(Path(node).resolve()), "--permission", "--max-old-space-size=64",
                f"--allow-fs-read={scratch}", f"--allow-fs-write={output}",
                str(runner / "bin" / "void-vdk.mjs"), "pack", str(package), str(output),
                cwd=scratch, env={"TZ": "UTC"},
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
        )
        try:
            process = await asyncio.shield(spawned)
        except asyncio.CancelledError:
            try:
                await _stop_process(await spawned)
            except OSError:
                pass
            raise
        except OSError as exc:
            raise BuildUnavailable("Could not start the local VDK builder.") from exc
        try:
            code = await asyncio.wait_for(process.wait(), timeout=BUILD_TIMEOUT)
        except (TimeoutError, asyncio.CancelledError) as exc:
            await _stop_process(process)
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise BuildFailed("The local build timed out.") from exc
        if code == 9:
            raise BuildUnavailable("The local Node installation does not support the VDK builder options.")
        if code != 0 or not output.is_file() or not 0 < output.stat().st_size <= MAX_ARTIFACT_BYTES:
            raise BuildFailed("The local VDK could not build a valid package from this commit.")
        payload = output.read_bytes()

    # Verify output matches the source snapshot independently of the subprocess.
    expected = {"manifest.json" if name == "void.manifest.json" else name: raw for name, raw in source.files.items()}
    try:
        with ZipFile(BytesIO(payload)) as artifact:
            members = artifact.infolist()
            if len(members) != len(expected) or set(artifact.namelist()) != set(expected):
                raise BuildFailed("The package members differ from the verified source.")
            for member in members:
                raw = expected[member.filename]
                if member.file_size != len(raw) or artifact.read(member) != raw:
                    raise BuildFailed("A package member differs from the verified source.")
    except (BadZipFile, OSError, NotImplementedError) as exc:
        raise BuildFailed("The local VDK returned an invalid package.") from exc
    return payload, BuildProvenance(
        source.repository, source.repository_id, source.commit_sha, source.tree_sha, sha256(payload).hexdigest(),
    )
