import assert from "node:assert/strict";

const { chromium } = await import(
  process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core"
);
const base = new URL(process.env.VOID_WEB_URL ?? "http://127.0.0.1:3137");
assert(["127.0.0.1", "localhost"].includes(base.hostname));
const browser = await chromium.launch({ channel: "chrome" });
try {
  for (const width of [1440, 390, 320]) {
    const page = await browser.newPage({
      viewport: { width, height: 840 },
      reducedMotion: "reduce",
      serviceWorkers: "block",
    });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => {
      const url = new URL(route.request().url());
      if (url.origin === base.origin && !url.pathname.startsWith("/api/"))
        return route.continue();
      const data = url.pathname.endsWith("/auth/me")
        ? { id: "person", display_name: "Alex", is_email_verified: true }
        : url.pathname.endsWith("/workspaces")
          ? [{ id: "sample", name: "Atlas Studio", my_role: "owner" }]
          : url.pathname.endsWith("/modules")
            ? { items: [] }
            : [];
      return route.fulfill({
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-headers": "*",
        },
        json: { success: true, data },
      });
    });
    const visit = async (path) => {
      await page.goto(new URL(path, base).href);
      await page.locator("h1").first().waitFor();
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth > innerWidth,
        ),
        false,
        path,
      );
    };
    const button = (name) => page.getByRole("button", { name, exact: true });
    await visit("/");
    await page.locator(".sculpture img").evaluate((img) => img.decode());
    await page.getByText("Try the dashboard", { exact: true }).click();
    const task = page.locator(".vp-task").first();
    await task.click();
    await page.locator(".vp-task[aria-pressed=true]").first().waitFor();
    assert.equal(await task.getAttribute("aria-pressed"), "true");
    await button("Wireframes").click();
    await page
      .locator(".sample-graph")
      .getByText(/whiteboard/)
      .waitFor();
    assert.ok(
      await page
        .locator(".sample-plane button svg")
        .first()
        .evaluate((icon) => icon.getBoundingClientRect().width <= 16),
    );
    await visit("/features");
    await button("Developers").click();
    await page.getByLabel("Search features").fill("SDK");
    await page.locator("dt").getByText("Public SDK").waitFor();
    assert.equal(await page.locator("dt").count(), 1);
    await visit("/docs");
    await page.getByLabel("Search documentation").fill("tabs");
    await page.locator('.vp-search-results a[href="/docs/human/tabs"]').click();
    await page
      .getByRole("heading", { name: "Dashboard tabs", exact: true })
      .waitFor();
    await visit("/login");
    await page.getByLabel("Email address").fill("preview@example.com");
    await visit("/dashboard");
    if (width < 768) await button("Toggle sidebar").click();
    await page
      .locator('#workspace-sidebar a[href="/dashboard/projects"]')
      .click({ modifiers: ["ControlOrMeta"] });
    const selected = page.getByRole("tab", {
      name: "Projects",
      selected: true,
    });
    await selected.waitFor();
    await button("Close Projects").click();
    await button("Recently closed tabs").click();
    await button("Reopen last").click();
    await selected.waitFor();
    await page.waitForFunction(
      () =>
        JSON.parse(
          sessionStorage.getItem("void_dashboard_tabs_v1_sample") || "{}",
        ).tabs?.length === 2,
    );
    await page.reload();
    await page.locator(".workspace-tab").nth(1).waitFor();
    await selected.waitFor();
    assert.equal(await page.locator(".workspace-tab").count(), 2);
    assert.deepEqual(errors, []);
    console.log("Interaction checks passed at", width);
    await page.close();
  }
} finally {
  await browser.close();
}
