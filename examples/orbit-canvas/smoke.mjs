import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cp, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = await import(process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core");
const web = process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316";
const api = process.env.VOID_CANVAS_API_URL ?? "http://127.0.0.1:8316";
for (const value of [web, api]) {
  const url = new URL(value);
  assert.ok(url.protocol === "http:" && url.hostname === "127.0.0.1", "Run against the loopback demo.");
}
const screenshots = process.env.VOID_CANVAS_SCREENSHOTS;
const intelligence = process.env.VOID_CANVAS_INTELLIGENCE_DEMO === "1";
if (screenshots) await mkdir(screenshots, { recursive: true });

const browser = await chromium.launch({
  channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome",
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(30000);
const button = (name) => page.getByRole("button", { name, exact: true });
const link = (name) => page.getByRole("link", { name, exact: true });
const item = (title) => page.getByRole("button", { name: `Open ${title}`, exact: true });
const boardLink = page.locator("aside").getByRole("link", { name: "ORBIT Canvas", exact: true });
const drawing = page.getByRole("img", { name: "Whiteboard drawing" });
const shot = async (name) => {
  if (screenshots) await page.screenshot({ path: join(screenshots, `${name}.png`), animations: "disabled" });
};

async function install(capturePermissions = false, version = "0.3.0") {
  await link("Market").click();
  const search = page.getByRole("searchbox", { name: "Search apps" });
  await search.fill("unmatched app");
  await page.getByText("No apps match your search.").waitFor();
  await search.fill("Orbit Canvas");
  if (capturePermissions) {
    await shot("market-desktop");
    await page.setViewportSize({ width: 375, height: 812 });
    await button("Toggle sidebar").click();
    await page.getByRole("region", { name: "Application catalog" }).getByRole("link", { name: /ORBIT Canvas/ }).click({ trial: true });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot("market-mobile");
    await page.setViewportSize({ width: 1440, height: 900 });
    await button("Toggle sidebar").click();
  }
  await page.getByRole("region", { name: "Application catalog" }).getByRole("link", { name: /ORBIT Canvas/ }).click();
  await page.getByText(`orbit.canvas · ${version}`, { exact: true }).waitFor();
  await boardLink.waitFor({ state: "detached" });
  await button("Install").click();
  const dialog = page.getByRole("dialog", { name: "Install ORBIT Canvas" });
  await dialog.getByText("projects:read", { exact: true }).waitFor();
  await dialog.getByText("storage:read", { exact: true }).waitFor();
  await dialog.getByText("storage:write", { exact: true }).waitFor();
  await dialog.getByText("intelligence:read", { exact: true }).waitFor();
  if (capturePermissions) {
    await dialog.waitFor();
    await shot("01-permissions");
  }
  await button("Approve and install").click();
  await page.getByText("ORBIT Canvas installed.", { exact: true }).waitFor();
  await boardLink.click();
  await page.getByText("No whiteboards yet.", { exact: true }).waitFor();
}

async function switchWorkspace(from, to) {
  await button(`Canvas Lab ${from} (owner)`).click();
  await page.getByRole("button", { name: `Canvas Lab ${to} (owner)`, exact: true }).click();
  await button(`Canvas Lab ${to} (owner)`).waitFor();
}

async function createBoard(title) {
  await button("New whiteboard").click();
  await page.getByLabel("Whiteboard title").fill(title);
}

async function saveBoard() {
  const sent = page.waitForResponse((response) =>
    response.url().startsWith(`${api}/api/v1/extension-storage/`) && response.url().endsWith("/records") &&
    response.request().method() === "POST");
  await button("Save whiteboard").click();
  const response = await sent;
  assert.equal(response.status(), 201, await response.text());
  await page.getByText("Whiteboard saved.", { exact: true }).waitFor();
  return response;
}

async function coreProjects() {
  await link("Projects").click();
  await page.getByRole("heading", { name: "Projects", exact: true }).waitFor();
  await button("New Project").waitFor();
}

async function offerUpdate(response) {
  const fixture = await mkdtemp(join(tmpdir(), "void-canvas-update-"));
  try {
    for (const entry of ["void.manifest.json", "schemas", "ui"]) {
      await cp(new URL(entry, import.meta.url), join(fixture, entry), { recursive: true });
    }
    const manifestPath = join(fixture, "void.manifest.json");
    const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
    manifest.version = "0.3.1";
    await writeFile(manifestPath, JSON.stringify(manifest));
    const { authorization } = await response.request().allHeaders();
    const workspace = new URL(response.url()).pathname.match(/\/workspaces\/([^/]+)/)?.[1];
    assert(workspace && authorization.startsWith("Bearer "));
    const cli = fileURLToPath(new URL("../../packages/vdk/bin/void-vdk.mjs", import.meta.url));
    execFileSync(process.execPath, [cli, "offer-local", fixture, `${api}/api/v1`, workspace], {
      env: { ...process.env, VOID_ACCESS_TOKEN: authorization.slice("Bearer ".length) },
    });
  } finally {
    await rm(fixture, { recursive: true, force: true });
  }
}

async function askIntelligence() {
  await page.goto(`${web}/dashboard/ai`);
  const composer = page.getByPlaceholder(/Ask Void about/);
  await composer.waitFor();
  const gate = page.getByPlaceholder("Enter Void Agent password...");
  if (await gate.isVisible()) {
    await gate.fill("void-local-intelligence");
    await button("Unlock Void Agent").click();
    await button("Continue").click();
  }
  await composer.fill("What does the Extension API whiteboard say?");
  const sent = page.waitForResponse((response) => response.url().includes("/api/v1/ai/chat?"));
  await composer.press("Enter");
  const response = await sent;
  assert.equal(response.status(), 200, await response.text());
  return (await response.json()).data;
}

try {
  await page.goto(`${web}/login`);
  await page.getByPlaceholder("developer@example.com").fill("canvas-owner@example.com");
  await page.locator('input[type="password"]').fill("void-local-canvas");
  await button("Sign in").click();
  await button("Canvas Lab A (owner)").waitFor();
  const alerts = button("Dismiss notification prompt");
  if (await alerts.isVisible()) await alerts.click();
  if (process.env.VOID_LATTICE_DEMO === "1") {
    await install();
    await createBoard("Atlas map");
    await button("Rectangle").click();
    await button("Place at center").click();
    await saveBoard();
    await page.locator("summary").filter({hasText:"Lattice"}).click();
    await page.getByLabel("Reference type").selectOption("research");
    await page.getByLabel("Destination",{exact:true}).selectOption({label:"Field observations"});
    await button("Connect").click();
    await page.getByText("Reference saved.").waitFor();
    await link("Lattice").click();
    await button("Fit graph").click();
    await button("research project").dragTo(button("Beacon"));
    await page.getByText("Destination · Beacon").waitFor();
    await button("Reconnect").click();
    await page.getByText("Relationship saved.").waitFor();
    await button("Undo research project").click();
    await page.getByText("Relationship restored.").waitFor();
    await button("research project").dragTo(button("Beacon"));
    await page.getByText("Destination · Beacon").waitFor();
    await button("Reconnect").click();
    await page.getByText("Relationship saved.").waitFor();
    await page.reload();
    await button("research project").click();
    await page.getByText("Current · Beacon").waitFor();
    await page.getByLabel("Destination",{exact:true}).selectOption({label:"Atlas"});
    await button("Reconnect").click();
    await page.getByText("Relationship saved.").waitFor();
    await page.locator(".lt-viewport").getByText("Atlas map",{exact:true}).click();
    await page.getByText("Trace across pages").click();
    await page.locator("details[open]").getByLabel("Destination",{exact:true}).selectOption({label:"Atlas"});
    await page.getByLabel("Path across pages").getByText("Field observations").waitFor();
    const atlas=page.locator(".lt-viewport").getByText("Atlas",{exact:true});
    const x=async()=> (await atlas.boundingBox()).x;
    const before=await x();
    await atlas.press("Shift+ArrowRight");
    await page.getByText("My views",{exact:true}).click();
    await page.getByLabel("View name").fill("Delivery");
    await button("Save named view").click();
    await page.getByText("View saved.",{exact:true}).waitFor();
    assert.ok(await x()>before);
    await page.reload();
    await page.getByText("My views",{exact:true}).click();
    await button("Delivery").click();
    await page.waitForFunction(x=>document.querySelector('[title="Atlas"].lt-title')?.getBoundingClientRect().x>x,before);
    if (intelligence) {
      await page.goto(web+"/dashboard/ai");
      await page.getByPlaceholder("Enter Void Agent password...").fill("void-local-intelligence");
      await button("Unlock Void Agent").click();
      await button("Continue").click();
      await page.getByTitle("Scope to Project").selectOption({label:"Atlas"});
      await page.getByRole("checkbox",{name:"Lattice"}).check();
      const composer=page.getByPlaceholder(/Ask Void about/);
      await composer.fill("What is linked to Atlas?");
      await composer.press("Enter");
      await page.locator('a[href*="lattice?focus="]').first().click();
      await page.getByText("All elements",{exact:true}).waitFor();
    }
    console.log("Lattice browser flow passed.");
  } else {
  await install(true);
  await createBoard("Workspace A architecture");
  const toolbar = page.getByRole("group", { name: "Drawing tools" });
  assert.equal(await toolbar.evaluate((element) => getComputedStyle(element).display), "flex", "Tailwind styles are loaded");
  for (const [index, name] of ["Rectangle", "Ellipse", "Line", "Arrow"].entries()) {
    await button(name).click();
    await drawing.scrollIntoViewIfNeeded();
    const bounds = await drawing.boundingBox();
    assert.ok(bounds);
    const x = bounds.x + bounds.width * (0.12 + index * 0.20);
    const y = bounds.y + bounds.height * 0.22;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + bounds.width * 0.10, y + bounds.height * 0.12, { steps: 4 });
    await page.mouse.up();
    await drawing.locator(`[data-element-kind="${name.toLowerCase()}"]`).waitFor();
  }
  await button("Text").click();
  await page.getByLabel("Text to place").fill("Extension API");
  await button("Place at center").click();
  const responseA = await saveBoard();
  const recordA = (await responseA.json()).data;
  assert.deepEqual(recordA.data.elements.map((element) => element.kind), ["rectangle", "ellipse", "line", "arrow", "text"]);
  await shot("02-editor-desktop");
  await button("Close whiteboard").click();
  await page.reload();
  await item("Workspace A architecture").click();
  await drawing.getByText("Extension API").waitFor();
  assert.equal(await drawing.locator("[data-element-kind]").count(), 5);
  await page.getByLabel("Whiteboard title").fill("Workspace A architecture revised");
  const replaced = page.waitForResponse((response) =>
    response.url() === `${responseA.url()}/${recordA.id}` && response.request().method() === "PUT");
  await button("Save whiteboard").click();
  assert.equal((await replaced).status(), 200);
  await page.getByText("Whiteboard saved.", { exact: true }).waitFor();
  await page.setViewportSize({ width: 375, height: 812 });
  await button("Toggle sidebar").click();
  await drawing.waitFor();
  const mobileBounds = await drawing.boundingBox();
  assert.ok(mobileBounds && mobileBounds.x + mobileBounds.width <= 376, "Whiteboard stays in the mobile viewport");
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "No horizontal page overflow");
  await shot("03-editor-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await button("Toggle sidebar").click();

  await switchWorkspace("A", "B");
  await install();
  assert.equal(await item("Workspace A architecture revised").count(), 0);
  await createBoard("Workspace B plan");
  const responseB = await saveBoard();
  const recordB = (await responseB.json()).data;
  assert.equal((await page.request.get(`${responseB.url()}/${recordA.id}`, {
    headers: { Authorization: (await responseB.request().allHeaders()).authorization },
  })).status(), 404, "Workspace B cannot address a Workspace A record by ID");
  await switchWorkspace("B", "A");
  await boardLink.click();
  await item("Workspace A architecture revised").waitFor();
  assert.equal(await item(recordB.data.title).count(), 0);
  await offerUpdate(responseA);
  await link("All Apps").click();
  await button("Review update").click();
  await page.getByRole("dialog", { name: "Update ORBIT Canvas to 0.3.1" }).waitFor();
  await button("Approve and update").click();
  await page.getByText("ORBIT Canvas updated.", { exact: true }).waitFor();
  await boardLink.click();
  await item("Workspace A architecture revised").waitFor();

  let sourceRequest;
  if (intelligence) {
    const answer = await askIntelligence();
    assert.equal(answer.citations[0].record_id, recordA.id);
    const sources = page.getByRole("region", { name: "Application sources" });
    const citation = sources.getByRole("button", { name: "[K1] orbit.canvas", exact: true });
    await citation.focus();
    const opened = page.waitForResponse((response) => response.url().includes("/knowledge/records/"));
    await citation.press("Enter");
    const record = await opened;
    assert.equal(record.status(), 200, await record.text());
    assert.equal((await record.json()).data.record_id, recordA.id);
    sourceRequest = { url: record.url(), headers: await record.request().allHeaders() };
    await sources.getByText("Extension API", { exact: true }).waitFor();
    const savedHistory = await page.evaluate(() => Object.keys(localStorage)
      .filter((key) => key.startsWith("void_ai_chats_")).map((key) => localStorage.getItem(key)).join(""));
    assert.ok(!savedHistory.includes("Workspace A architecture revised") && !savedHistory.includes(recordA.id));
    await button("Toggle chat history").click();
    for (const width of [1440, 768, 375]) {
      await page.setViewportSize({ width, height: 900 });
      if (width === 375) {
        await button("Toggle sidebar").click();
        await page.waitForFunction(() => document.querySelector("aside")?.getBoundingClientRect().right <= 1);
      }
      await citation.click({ trial: true });
      const bounds = await sources.boundingBox();
      assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width + 1, "Source stays inside the viewport");
      if (screenshots) await sources.screenshot({ path: join(screenshots, `intelligence-${width}.png`) });
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await button("Toggle sidebar").click();
  }

  await link("All Apps").click();
  await button("Disable").click();
  await page.getByText("ORBIT Canvas disabled.", { exact: true }).waitFor();
  await boardLink.waitFor({ state: "detached" });
  const authorization = (await responseA.request().allHeaders()).authorization;
  const recordUrl = `${responseA.url()}/${recordA.id}`;
  assert.equal((await page.request.get(recordUrl, { headers: { Authorization: authorization } })).status(), 404);
  if (sourceRequest) {
    const { authorization, "x-void-agent-token": agentToken } = sourceRequest.headers;
    const denied = await page.request.get(sourceRequest.url, {
      headers: { Authorization: authorization, "X-Void-Agent-Token": agentToken },
    });
    assert.equal(denied.status(), 404);
    const answer = await askIntelligence();
    assert.deepEqual(answer.citations, []);
    assert.match(answer.reply, /No matching application records/);
  }
  await coreProjects();
  await button("New Project").click();
  await page.getByPlaceholder("e.g. AntarikXplorer").fill("Core works without Canvas");
  await button("Create Project").click();
  await page.getByText("Core works without Canvas", { exact: true }).waitFor();

  await link("All Apps").click();
  await button("Enable").click();
  await page.getByText("ORBIT Canvas enabled.", { exact: true }).waitFor();
  await boardLink.click();
  await item("Workspace A architecture revised").waitFor();
  await link("All Apps").click();
  await button("Uninstall").click();
  await button("Uninstall app").click();
  await page.getByText("ORBIT Canvas uninstalled.", { exact: true }).waitFor();
  await boardLink.waitFor({ state: "detached" });
  assert.equal((await page.request.get(recordUrl, { headers: { Authorization: authorization } })).status(), 404);
  await coreProjects();
  await page.getByText("Core works without Canvas", { exact: true }).waitFor();
  await install(false, "0.3.1");
  assert.equal(await item("Workspace A architecture revised").count(), 0);
  await switchWorkspace("A", "B");
  await boardLink.click();
  await item("Workspace B plan").waitFor();
  console.log("Browser lifecycle passed: Market search, detail, consent, My Apps, drawing, update, isolation, disable, uninstall, and fresh reinstall.");
  if (intelligence) console.log("Intelligence passed: real Canvas text, keyboard citation, record identity, no saved answer, and revocation.");
  }
} catch (error) {
  console.error(error);
  if (screenshots) await page.screenshot({ path: join(screenshots, "failure.png"), timeout: 3000 }).catch(() => {});
  throw error;
} finally {
  await browser.close();
}
