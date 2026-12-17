"""One deny-all Vercel Sandbox per invocation. Never evaluate app code in Core."""
import subprocess
from io import BytesIO
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import HTTPException
from sqlalchemy import func, select

from src.services.extension_storage_schema import canonical_json, json_object

# The sandbox VM is the trust boundary. Node limits and a fresh JS realm per
# round are defense in depth. No interpolated app text in argv or shell.
DRIVER = r"""
const vm = require('node:vm');
(async () => {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const {source, request} = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  const code = 'delete globalThis.WebAssembly;\n' + source + '\n;JSON.stringify(VoidPlanner.plan(JSON.parse(' +
    JSON.stringify(JSON.stringify(request)) + ')))';
  const result = vm.runInNewContext(code, Object.create(null), {
    timeout: 600, microtaskMode: 'afterEvaluate',
    contextCodeGeneration: {strings:false, wasm:false}
  });
  if (typeof result !== 'string' || Buffer.byteLength(result)>262144) process.exit(1);
  process.stdout.write(result);
})().catch(() => process.exit(1));
"""
ARGS = ["--permission", "--max-old-space-size=96", "-e", DRIVER]


class BoundedOutput(BytesIO):
    """Cap the SDK receive buffer independently of the guest-side guard."""

    def write(self, data):
        if self.tell() + len(data) > 262144:
            raise ValueError("Output limit exceeded")
        return super().write(data)


@asynccontextmanager
async def hosted_runner(db):
    # Bound concurrency across API replicas, even under transaction pooling.
    for slot in range(4):
        if await db.scalar(select(func.pg_try_advisory_xact_lock(1448036676, slot))):
            break
    else:
        raise HTTPException(429, "Isolated runner busy")
    stack = AsyncExitStack()
    try:
        from vercel import sandbox
        from vercel.api import session

        await stack.enter_async_context(session())
        box = await stack.enter_async_context(sandbox.create_sandbox(
            image="vercel/sandbox/node:24", execution_time_limit=20,
            network_policy=sandbox.NetworkPolicy.deny_all(), persistent=False,
            destroy=True, ports=[], env={},
        ))
    except Exception as exc:
        await stack.aclose()
        raise HTTPException(503, "Isolated execution unavailable") from exc

    async def evaluate(source, request):
        if len(canonical_json(request)) > 262144:
            raise HTTPException(413, "Planner read budget exceeded")
        output = BoundedOutput()
        try:
            result = await box.run_command(
                "node", ARGS, kill_after=3, stdout=output, stderr=subprocess.DEVNULL,
                input=canonical_json({"source": source, "request": request}),
            )
        except Exception as exc:
            raise HTTPException(503, "Isolated execution unavailable") from exc
        if result.returncode or not output.tell():
            raise HTTPException(422, "Planner failed or exceeded its budget")
        return json_object(output.getvalue())

    try:
        yield evaluate
    finally:
        try:
            await stack.aclose()
        except Exception as exc:
            raise HTTPException(503, "Isolated execution cleanup failed") from exc
