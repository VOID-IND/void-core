import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

const { chromium } = await import(process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core");
const web = new URL(process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316");
assert.equal(web.hostname, "127.0.0.1", "Run only against the local marketplace demo.");
const screenshots = process.env.VOID_MARKETPLACE_SCREENSHOTS;
if (screenshots) await mkdir(screenshots, { recursive: true });

const browser = await chromium.launch({ channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome" });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const button = (name) => page.getByRole("button", { name, exact: true });
const link = (name) => page.getByRole("link", { name, exact: true });
const catalog = page.getByRole("region", { name: "Application catalog" });
const reviews = page.getByRole("region", { name: "Marketplace reviews" });

async function switchWorkspace(from, to) {
  await button(`Canvas Lab ${from} (owner)`).click();
  await button(`Canvas Lab ${to} (owner)`).click();
  await button(`Canvas Lab ${to} (owner)`).waitFor();
}

async function screenshot(name) {
  if (screenshots) await page.screenshot({ path: join(screenshots, `${name}.png`), animations: "disabled" });
}

try {
  await page.goto(new URL("/login", web).href);
  await page.getByPlaceholder("developer@example.com").fill("canvas-owner@example.com");
  await page.locator('input[type="password"]').fill("void-local-canvas");
  await button("Sign in").click();
  await button("Canvas Lab A (owner)").waitFor();
  const alerts = button("Dismiss notification prompt");
  if (await alerts.isVisible()) await alerts.click();
  await link("Market").click();
  await catalog.getByText("No apps are available in this workspace.").waitFor();
  await reviews.getByRole("heading", { name: /Example Notes/ }).waitFor();
  assert.equal(await catalog.getByRole("button", { name: "Install" }).count(), 0);

  await switchWorkspace("A", "B");
  await reviews.getByText("No pending submissions.").waitFor();
  await switchWorkspace("B", "A");
  await reviews.getByRole("button", { name: "Review", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Review Example Notes" });
  const source = dialog.getByRole("link", { name: /void-ind\/marketplace-demo-source/ });
  assert.equal(await source.getAttribute("href"),
    "https://github.com/void-ind/marketplace-demo-source/tree/" + "1".repeat(40));
  await dialog.getByText(/projects:read, storage:read, storage:write/).waitFor();
  await dialog.getByText(/^[a-f0-9]{64}$/).waitFor();
  assert.ok(await dialog.getByRole("button", { name: "Reject", exact: true }).isDisabled());
  await screenshot("review-desktop");
  await page.setViewportSize({ width: 375, height: 812 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await screenshot("review-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await dialog.getByLabel("Review note").fill("Commit and permissions reviewed.");
  await dialog.getByRole("button", { name: "Approve", exact: true }).click();
  await reviews.getByText("Example Notes approved.", { exact: true }).waitFor();
  assert.equal(await page.locator("aside").getByRole("link", { name: "Example Notes", exact: true }).count(), 0, "Review must not grant installation consent.");
  await catalog.getByRole("link", { name: /Example Notes/ }).click();
  await catalog.getByRole("button", { name: "Install", exact: true }).click();
  await page.getByRole("dialog", { name: "Install Example Notes" }).getByText("storage:read", { exact: true }).waitFor();
  await button("Approve and install").click();
  await link("Example Notes").click();
  await page.getByRole("button", { name: "New note" }).waitFor();
  await link("Market").click();
  await reviews.getByRole("button", { name: "Approved", exact: true }).click();
  await reviews.getByText("Commit and permissions reviewed.").waitFor();
  await switchWorkspace("A", "B");
  await catalog.getByText("No apps are available in this workspace.").waitFor();
  assert.equal(await page.locator("aside").getByRole("link", { name: "Example Notes", exact: true }).count(), 0);
  console.log("Marketplace Chrome checks passed: separate source, reviewed digest, workspace isolation, approved offer, and explicit installation consent.");
} finally {
  await browser.close();
}
