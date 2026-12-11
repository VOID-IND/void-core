import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

const { chromium } = await import(process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core");
const web = new URL(process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316");
assert.equal(web.hostname, "127.0.0.1", "Run only against the local developer portal demo.");
const packagePath = process.env.VOID_DEVELOPER_PACKAGE;
assert.ok(packagePath, "Set VOID_DEVELOPER_PACKAGE to the fixture path printed by the demo.");
const screenshots = process.env.VOID_DEVELOPER_SCREENSHOTS;
if (screenshots) await mkdir(screenshots, { recursive: true });

const browser = await chromium.launch({ channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome" });
const publisherSession = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const reviewerSession = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const publisher = await publisherSession.newPage();
const reviewer = await reviewerSession.newPage();

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });

async function signIn(page, email, role) {
  await page.goto(new URL("/login", web).href);
  await page.getByPlaceholder("developer@example.com").fill(email);
  await page.locator('input[type="password"]').fill("void-local-canvas");
  await button(page, "Sign in").click();
  await button(page, `Canvas Lab A (${role})`).waitFor();
  const alerts = button(page, "Dismiss notification prompt");
  if (await alerts.isVisible()) await alerts.click();
}

async function shot(page, name) {
  if (screenshots) await page.screenshot({ path: join(screenshots, `${name}.png`), animations: "disabled" });
}

try {
  await signIn(publisher, "marketplace-publisher@example.com", "member");
  assert.equal(await link(publisher, "Apps").count(), 0, "The member is not a marketplace reviewer.");
  await link(publisher, "Developer portal").click();
  await publisher.getByLabel("Publisher name").fill("ORBIT");
  await publisher.getByLabel("Publisher slug").fill("orbit");
  await publisher.getByLabel("App namespace").fill("orbit");
  await button(publisher, "Create publisher").click();
  await publisher.getByLabel("App ID", { exact: true }).fill("orbit.canvas");
  await publisher.getByLabel("GitHub repository", { exact: true }).fill("void-ind/marketplace-demo-source");
  await button(publisher, "Link repository").click();
  await publisher.getByRole("region", { name: "GitHub repositories" })
    .getByRole("link", { name: "void-ind/marketplace-demo-source" }).waitFor();

  await publisher.getByLabel("Commit SHA").fill("1".repeat(40));
  await publisher.getByLabel("Release package").setInputFiles(packagePath);
  await button(publisher, "Submit for review").click();
  const history = publisher.getByRole("region", { name: "Release history" });
  await history.getByText("Pending review", { exact: true }).waitFor();
  await shot(publisher, "portal-desktop");
  await publisher.setViewportSize({ width: 375, height: 812 });
  await button(publisher, "Toggle sidebar").click();
  await publisher.waitForFunction(() => document.querySelector("aside")?.getBoundingClientRect().right <= 0);
  assert.ok(await publisher.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await shot(publisher, "portal-mobile");
  await publisher.setViewportSize({ width: 1440, height: 900 });

  await signIn(reviewer, "canvas-owner@example.com", "owner");
  await link(reviewer, "Apps").click();
  const reviews = reviewer.getByRole("region", { name: "Marketplace reviews" });
  await reviews.getByRole("button", { name: "Review", exact: true }).click();
  const dialog = reviewer.getByRole("dialog", { name: "Review ORBIT Canvas" });
  await dialog.getByLabel("Review note").fill("Pinned source and artifact reviewed.");
  await dialog.getByRole("button", { name: "Approve", exact: true }).click();
  await reviews.getByText("ORBIT Canvas approved.", { exact: true }).waitFor();
  assert.equal(await link(reviewer, "ORBIT Canvas").count(), 0, "Review never grants installation consent.");

  await button(publisher, "Refresh status").click();
  await history.getByText("Approved", { exact: true }).waitFor();
  await history.getByText("Pinned source and artifact reviewed.", { exact: true }).waitFor();
  await publisher.reload();
  await history.getByText("Approved", { exact: true }).waitFor();
  console.log("Developer portal Chrome checks passed: onboarding, GitHub link, package upload, independent review, and persisted status.");
} finally {
  await browser.close();
}
