import { chromium, type BrowserContext } from "playwright";
import { fetchJiraIssue, transitionTestRunReadyForQc } from "../jira/client";
import {
  ACTION_TIMEOUT,
  NAVIGATION_TIMEOUT,
  BUILD_SUFFIX,
  PLAN_PREFIX,
  READY_FOR_TESTING_QC,
} from "../shared/config";
import {
  applyReportIds,
  fetchTestReport,
  getChecklistStatus,
  getReportTestCaseRef,
  hasPassedExecution,
  syncEnvironmentPassed,
  waitForPassedReport,
} from "../testlink/api";
import {
  addTestCaseToPlan,
  createOrReuseBuild,
  createOrReuseTestCase,
  executePassed,
  logInIfNeeded,
  resolveExecutionTestCase,
  selectPlan,
} from "../testlink/browser";
import {
  ENVIRONMENT_CONFIG,
  type TargetEnvironment,
  type TestCaseRef,
  type TestReport,
} from "../testlink/types";
import { usesExplicitTestCaseSelection } from "../shared/test-case-ids";

export interface RunTestLinkQcOptions {
  environment: TargetEnvironment;
  ticket: string;
  explicitSprint?: string;
  additionalTestCaseIds?: string[];
  /** Đường dẫn suite tương đối dưới gốc CE, vd ["CXM & CSToolv4", "Thu hồi"]; bắt buộc cho QC. */
  suitePath?: string[];
  username: string;
  password: string;
  otpSecret: string;
  jiraToken: string;
  baseUrl: string;
  jiraUrl: string;
  userDataDir: string;
  executablePath: string;
  headless: boolean;
}

export type WorkflowResult = Record<string, unknown>;

async function runStep<T>(
  name: string,
  operation: () => Promise<T>,
): Promise<T> {
  const startedAt = Date.now();
  console.error(`[testlink] ${name}...`);
  try {
    const result = await operation();
    console.error(
      `[testlink] ${name}: done (${((Date.now() - startedAt) / 1_000).toFixed(1)}s)`,
    );
    return result;
  } catch (error) {
    console.error(
      `[testlink] ${name}: failed (${((Date.now() - startedAt) / 1_000).toFixed(1)}s)`,
    );
    throw error;
  }
}

function deriveTestCaseTitle(summary: string): string {
  const title = summary.replace(/^\s*\[[^\]]+\]\s*/, "").trim();
  if (!title) {
    throw new Error("The Jira issue summary is empty after its prefix.");
  }
  return `Verify ${title}`;
}

