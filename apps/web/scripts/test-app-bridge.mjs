// Fails when Core's vendored app bridge drifts from @void-platform/sdk/host.
// Run: node apps/web/scripts/test-app-bridge.mjs [path-to-void-sdk]
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const core = readFileSync(join(here, "../src/components/extensions/app-bridge.ts"), "utf8");
const sdkRoot = resolve(process.argv[2] ?? join(here, "../../../../void-sdk"));
const hostPath = join(sdkRoot, "packages/sdk/src/host.ts");
const protocolPath = join(sdkRoot, "packages/sdk/src/protocol.ts");
const cliDevPath = join(sdkRoot, "packages/cli/src/dev.ts");
if (!existsSync(hostPath)) {
  console.log(`skip: no void-sdk checkout at ${sdkRoot}`);
  process.exit(0);
}
const sdkHost = readFileSync(hostPath, "utf8");
const sdkProtocol = readFileSync(protocolPath, "utf8");
const cliDev = readFileSync(cliDevPath, "utf8");

const between = (text, start, end) => {
  const a = text.indexOf(start);
  const b = text.indexOf(end, a + start.length);
  if (a < 0 || b < 0) throw new Error(`Marker not found: ${start}`);
  return text.slice(a + start.length, b);
};
const failures = [];
const same = (label, a, b) => { if (a.trim() !== b.trim()) failures.push(label); };

same("THEME_CSS", between(core, "export const THEME_CSS = `", "`"), between(sdkHost, "export const THEME_CSS = `", "`"));
same("PROTOCOL_VERSION", core.match(/PROTOCOL_VERSION = (\d+)/)[1], sdkProtocol.match(/PROTOCOL_VERSION = (\d+)/)[1]);
const directives = (text) => [...between(text, "return [", "].join").matchAll(/"([^"]+)"|`([^`]+)`/g)].map((m) => m[1] ?? m[2]);
same("frame CSP", directives(core).join("; "), directives(between(cliDev, "export function frameCsp", "\n}\n")).join("; "));
const methods = (text) => between(text, "new Set<string>([", "])").replace(/\s+/g, "");
same("bridge methods", methods(core), methods(sdkHost));
const limits = (text) => text.match(/LIMITS: HostLimits = (\{[^}]+\})/)[1].replace(/\s+/g, "");
same("host limits", limits(core), limits(sdkProtocol));

if (failures.length) {
  console.error(`App bridge drift: ${failures.join(", ")}. Update apps/web/src/components/extensions/app-bridge.ts.`);
  process.exit(1);
}
console.log("app bridge matches @void-platform/sdk");
