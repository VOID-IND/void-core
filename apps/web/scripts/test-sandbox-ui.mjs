import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

const { chromium } = await import(process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core");
const web = new URL(process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316");
assert.equal(web.hostname, "127.0.0.1", "Run only against the local demo.");
const screenshots = process.env.VOID_SANDBOX_SCREENSHOTS;
if (screenshots) await mkdir(screenshots, { recursive: true });

const browser = await chromium.launch({ channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
const app = page.getByRole("link", { name: "Sandbox Notes", exact: true });
const iframe = page.locator('iframe[title="Sandbox Notes extension"]');
const content = iframe.contentFrame();
const card = (tab) => tab.getByRole("listitem").filter({ has: tab.getByRole("heading", { name: "Sandbox Notes" }) });

async function install() {
  await page.getByRole("link", { name: "Market", exact: true }).click();
  assert.equal(await app.count(), 0);
  await card(page).getByRole("link", { name: /Sandbox Notes/ }).click();
  await page.getByRole("button", { name: "Install", exact: true }).click();
  const consent = page.getByRole("dialog", { name: "Install Sandbox Notes" });
  await consent.getByText("storage:read", { exact: true }).waitFor();
  await consent.getByText("storage:write", { exact: true }).waitFor();
  await consent.getByRole("button", { name: "Approve and install" }).click();
  await app.click();
  await content.getByRole("textbox", { name: "Note", exact: true }).waitFor();
}

async function switchWorkspace(from, to) {
  await page.getByRole("button", { name: `Canvas Lab ${from} (owner)`, exact: true }).click();
  await page.getByRole("button", { name: `Canvas Lab ${to} (owner)`, exact: true }).click();
}

async function save(note) {
  await content.getByRole("textbox", { name: "Note", exact: true }).fill(note);
  await content.getByRole("button", { name: "Save note", exact: true }).click();
  await content.getByText(note, { exact: true }).waitFor();
}

async function screenshot(name) {
  if (screenshots) await page.screenshot({ path: join(screenshots, `${name}.png`), animations: "disabled" });
}

try {
  await page.goto(new URL("/login", web).href);
  await page.getByPlaceholder("developer@example.com").fill("canvas-owner@example.com");
  await page.locator('input[type="password"]').fill("void-local-canvas");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "Canvas Lab A (owner)", exact: true }).waitFor();
  const alerts = page.getByRole("button", { name: "Dismiss notification prompt" });
  if (await alerts.isVisible()) await alerts.click();
  await install();
  assert.equal(await iframe.getAttribute("sandbox"), "allow-scripts");
  assert.equal(await iframe.evaluate((element) => element.contentDocument), null, "Opaque origin must deny DOM access.");
  await content.getByRole("button", { name: "Check browser isolation" }).click();
  await content.getByText("No DOM access · connect-src blocked the network", { exact: true }).waitFor();
  await save("<b>Workspace A note</b>");
  assert.equal(await content.locator("b").count(), 0, "Extension strings are rendered as text.");
  await screenshot("sandbox-desktop");
  await page.reload();
  await content.getByText("<b>Workspace A note</b>", { exact: true }).waitFor();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "Toggle sidebar" }).click();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await screenshot("sandbox-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Toggle sidebar" }).click();

  await switchWorkspace("A", "B");
  await install();
  assert.equal(await content.getByText("<b>Workspace A note</b>", { exact: true }).count(), 0);
  await save("Workspace B note");
  await switchWorkspace("B", "A");
  await app.click();
  await content.getByText("<b>Workspace A note</b>", { exact: true }).waitFor();
  assert.equal(await content.getByText("Workspace B note", { exact: true }).count(), 0);

  const secondTab = await context.newPage();
  await secondTab.goto(new URL("/dashboard/apps", web).href);
  await secondTab.getByRole("button", { name: "Canvas Lab A (owner)", exact: true }).waitFor();
  await card(secondTab).getByRole("button", { name: "Uninstall", exact: true }).click();
  await secondTab.getByRole("button", { name: "Uninstall app", exact: true }).click();
  await secondTab.getByText("Sandbox Notes uninstalled.", { exact: true }).waitFor();
  await page.bringToFront();
  await iframe.waitFor({ state: "detached", timeout: 15000 });
  await app.waitFor({ state: "detached" });
  await switchWorkspace("A", "B");
  await app.click();
  await content.getByText("Workspace B note", { exact: true }).waitFor();
  console.log("Sandbox Chrome checks passed: consent, opaque origin, worker CSP, safe rendering, scoped storage and open-frame revocation.");
} finally {
  await browser.close();
}