export async function runTestLinkQc(
  options: RunTestLinkQcOptions,
): Promise<WorkflowResult> {
  const {
    environment,
    ticket,
    explicitSprint,
    additionalTestCaseIds = [],
    suitePath = [],
    username,
    password,
    otpSecret,
    jiraToken,
    baseUrl,
    jiraUrl,
    userDataDir,
    executablePath,
    headless,
  } = options;
  const environmentConfig = ENVIRONMENT_CONFIG[environment];
  const issue = await runStep("Resolve Jira summary and sprint", () =>
    fetchJiraIssue(jiraUrl, ticket, jiraToken, explicitSprint),
  );
  if (environment === "QC" && issue.status.toLowerCase() !== "in test") {
    throw new Error(
      `${ticket} must be in "In Test" before the QC test-case creation workflow starts. Current status: "${issue.status}".`,
    );
  }
  const planName = `${PLAN_PREFIX}${issue.sprint}`;
  const buildTitle = `${ticket} ${environmentConfig.buildCode} ${BUILD_SUFFIX[environmentConfig.buildCode]}`;
  const qcBuildTitle = `${ticket} QC ${BUILD_SUFFIX.QC}`;
  if (environment === "QC" && suitePath.length === 0) {
    throw new Error(
      'QC needs --suite to place the Jira-derived test case, e.g. --suite="CXM & CSToolv4 > Thu hồi".',
    );
  }
  const explicitTestCaseSelection = usesExplicitTestCaseSelection(
    environment,
    additionalTestCaseIds,
  );
  const testCaseTitle = explicitTestCaseSelection
    ? undefined
    : deriveTestCaseTitle(issue.summary);

  let context: BrowserContext | undefined;
  try {
    context = await runStep("Launch Chrome", () =>
      chromium.launchPersistentContext(userDataDir, {
        executablePath,
        headless,
        viewport: null,
      }),
    );
    const browserContext = context;
    const page = browserContext.pages()[0] ?? (await browserContext.newPage());
    page.setDefaultTimeout(ACTION_TIMEOUT);
    page.setDefaultNavigationTimeout(NAVIGATION_TIMEOUT);

    const loggedIn = await runStep("Ensure TestLink login", () =>
      logInIfNeeded(page, baseUrl, username, password, otpSecret),
    );
    const planId = await runStep(`Select plan ${issue.sprint}`, () =>
      selectPlan(page, baseUrl, planName),
    );
    let report: TestReport;
    let qcTestCase: TestCaseRef | undefined;
    if (environment !== "QC" && !explicitTestCaseSelection) {
      report = await runStep("Verify completed QC test case", () =>
        fetchTestReport(browserContext.request, browserContext, baseUrl, ticket),
      );
      if (!hasPassedExecution(report, testCaseTitle!, planId, qcBuildTitle)) {
        throw new Error(
          `Could not find a Passed QC execution for "${testCaseTitle}" on plan ${planId}. Run the QC workflow first.`,
        );
      }
      qcTestCase = getReportTestCaseRef(report, testCaseTitle!);
      if (!qcTestCase?.versionId) {
        throw new Error(
          `Could not resolve the QC test case IDs for "${testCaseTitle}". Run the QC workflow first.`,
        );
      }
    }

    const build = await runStep(`Create or reuse build ${buildTitle}`, () =>
      createOrReuseBuild(page, baseUrl, planId, buildTitle, { allowCreate: false }),
    );
    let repository: {
      status: "created" | "already-exists" | "reused-from-qc";
      testCase: TestCaseRef;
    } | undefined;
    let planLink: "added" | "already-linked" | "not-applicable";
    let execution: "passed" | "already-passed" | "not-applicable" =
      "not-applicable";
    if (explicitTestCaseSelection) {
      planLink = "not-applicable";
      report = await runStep("Read current test report", () =>
        fetchTestReport(browserContext.request, browserContext, baseUrl, ticket),
      );
    } else if (environment === "QC") {
      report = await runStep("Read current test report", () =>
        fetchTestReport(browserContext.request, browserContext, baseUrl, ticket),
      );
      repository = await runStep(
        "Create or reuse repository test case",
        () =>
          createOrReuseTestCase(
            page,
            baseUrl,
            suitePath,
            testCaseTitle!,
            getReportTestCaseRef(report, testCaseTitle!),
          ),
      );
      planLink = hasPassedExecution(
        report,
        testCaseTitle!,
        planId,
        buildTitle,
      )
        ? "already-linked"
        : await runStep("Add or verify test case in plan", () =>
            addTestCaseToPlan(page, baseUrl, suitePath, repository!.testCase),
          );
    } else {
      repository = { status: "reused-from-qc", testCase: qcTestCase! };
      planLink = "already-linked";
    }

    if (!explicitTestCaseSelection) {
      report = await runStep("Refresh current test report", () =>
        fetchTestReport(browserContext.request, browserContext, baseUrl, ticket),
      );
      applyReportIds(report, repository!.testCase);
      execution = "already-passed";
      if (!hasPassedExecution(report, testCaseTitle!, planId, buildTitle)) {
        await runStep(`Execute ${environment} test as Passed`, () =>
          executePassed(page, baseUrl, planId, buildTitle, repository!.testCase),
        );
        execution = "passed";
        report = await runStep("Verify passed execution in report", () =>
          waitForPassedReport(
            browserContext.request,
            browserContext,
            baseUrl,
            ticket,
            testCaseTitle!,
            planId,
            buildTitle,
          ),
        );
      }
    }

    const additionalTestCases: Array<{
      requestedId: string;
      title: string;
      internalId: string;
      externalId?: string;
      versionId?: string;
      execution: "passed" | "already-passed";
    }> = [];
    for (const externalId of additionalTestCaseIds) {
      const testCase = await runStep(`Resolve ${externalId}`, () =>
        resolveExecutionTestCase(page, baseUrl, externalId),
      );
      let additionalExecution: "passed" | "already-passed" =
        "already-passed";
      if (!hasPassedExecution(report!, testCase.title, planId, buildTitle)) {
        await runStep(`Execute ${externalId} as Passed`, () =>
          executePassed(page, baseUrl, planId, buildTitle, testCase),
        );
        additionalExecution = "passed";
        report = await runStep(`Verify ${externalId} passed execution`, () =>
          waitForPassedReport(
            browserContext.request,
            browserContext,
            baseUrl,
            ticket,
            testCase.title,
            planId,
            buildTitle,
          ),
        );
      }
      additionalTestCases.push({
        requestedId: externalId,
        title: testCase.title,
        internalId: testCase.internalId,
        externalId: testCase.externalId,
        versionId: testCase.versionId,
        execution: additionalExecution,
      });
    }

    const jiraSync = await runStep(
      `Set ${environmentConfig.checklistLabel} to PASSED and sync Jira`,
      () =>
        syncEnvironmentPassed(
          page,
          baseUrl,
          ticket,
          explicitTestCaseSelection
            ? additionalTestCases[0].title
            : testCaseTitle!,
          jiraToken,
          report!,
          environmentConfig,
        ),
    );
    const persisted = await runStep("Verify persisted Jira report", () =>
      fetchTestReport(browserContext.request, browserContext, baseUrl, ticket),
    );
    if (
      getChecklistStatus(persisted, environmentConfig.checklistKey) !==
        "PASSED" ||
      persisted.testedBy?.isFound !== true
    ) {
      throw new Error(
        `The Jira report did not retain ${environmentConfig.checklistLabel} PASSED or its tested-by link.`,
      );
    }
    const testRun =
      environment === "QC"
        ? await runStep(`Move linked Test Run to ${READY_FOR_TESTING_QC}`, () =>
            transitionTestRunReadyForQc(jiraUrl, ticket, jiraToken),
          )
        : undefined;

    return {
      ticket,
      environment,
      sprint: issue.sprint,
      plan: { name: planName, id: planId },
      build: { name: buildTitle, status: build },
      testCaseSelection: explicitTestCaseSelection
        ? "explicit-ids"
        : "jira-summary",
      testCase:
        repository && testCaseTitle
          ? {
              title: testCaseTitle,
              internalId: repository.testCase.internalId,
              externalId: repository.testCase.externalId,
              status: repository.status,
            }
          : undefined,
      planLink,
      execution,
      additionalTestCases,
      [environmentConfig.outputStatusKey]: "PASSED",
      jiraSync,
      testRun: testRun
        ? {
            key: testRun.key,
            targetStatus: READY_FOR_TESTING_QC,
            status: testRun.status,
          }
        : { status: "unchanged" },
      loggedIn,
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (/ProcessSingleton|user data directory is already in use/i.test(message)) {
      throw new Error(
        `The Chrome DevTools profile is open. Close that Chrome window before rerunning the workflow.\n${message}`,
      );
    }
    throw error;
  } finally {
    if (context) await context.close().catch(() => undefined);
  }
}
