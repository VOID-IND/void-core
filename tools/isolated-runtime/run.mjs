// Single invocation, no guest imports or host callbacks. Only JSON crosses the WASM boundary.
import { getQuickJS, shouldInterruptAfterDeadline } from "quickjs-emscripten";
import { readFileSync } from "node:fs";

const {source, request} = JSON.parse(readFileSync(0, "utf8"));
const vm = (await getQuickJS()).newContext();
vm.runtime.setMemoryLimit(32 * 1024 * 1024);
vm.runtime.setMaxStackSize(512 * 1024);
vm.runtime.setInterruptHandler(shouldInterruptAfterDeadline(Date.now() + 600));
try {
  const result = vm.evalCode(source + "\n;JSON.stringify(VoidPlanner.plan(JSON.parse(" +
    JSON.stringify(JSON.stringify(request)) + ")))", "planner.js", {type:"global"});
  if (result.error) {
    result.error.dispose();
    process.exitCode = 1;
  } else {
    try {
      if (vm.typeof(result.value) !== "string") throw Error("Invalid result");
      const text = vm.getString(result.value);
      if (Buffer.byteLength(text) > 262144) throw Error("Excess output");
      process.stdout.write(text);
    } finally { result.value.dispose(); }
  }
} finally { vm.dispose(); }
