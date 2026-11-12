import { existsSync } from "node:fs";
import {
  chromium,
  type BrowserContext,
  type Page,
} from "playwright";
import {
  DEFAULT_CHROME_EXECUTABLE,
  DEFAULT_TESTLINK_URL,
  DEFAULT_USER_DATA_DIR,
  PLAN_PREFIX,
} from "../shared/config";
import {
  ensureChromeProfileDirectory,
  expandHome,
  isTestLinkHeadless,
} from "../shared/env";
import { normalizeSprint } from "../shared/sprint";

function readSprintArgument(): string {
  const argument = Bun.argv.slice(2).find((value) => !value.startsWith("--"));
  if (!argument) {
    throw new Error(
      "Missing sprint. Example: bun run testlink:create-plan -- 8B",
    );
  }
  return argument;
}

async function findPlanId(
  page: Page,
  planName: string,
): Promise<string | null> {
  const search = page.getByRole("searchbox", { name: "Search:" });
  await search.fill(planName);
  await page.waitForTimeout(250);

  const planLink = page.getByRole("link", { name: planName, exact: true });
  if ((await planLink.count()) === 0) return null;

  const href = await planLink.first().getAttribute("href");
  return href?.match(/[?&]tplan_id=(\d+)/)?.[1] ?? null;
}

async function createPlan(
  context: BrowserContext,
  baseUrl: string,
  planName: string,
): Promise<{ created: boolean; testPlanId: string }> {
  const page = context.pages()[0] ?? (await context.newPage());
  await page.goto(`${baseUrl}/lib/plan/planView.php`, {
    waitUntil: "domcontentloaded",
  });

  if (page.url().includes("login.php")) {
    throw new Error(
      "The configured Chrome profile is not signed in to TestLink. Sign in with that profile, then rerun the command.",
    );
  }

  await page.getByRole("heading", { name: /Test Plan Management/ }).waitFor();

  const existingId = await findPlanId(page, planName);
  if (existingId) return { created: false, testPlanId: existingId };

  await page.getByRole("searchbox", { name: "Search:" }).clear();
  await page.getByRole("button", { name: "Create", exact: true }).first().click();
  await page.waitForURL(/planEdit\.php\?do_action=create/);

  await page.locator("input[required]").fill(planName);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.waitForURL(/planEdit\.php$/);

  const createdId = await findPlanId(page, planName);
  if (!createdId) {
    throw new Error(
      `TestLink did not show the newly created plan "${planName}".`,
    );
  }

  return { created: true, testPlanId: createdId };
}

async function main(): Promise<void> {
  const sprint = normalizeSprint(readSprintArgument());
  const planName = `${PLAN_PREFIX}${sprint}`;
  const baseUrl = (
    Bun.env.TESTLINK_BASE_URL ?? DEFAULT_TESTLINK_URL
  ).replace(/\/$/, "");
  const userDataDir = expandHome(
    Bun.env.TESTLINK_USER_DATA_DIR ?? DEFAULT_USER_DATA_DIR,
  );
  const executablePath = expandHome(
    Bun.env.TESTLINK_CHROME_EXECUTABLE ?? DEFAULT_CHROME_EXECUTABLE,
  );
  const headless = isTestLinkHeadless();

  ensureChromeProfileDirectory(userDataDir);
  if (!existsSync(executablePath)) {
    throw new Error(`Chrome executable does not exist: ${executablePath}`);
  }

  let context: BrowserContext | undefined;
  try {
    context = await chromium.launchPersistentContext(userDataDir, {
      executablePath,
      headless,
      viewport: null,
    });

    const result = await createPlan(context, baseUrl, planName);
    console.log(
      JSON.stringify(
        {
          status: result.created ? "created" : "already-exists",
          name: planName,
          testPlanId: result.testPlanId,
        },
        null,
        2,
      ),
    );
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (/ProcessSingleton|user data directory is already in use/i.test(message)) {
      throw new Error(
        `The Chrome DevTools profile is currently open. Close its Chrome window before rerunning this command, or set TESTLINK_USER_DATA_DIR to a separate signed-in profile.\n${message}`,
      );
    }
    throw error;
  } finally {
    await context?.close();
  }
}

await main();
