import type {
  APIRequestContext,
  BrowserContext,
  Page,
} from "playwright";
import {
  ACTION_TIMEOUT,
  NAVIGATION_TIMEOUT,
  REPORT_TIMEOUT,
} from "../shared/config";
import type {
  ChecklistKey,
  EnvironmentConfig,
  ReportTestCase,
  TestCaseRef,
  TestReport,
} from "./types";

function findReportTestCase(
  report: TestReport,
  title: string,
): ReportTestCase | undefined {
  return report.testMatrix?.find((entry) => entry.testcase?.name === title);
}

export function getReportTestCaseRef(
  report: TestReport,
  title: string,
): TestCaseRef | undefined {
  const testCase = findReportTestCase(report, title)?.testcase;
  if (!testCase?.internalId) return undefined;
  return {
    title,
    internalId: String(testCase.internalId),
    externalId: testCase.externalId
      ? String(testCase.externalId)
      : undefined,
    versionId: testCase.version ? String(testCase.version) : undefined,
  };
}

export function hasPassedExecution(
  report: TestReport,
  title: string,
  planId: string,
  buildTitle: string,
): boolean {
  const testCase = findReportTestCase(report, title);
  const latest = Object.values(testCase?.platformExecutions ?? {});
  const history = Object.values(report.testEnvionments ?? {}).flatMap(
    (environment) =>
      Object.values(environment).flatMap((planType) =>
        Object.values(planType).flatMap((build) =>
          Object.values(build).flatMap((executions) => executions),
        ),
      ),
  );
  const matchesPlanAndBuild = (execution: (typeof latest)[number]) =>
      execution.status === "p" &&
      String(execution.testplan?.id) === planId &&
      execution.environment?.build?.name === buildTitle;
  return (
    latest.some(matchesPlanAndBuild) ||
    history.some(
      (execution) =>
        execution.testcase?.name === title && matchesPlanAndBuild(execution),
    )
  );
}

export function applyReportIds(
  report: TestReport,
  testCase: TestCaseRef,
): void {
  const reportCase = findReportTestCase(report, testCase.title)?.testcase;
  if (!reportCase) return;
  testCase.internalId = String(reportCase.internalId ?? testCase.internalId);
  testCase.externalId =
    String(reportCase.externalId ?? testCase.externalId ?? "") || undefined;
  testCase.versionId =
    String(reportCase.version ?? testCase.versionId ?? "") || undefined;
}

function testLinkHeaders(
  cookies: Awaited<ReturnType<BrowserContext["cookies"]>>,
): Record<string, string> {
  const auth = cookies.find(
    (cookie) => cookie.name === "TESTLINK1920TESTLINK_USER_AUTH_COOKIE",
  );
  const session = cookies.find((cookie) => cookie.name === "PHPSESSID");
  if (!auth || !session) {
    throw new Error("TestLink authentication cookies are missing.");
  }
  return { "X-Testlink": auth.value.slice(0, 16), "X-Session": session.value };
}

export async function fetchTestReport(
  request: APIRequestContext,
  context: BrowserContext,
  baseUrl: string,
  ticket: string,
): Promise<TestReport> {
  const response = await request.get(
    `${baseUrl}/caleb/testing/report/${encodeURIComponent(ticket)}?t=${Date.now()}`,
    {
      headers: testLinkHeaders(await context.cookies(baseUrl)),
      timeout: NAVIGATION_TIMEOUT,
    },
  );
  if (!response.ok()) {
    throw new Error(
      `Test report API returned HTTP ${response.status()} for ${ticket}.`,
    );
  }
  const body = (await response.json()) as { data?: TestReport };
  return body.data ?? {};
}

export async function waitForPassedReport(
  request: APIRequestContext,
  context: BrowserContext,
  baseUrl: string,
  ticket: string,
  title: string,
  planId: string,
  buildTitle: string,
): Promise<TestReport> {
  const deadline = Date.now() + REPORT_TIMEOUT;
  while (Date.now() < deadline) {
    const report = await fetchTestReport(
      request,
      context,
      baseUrl,
      ticket,
    );
    if (hasPassedExecution(report, title, planId, buildTitle)) return report;
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 1_000));
  }
  throw new Error(
    `The test report did not show a passed execution on "${buildTitle}".`,
  );
}

export function getChecklistStatus(
  report: TestReport,
  key: ChecklistKey,
): string | undefined {
  return report.checklist?.[key]?.status;
}

export async function syncEnvironmentPassed(
  page: Page,
  baseUrl: string,
  ticket: string,
  title: string,
  jiraToken: string,
  report: TestReport,
  config: EnvironmentConfig,
): Promise<"synced" | "already-synced"> {
  await page.goto(
    `${baseUrl}/test-report/index.html?ticket=${encodeURIComponent(ticket)}`,
    {
      waitUntil: "domcontentloaded",
      timeout: NAVIGATION_TIMEOUT,
    },
  );
  const status = page.locator(config.checklistSelector);
  await status.waitFor({ timeout: ACTION_TIMEOUT });
  const escapedTitle = title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  await page
    .getByText(new RegExp(escapedTitle))
    .first()
    .waitFor({ timeout: ACTION_TIMEOUT });
  if (!(await status.evaluate((element) => element.classList.contains("cursor-pointer")))) {
    throw new Error(
      `${config.checklistLabel} is not editable. Verify that the Jira Story has the TestLink tester label.`,
    );
  }

  let current = (await status.textContent())?.trim();
  for (let clicks = 0; current !== "PASSED" && clicks < 6; clicks += 1) {
    await status.click();
    current = (await status.textContent())?.trim();
  }
  if (current !== "PASSED") {
    throw new Error(
      `Could not change ${config.checklistLabel} from ${current} to PASSED.`,
    );
  }

  const alreadySynced =
    getChecklistStatus(report, config.checklistKey) === "PASSED" &&
    report.testedBy?.isFound === true;
  if (alreadySynced) return "already-synced";

  const sync = page.locator(".sync-test-report:visible").first();
  await sync.waitFor({ timeout: ACTION_TIMEOUT });
  await sync.click();
  await page.locator("#token-value").fill(jiraToken);

  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes(`/caleb/testing/report/${ticket}`) &&
      response.request().method() === "POST",
    { timeout: REPORT_TIMEOUT },
  );
  await page.locator("#submit-sync-test-report").click();
  const response = await responsePromise;
  if (!response.ok()) {
    throw new Error(`Jira sync returned HTTP ${response.status()}.`);
  }
  await page
    .locator(config.checklistSelector)
    .waitFor({ timeout: ACTION_TIMEOUT });
  await page.waitForFunction(
    (selector) =>
      document.querySelector(selector)?.textContent?.trim() === "PASSED",
    config.checklistSelector,
    { timeout: ACTION_TIMEOUT },
  );
  return "synced";
}
