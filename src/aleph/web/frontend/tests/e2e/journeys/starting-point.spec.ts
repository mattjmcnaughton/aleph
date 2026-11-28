// Starting point (docs/prds/starting-point.md): "Check what you know" on New
// path, before Build.
//
// Topic -> five questions -> where you're starting -> Use these -> Build my
// path. Against the stub backend: the stub writes two prerequisite and three
// core questions whose right option says "principle", and its grader counts a
// Why as solid at 12+ words with "because". So the standings below are
// deterministic. The flag is dark, so the admin learner runs it.
//
// `E2E_DEMO=1` slows the run down and records it (the demo video).

import { expect, test } from "@playwright/test";
import { ADMIN_STORAGE_STATE } from "../fixtures/auth";
import { GENERATION_TIMEOUT, pathIdFromUrl, uniqueTopic } from "../fixtures/journey";

const demo = Boolean(process.env.E2E_DEMO);
test.use({
  storageState: ADMIN_STORAGE_STATE,
  ...(demo
    ? {
        video: { mode: "on", size: { width: 390, height: 844 } },
        launchOptions: { executablePath: process.env.PW_CHROMIUM_PATH || undefined, slowMo: 450 },
      }
    : {}),
});

/** Demo only: hold a frame long enough to read it in the recording. */
const hold = async (page: import("@playwright/test").Page, ms: number) => {
  if (demo) await page.waitForTimeout(ms);
};

const SOLID =
  "Because one principle holds in every case, the rule applies here exactly the same way.";

test.describe("Starting point on New path", { tag: "@starting-point" }, () => {
  test("a learner checks what they know, and the result shapes the path they build", async ({
    page,
  }) => {
    const topic = uniqueTopic("Rust ownership");
    await page.goto("/new");
    await page.getByRole("button", { name: "I'll fill in the form myself" }).click();
    await page.locator("#onboarding-topic").fill(topic);
    await page.locator("#onboarding-guidance").fill("Use command-line examples.");
    await page.locator('input[name="level"][value="some_experience"]').check({ force: true });

    // --- five questions, one at a time ----------------------------------------
    await page.getByRole("button", { name: /check what you know/i }).click();
    const card = page.getByTestId("starting-point");
    await expect(card).toContainText("Question 1 of 5", { timeout: GENERATION_TIMEOUT });
    await hold(page, 1500);

    const right = () => card.locator("label", { hasText: "principle" });
    const next = () => page.getByRole("button", { name: "Next", exact: true });
    const why = () => card.getByRole("textbox", { name: /why\?/i });

    // 1 (prerequisite): I don't know yet -> new.
    await card.locator("label", { hasText: "I don't know yet" }).click();
    await next().click();
    // 2 (prerequisite): right, with a solid Why -> known.
    await expect(card).toContainText("Question 2 of 5");
    await right().click();
    await why().fill(SOLID);
    await next().click();
    // 3 (core): right, with a solid Why -> known.
    await right().click();
    await why().fill(SOLID);
    await next().click();
    // 4 (core): right, no Why -> shaky (it might be a guess).
    await right().click();
    await next().click();
    // 5 (core): wrong -> new.
    await expect(card).toContainText("Question 5 of 5");
    await card.locator("label", { hasText: "memorising" }).click();
    await page.getByRole("button", { name: "See where I'm starting" }).click();

    // --- where you're starting ------------------------------------------------
    const result = page.getByTestId("starting-point-result");
    await expect(result).toBeVisible({ timeout: GENERATION_TIMEOUT });
    await expect(result.getByTestId("starting-point-concept")).toHaveText([
      /New to you/,
      /Know it/,
      /Know it/,
      /Shaky/,
      /New to you/,
    ]);
    // A missing prerequisite proposes starting from the beginning.
    await expect(result).toContainText("Level: New to it instead of Some experience");
    if (demo) {
      await result.evaluate((el) => el.scrollIntoView({ block: "start" }));
      await hold(page, 2500);
      await result.getByRole("button", { name: "Use these" }).scrollIntoViewIfNeeded();
      await hold(page, 2500);
    }

    // --- Use these fills the form; nothing is built yet ------------------------
    await result.getByRole("button", { name: "Use these" }).click();
    await expect(result.getByRole("button", { name: "Added to the form" })).toBeDisabled();
    await expect(page.locator('input[name="level"][value="new_to_it"]')).toBeChecked();
    const guidance = page.locator("#onboarding-guidance");
    await expect(guidance).toHaveValue(/^Use command-line examples\.\nI already understand /);
    await expect(guidance).toHaveValue(/I'm shaky on How .* works in practice: go slowly there\./);
    await expect(guidance).toHaveValue(/Start with short prep lessons on What .* builds on\.$/);
    if (demo) await guidance.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await hold(page, 3000);
    const accepted = await guidance.inputValue();

    // --- Build my path: the ordinary create, with the accepted inputs --------
    await page.getByRole("button", { name: "Build my path" }).click();
    await page.waitForURL(/\/paths\//, { timeout: GENERATION_TIMEOUT });
    await expect(page.getByTestId("path-rail")).toBeVisible({ timeout: GENERATION_TIMEOUT });
    const detail = await page.request.get(`/api/v1/paths/${pathIdFromUrl(page.url())}`);
    expect(await detail.json()).toMatchObject({ topic, level: "new_to_it", guidance: accepted });
    await hold(page, 2000);
  });
});
