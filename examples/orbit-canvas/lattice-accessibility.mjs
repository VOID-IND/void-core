// Run against the isolated Canvas Lab A demo with axe-core and Playwright available.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { chromium } = await import(
  process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core"
);
const web = process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316";
assert.match(web, /^http:\/\/127\.0\.0\.1:\d+$/);
const browser = await chromium.launch({
  channel: process.env.VOID_CANVAS_BROWSER_CHANNEL ?? "chrome",
});
const page = await browser.newPage({ reducedMotion: "reduce" });
page.setDefaultTimeout(15000);
const btn = (name) => page.getByRole("button", { name, exact: true });
const violations = [];
async function audit(state) {
  const results = await page.evaluate(async () => {
    const report = await window.axe.run(".lattice", {
      runOnly: {
        type: "tag",
        values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
      },
    });
    return {
      passed: report.passes.length,
      manual: report.incomplete.map((item) => [
        item.id,
        item.nodes.map((node) => node.target).slice(0, 10),
        item.nodes[0].failureSummary,
      ]),
      issues: report.violations.map(({ id, nodes }) => [
        id,
        nodes.length,
        nodes[0].target,
        nodes[0].failureSummary,
      ]),
    };
  });
  console.log(state, JSON.stringify(results));
  violations.push(...results.issues);
}
try {
  await page.goto(web + "/login");
  await page
    .getByPlaceholder("developer@example.com")
    .fill("canvas-owner@example.com");
  await page.locator('input[type="password"]').fill("void-local-canvas");
  await btn("Sign in").click();
  await btn("Canvas Lab A (owner)").waitFor();
  if (await btn("Dismiss notification prompt").isVisible())
    await btn("Dismiss notification prompt").click();
  await page.getByRole("link", { name: "Lattice", exact: true }).click();
  await page.getByRole("region", { name: "Workspace graph" }).waitFor();
  await page.addScriptTag({
    path:
      process.env.VOID_AXE_PATH ??
      createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
  });
  await audit("graph");
  const cdp = await page.context().newCDPSession(page);
  const { nodes } = await cdp.send("Accessibility.getFullAXTree");
  const accessible = (role, name) =>
    nodes.find(
      (n) => !n.ignored && n.role?.value === role && n.name?.value === name,
    );
  assert.ok(accessible("region", "Workspace graph"));
  assert.ok(accessible("complementary", "Relationship inspector"));
  assert.ok(
    accessible("button", "research project")?.description?.value.includes(
      "Field observations",
    ),
  );
  assert.ok(accessible("searchbox", "Search elements"));
  console.log(
    "Chrome accessibility tree includes graph, inspector, source context and search",
  );
  await cdp.detach();
  for (const name of ["Zoom out", "Zoom in"]) {
    const contrast = await btn(name).evaluate((el) => {
      function light(rgb) {
        const [r, g, b] = rgb
          .match(/\d+/g)
          .map(Number)
          .map((v) => v / 255)
          .map((v) =>
            v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4,
          );
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      }
      const style = getComputedStyle(el);
      return (
        (light(style.color) + 0.05) / (light(style.backgroundColor) + 0.05)
      );
    });
    assert.ok(contrast >= 3);
    console.log(name, "icon contrast", contrast.toFixed(1));
  }
  await btn("Zoom out").press("Enter");
  await btn("Zoom in").press("Enter");
  const inspector = page.getByRole("complementary", {
    name: "Relationship inspector",
  });
  const port = btn("research project");
  await port.focus();
  await page.keyboard.press("Enter");
  assert.ok(await inspector.evaluate((el) => document.activeElement === el));
  await page.getByLabel("Destination", { exact: true }).waitFor();
  await audit("wire");
  await page.keyboard.press("Escape");
  assert.ok(await port.evaluate((el) => document.activeElement === el));
  await page.keyboard.press("Enter");
  await btn("Cancel").press("Enter");
  assert.ok(await port.evaluate((el) => document.activeElement === el));
  await btn("List view").press("Enter");
  await btn("Field observations").press("Enter");
  await page
    .locator("summary")
    .filter({ hasText: "Trace across pages" })
    .press("Enter");
  await page.locator("summary").filter({ hasText: "My views" }).press("Enter");
  await page.getByLabel("View name").waitFor();
  await audit("list and dialogs");
  for (const width of [320, 375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "overflow at " + width,
    );
    if (width === 320) await audit("narrow");
  }
  await page.emulateMedia({ forcedColors: "active" });
  await btn("List view").press("Enter");
  await page.keyboard.press("Tab");
  assert.ok(
    await btn("Skip to inspector").evaluate(
      (el) =>
        el === document.activeElement &&
        getComputedStyle(el).clipPath === "none",
    ),
  );
  await page.keyboard.press("Enter");
  assert.ok(await inspector.evaluate((el) => el === document.activeElement));
  await page.keyboard.press("Escape");
  assert.ok(
    await btn("Skip to inspector").evaluate(
      (el) => el === document.activeElement,
    ),
  );
  console.log("Forced colors keyboard and reflow checks passed");
  assert.equal(violations.length, 0);
} finally {
  await browser.close();
}
