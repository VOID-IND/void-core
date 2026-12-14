// Screen reader simulations on the running local UI. Never use hosted credentials.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { chromium } = await import(
  process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core"
);
const { build } = await import(process.env.VOID_ESBUILD_MODULE ?? "esbuild");
const web = process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316";
assert.match(web, /^http:\/\/127\.0\.0\.1:\d+$/);
const entry =
  process.env.VOID_SCREEN_READER_MODULE ??
  createRequire(import.meta.url).resolve("@guidepup/virtual-screen-reader");
const bundle = await build({
  entryPoints: [entry],
  bundle: true,
  platform: "browser",
  globalName: "guidepup",
  write: false,
  define: { "process.env.NODE_ENV": '"production"' },
});
const browser = await chromium.launch({
  channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome",
});
const page = await browser.newPage();
const button = (name) => page.getByRole("button", { name, exact: true });
page.setDefaultTimeout(15000);
async function read(selector) {
  return page.locator(selector).evaluate(async (container) => {
    const reader = window.guidepup.virtual;
    await reader.start({ container });
    try {
      for (let i = 0; i < 250; i++) {
        const phrase = await reader.lastSpokenPhrase();
        if (/^end of (document|complementary|region)(,|$)/.test(phrase)) break;
        await reader.next();
      }
      return [...(await reader.spokenPhraseLog())];
    } finally {
      await reader.stop();
    }
  });
}
try {
  await page.goto(web + "/login");
  await page
    .getByPlaceholder("developer@example.com")
    .fill("canvas-owner@example.com");
  await page.locator("input[type=password]").fill("void-local-canvas");
  await button("Sign in").click();
  await button("Canvas Lab A (owner)").waitFor();
  if (await button("Dismiss notification prompt").isVisible())
    await button("Dismiss notification prompt").click();
  await page.getByRole("link", { name: "Lattice", exact: true }).click();
  await button("List view").waitFor();
  await page.addScriptTag({ content: bundle.outputFiles[0].text });
  const header = await read(".lattice header");
  const graph = await read(".lt-viewport");
  assert.ok(header.some((line) => line.includes("Search elements")));
  assert.ok(graph.some((line) => line.includes("From Field observations")));
  assert.ok(![...header, ...graph].includes("graphics-document"));
  await button("List view").press("Enter");
  await button("Field observations").press("Enter");
  const list = await read(".lt-viewport");
  const inspector = await read(".lattice aside");
  assert.ok(list.some((line) => line.includes("Element list")));
  assert.ok(inspector.some((line) => line.includes("Outgoing")));
  assert.ok(inspector.some((line) => line.includes("research project")));
  assert.ok(
    !inspector.some((line) =>
      /[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-/i.test(line),
    ),
  );
  console.log("Virtual reader passed graph, list, inspector and path labels.");
} finally {
  await browser.close();
}
