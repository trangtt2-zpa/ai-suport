import { existsSync } from "node:fs";
import { chromium } from "playwright";
import {
  ACTION_TIMEOUT,
  DEFAULT_CHROME_EXECUTABLE,
  DEFAULT_TESTLINK_URL,
  NAVIGATION_TIMEOUT,
  BUILD_SUFFIX,
  PLAN_PREFIX,
} from "../shared/config";
import {
  expandHome,
  isTestLinkHeadless,
  readQcCredentials,
} from "../shared/env";
import { normalizeSprint } from "../shared/sprint";
import {
  createOrReuseBuild,
  logInIfNeeded,
  selectPlan,
} from "../testlink/browser";

const ENVIRONMENTS = ["QC", "STG", "PRD"] as const;

async function main(): Promise<void> {
  const [issueInput, sprintInput] = Bun.argv.slice(2);
  if (!issueInput || !/^[A-Z][A-Z0-9]+-\d+$/i.test(issueInput) || !sprintInput) {
    throw new Error(
      "Missing or invalid arguments. Example: bun run testlink:create-builds -- PC-1617 2026.08.B",
    );
  }
  const issue = issueInput.toUpperCase();
  const sprint = normalizeSprint(sprintInput);
  const planName = `${PLAN_PREFIX}${sprint}`;
  const { username, password, otpSecret } = readQcCredentials();
  if (!username || !password || !otpSecret) {
    throw new Error(
      ".env must define QC_USER, QC_PASS, and QC_OTP_SECRET.",
    );
  }

  const baseUrl = (
    Bun.env.TESTLINK_BASE_URL ?? DEFAULT_TESTLINK_URL
  ).replace(/\/$/, "");
  const executablePath = expandHome(
    Bun.env.TESTLINK_CHROME_EXECUTABLE ?? DEFAULT_CHROME_EXECUTABLE,
  );
  if (!existsSync(executablePath)) {
    throw new Error(`Chrome executable does not exist: ${executablePath}`);
  }

  const browser = await chromium.launch({
    executablePath,
    headless: isTestLinkHeadless(),
  });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(ACTION_TIMEOUT);
    page.setDefaultNavigationTimeout(NAVIGATION_TIMEOUT);
    await logInIfNeeded(page, baseUrl, username, password, otpSecret);
    const planId = await selectPlan(page, baseUrl, planName);

    const results = [];
    for (const environment of ENVIRONMENTS) {
      const title = `${issue} ${environment} ${BUILD_SUFFIX[environment]}`;
      const status = await createOrReuseBuild(page, baseUrl, planId, title);
      results.push({ title, status });
    }
    console.log(JSON.stringify({ plan: planName, builds: results }, null, 2));
  } finally {
    await browser.close();
  }
}

await main();
