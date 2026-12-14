// Run once against a fresh Lattice demo with both sibling app checkouts.
import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core"
);
const web = process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316";
assert.match(web, /^http:\/\/127\.0\.0\.1:\d+$/);
const browser = await chromium.launch({
  channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome",
});
const [author, reader] = await Promise.all([
  browser.newPage(),
  browser.newPage(),
]);
const btn = (p, name) => p.getByRole("button", { name, exact: true });
const link = (p, name) => p.getByRole("link", { name, exact: true });
async function login(p) {
  p.setDefaultTimeout(14000);
  await p.goto(web + "/login");
  await p
    .getByPlaceholder("developer@example.com")
    .fill("canvas-owner@example.com");
  await p.locator('input[type="password"]').fill("void-local-canvas");
  await btn(p, "Sign in").click();
  await btn(p, "Canvas Lab A (owner)").waitFor();
  const prompt = btn(p, "Dismiss notification prompt");
  if (await prompt.isVisible()) await prompt.click();
}
async function install(name) {
  await link(author, "Market").click();
  await author
    .getByRole("region", { name: "Application catalog" })
    .getByRole("link", { name: new RegExp(name) })
    .click();
  await btn(author, "Install").click();
  await author
    .getByRole("dialog")
    .getByText("lattice:read", { exact: true })
    .waitFor();
  await btn(author, "Approve and install").click();
  await author.getByText(name + " installed.", { exact: true }).waitFor();
}
async function create(title) {
  await btn(author, "New note").first().click();
  await author.getByLabel("Title", { exact: true }).fill(title);
  await author.getByLabel("Note", { exact: true }).fill("Private note body");
  const start = Date.now();
  await btn(author, "Save note").click();
  await reader
    .locator(".lt-title")
    .getByText(title, { exact: true })
    .waitFor({ timeout: 4500 });
  console.log("Second browser received", title, Date.now() - start, "ms");
  assert.equal(await reader.getByText("Private note body").count(), 0);
}
try {
  await Promise.all([login(author), login(reader)]);
  await link(reader, "Lattice").click();
  await reader.getByText(/elements · Live/).waitFor();
  const project = await reader
    .locator('article:has([title="Atlas"])')
    .getAttribute("data-element");
  await install("ORBIT Snippets");
  await link(author, "ORBIT Snippets").click();
  await create("Release checklist");
  await btn(author, "Lattice links").click();
  await author.locator("summary").filter({ hasText: "Lattice" }).click();
  await author
    .getByLabel("Destination", { exact: true })
    .selectOption({ label: "Atlas" });
  await btn(author, "Connect").click();
  await author.getByText("Reference saved.").waitFor();
  await btn(reader, "Release checklist").click();
  await reader
    .getByText("Outgoing · references project")
    .waitFor({ timeout: 4500 });
  await install("ORBIT Repository");
  await link(author, "Repositories").click();
  const frame = author.frameLocator('iframe[title="Repositories extension"]');
  await btn(frame, "Add repository").click();
  await frame
    .getByLabel("GitHub owner/repository")
    .fill("void-ind/isolated-catalogue");
  await btn(frame, "Save reference").click();
  await frame
    .getByText("void-ind/isolated-catalogue", { exact: true })
    .waitFor();
  await author.goto(web + "/dashboard/projects/" + project);
  await btn(
    author.getByRole("region", { name: "Project apps" }),
    "Repositories",
  ).click();
  await create("void-ind/example-platform");
  assert.equal(
    await reader.getByText("void-ind/isolated-catalogue").count(),
    0,
  );
  await btn(reader, "List view").press("Enter");
  await btn(reader, "void-ind/example-platform").press("Enter");
  const inspector = reader.getByRole("complementary", {
    name: "Relationship inspector",
  });
  assert.ok(await inspector.evaluate((el) => el === document.activeElement));
  await inspector.getByText("Outgoing · hosted in").waitFor();
  await reader.keyboard.press("Escape");
  assert.ok(
    await btn(reader, "void-ind/example-platform").evaluate(
      (el) => el === document.activeElement,
    ),
  );
  await link(author, "All Apps").click();
  const app = author.getByRole("listitem").filter({
    has: author.getByRole("heading", { name: "ORBIT Snippets", exact: true }),
  });
  await btn(app, "Disable").click();
  await btn(reader, "Release checklist").waitFor({
    state: "detached",
    timeout: 4500,
  });
  await btn(app, "Enable").click();
  await btn(reader, "Release checklist").waitFor({ timeout: 4500 });
  console.log("Live disable and re-enable passed.");
  for (const width of [375, 768, 1440]) {
    await reader.setViewportSize({ width, height: 900 });
    assert.ok(
      await reader.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await link(reader, "Open record ↗").click();
  await reader
    .getByRole("article", { name: "void-ind/example-platform" })
    .waitFor();
  await reader.locator("article:focus").filter({hasText:"void-ind/example-platform"}).waitFor({timeout:3000});
  console.log(
    "Sandbox exclusion, keyboard inspector, responsive list and project record deep link passed.",
  );
  if (process.env.VOID_LATTICE_SCALE === "1") {
    await btn(reader, "Canvas Lab A (owner)").click();
    await btn(reader, "Canvas Lab B (owner)").click();
    await btn(reader, "Canvas Lab B (owner)").waitFor();
    const start = Date.now();
    await link(reader, "Lattice").click();
    await btn(reader, "Next page").waitFor();
    const titles = reader.locator(".lt-title");
    assert.equal(await titles.count(), 160);
    console.log("First 160 visible after navigation ms", Date.now() - start);
    const original = await titles.allTextContents();
    for (const action of ["Group connected", "Fit graph", "Next page"]) {
      const at = Date.now();
      await btn(reader, action).click();
      if (action === "Next page") await btn(reader, "Previous page").waitFor();
      await reader.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() =>
              requestAnimationFrame(() => resolve(true)),
            ),
          ),
      );
      console.log(action, "ms including two frames", Date.now() - at);
    }
    assert.equal(await titles.count(), 160);
    assert.ok(
      (await titles.allTextContents()).every(
        (title) => !original.includes(title),
      ),
    );
    console.log(
      "Tab JS heap MiB",
      await reader.evaluate(() =>
        Math.round(performance.memory.usedJSHeapSize / 1048576),
      ),
    );
    const search = reader.getByRole("searchbox", { name: "Search elements" });
    await search.fill("Field study 09999");
    await search.press("Enter");
    await btn(reader, "Field study 09999").waitFor();
    assert.equal(await titles.count(), 1);
    console.log("Large workspace navigation and remote search passed.");
  }
} catch (e) {
  console.log(
    (await author.locator("body").innerText()).slice(-480),
    (await reader.locator("body").innerText()).slice(-420),
  );
  throw e;
} finally {
  await browser.close();
}
