import { cp, mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

const directory = process.argv[2];
if (!directory) throw new Error("Supply a destination for the test package.");
await mkdir(join(directory, "ui"), { recursive: true });
for (const item of ["void.manifest.json", "schemas"]) {
  await cp(new URL(item, import.meta.url), join(directory, item), { recursive: true });
}
const script = await readFile(new URL("worker.js", import.meta.url), "utf8");
await writeFile(join(directory, "ui/notes.json"), JSON.stringify({
  hostVersion: 1, type: "sandbox-worker", collection: "notes", script,
}));
