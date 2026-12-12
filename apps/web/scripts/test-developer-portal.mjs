import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

const { chromium } = await import(process.env.VOID_PLAYWRIGHT_MODULE ?? "playwright-core");
const web = new URL(process.env.VOID_CANVAS_WEB_URL ?? "http://127.0.0.1:3316");
assert.equal(web.hostname, "127.0.0.1", "Run only against the local developer portal demo.");
const packagePath = process.env.VOID_DEVELOPER_PACKAGE;
const build = process.env.VOID_DEVELOPER_TEST_BUILD === "1";
assert.ok(build || packagePath, "Set VOID_DEVELOPER_PACKAGE to the fixture path printed by the demo.");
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
  assert.equal(await link(publisher, "My Apps").count(), 0, "The member is not a marketplace reviewer.");
  await link(publisher, "Developer portal").click();
  await publisher.getByLabel("Publisher name").fill("Examples");
  await publisher.getByLabel("Publisher slug").fill("examples");
  await publisher.getByLabel("App namespace").fill("examples");
  await button(publisher, "Create publisher").click();
  await publisher.getByLabel("App ID", { exact: true }).fill("examples.note-board");
  await publisher.getByLabel("GitHub repository", { exact: true }).fill("void-ind/marketplace-demo-source");
  await button(publisher, "Link repository").click();
  await publisher.getByRole("region", { name: "GitHub repositories" })
    .getByRole("link", { name: "void-ind/marketplace-demo-source" }).waitFor();

  const commit = "1".repeat(40);
  await publisher.getByLabel("Commit SHA").fill(commit);
  let provenance;
  if (build) {
    const [response] = await Promise.all([
      publisher.waitForResponse(response => response.url().endsWith("/builds") && response.request().method() === "POST"),
      button(publisher, "Build and submit").click(),
    ]);
    assert.equal(response.status(), 202, await response.text());
    const { data: queued } = await response.json();
    assert.equal(queued.commit_sha, commit);
    assert.equal(queued.status, "queued");
    const builds = publisher.getByRole("region", { name: "Builds", exact: true });
    await builds.getByText("Submitted for review · Attempt 1", { exact: true }).waitFor();
    const buildsUrl = new URL(response.url().replace(/\/repositories\/[^/]+\/builds$/, ""), web);
    const { workspace_id } = response.request().postDataJSON();
    const authorization = (await response.request().allHeaders()).authorization;
    assert.ok(authorization);
    const headers = { authorization };
    const submissionsUrl = `${buildsUrl.href}/workspaces/${workspace_id}/submissions`;
    const submissions = await publisherSession.request.get(submissionsUrl, { headers });
    assert.equal(submissions.status(), 200);
    const { data: submitted } = await submissions.json();
    assert.equal(submitted.length, 1);
    [provenance] = submitted;
    assert.deepEqual(provenance.build, { tree_sha: "2".repeat(40), runner: "void-vdk-pack-v1" });
    assert.match(provenance.artifact_digest, /^[a-f0-9]{64}$/);

    const missingCommit = "9".repeat(40);
    const request = () => publisherSession.request.post(response.url(), {
      headers, data: { workspace_id, commit_sha: missingCommit },
    });
    const duplicates = await Promise.all([request(), request()]);
    for (const duplicate of duplicates) assert.equal(duplicate.status(), 202, await duplicate.text());
    const [original, replay] = await Promise.all(duplicates.map(item => item.json()));
    assert.equal(original.data.id, replay.data.id);
    await button(builds, "Refresh builds").click();
    await builds.getByText("Build failed · Attempt 1", { exact: true }).waitFor();
    await builds.getByText("GitHub could not provide the configured repository or commit.", { exact: true }).waitFor();
    await button(builds, "Retry build").click();
    await builds.getByText("Build failed · Attempt 2", { exact: true }).waitFor();
    assert.equal(await builds.getByRole("listitem").count(), 2);
    const failed = builds.getByRole("listitem").filter({ hasText: "999999999999" });
    await button(failed, "View logs").click();
    const failedLogs = failed.getByRole("region", { name: "Build logs", exact: true });
    await failedLogs.getByRole("heading", { name: "Attempt 2 logs" }).waitFor();
    await failedLogs.getByText("GitHub could not provide the configured repository or commit.", { exact: true }).waitFor();
    await button(failedLogs, "Previous attempt").click();
    await failedLogs.getByRole("heading", { name: "Attempt 1 logs" }).waitFor();
    await failedLogs.getByText("The worker started this attempt.", { exact: true }).waitFor();
    await button(failed, "Hide logs").click();

    await publisher.getByLabel("Commit SHA").fill("8".repeat(40));
    await button(publisher, "Build and submit").click();
    const slowBuild = builds.getByRole("listitem").filter({ hasText: "888888888888" });
    await slowBuild.getByText("Building · Attempt 1", { exact: true }).waitFor();
    await button(slowBuild, "View logs").click();
    const slowLogs = slowBuild.getByRole("region", { name: "Build logs", exact: true });
    await slowLogs.getByText("Fetching the pinned GitHub commit and declared files.", { exact: true }).waitFor();
    await button(slowBuild, "Cancel build").click();
    await slowBuild.getByText("Cancelled · Attempt 1", { exact: true }).waitFor();
    await slowLogs.getByText("Cancelled by the publisher.", { exact: true }).waitFor();
    const afterCancel = await publisherSession.request.get(submissionsUrl, { headers });
    assert.deepEqual((await afterCancel.json()).data.map(item => item.id), [provenance.id]);
  } else {
    await publisher.getByLabel("Release package").setInputFiles(packagePath);
    await button(publisher, "Submit for review").click();
  }
  const history = publisher.getByRole("region", { name: "Release history" });
  await history.getByText("Pending review", { exact: true }).waitFor();
  if (provenance) await history.getByText(provenance.artifact_digest, { exact: true }).waitFor();
  await shot(publisher, "portal-desktop");
  for (const width of [375, 768]) {
    await publisher.setViewportSize({ width, height: 812 });
    if (await publisher.locator("aside").evaluate(element => element.getBoundingClientRect().right > 0)) {
      await button(publisher, "Toggle sidebar").click();
      await publisher.waitForFunction(() => document.querySelector("aside")?.getBoundingClientRect().right <= 0);
    }
    assert.ok(await publisher.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (build) await publisher.getByRole("region", { name: "Builds", exact: true }).scrollIntoViewIfNeeded();
    await shot(publisher, width === 375 ? "portal-mobile" : "portal-tablet");
  }
  await publisher.setViewportSize({ width: 1440, height: 900 });

  await signIn(reviewer, "canvas-owner@example.com", "owner");
  await link(reviewer, "Market").click();
  const reviews = reviewer.getByRole("region", { name: "Marketplace reviews" });
  await reviews.getByRole("button", { name: "Review", exact: true }).click();
  const dialog = reviewer.getByRole("dialog", { name: "Review Example Notes" });
  if (provenance) {
    await dialog.getByText(provenance.artifact_digest, { exact: true }).waitFor();
    await dialog.getByText(provenance.build.tree_sha, { exact: true }).waitFor();
    await shot(reviewer, "review-build");
    await reviewer.setViewportSize({ width: 375, height: 812 });
    assert.ok(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth));
    await shot(reviewer, "review-build-mobile");
    await reviewer.setViewportSize({ width: 1440, height: 900 });
  }
  await dialog.getByLabel("Review note").fill("Pinned source and artifact reviewed.");
  await dialog.getByRole("button", { name: "Approve", exact: true }).click();
  await reviews.getByText("Example Notes approved.", { exact: true }).waitFor();
  assert.equal(await reviewer.locator("aside").getByRole("link", { name: "Example Notes", exact: true }).count(), 0, "Review never grants installation consent.");

  await button(publisher, "Refresh status").click();
  await history.getByText("Approved", { exact: true }).waitFor();
  await history.getByText("Pinned source and artifact reviewed.", { exact: true }).waitFor();
  await publisher.reload();
  await history.getByText("Approved", { exact: true }).waitFor();
  console.log(`Developer portal Chrome checks passed: onboarding, GitHub link, ${build ? "duplicate builds, per-attempt logs, retry, cancellation and provenance" : "package upload"}, independent review, and persisted status.`);
} finally {
  await browser.close();
}
