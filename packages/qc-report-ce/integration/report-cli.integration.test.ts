import { expect, test } from "bun:test";
import { existsSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  createReportCliFixture,
  REPORT_CLI_TEST_LABEL,
} from "../src/jira/report-cli-fixture";
import { jiraRequest, readJiraConnection } from "../src/jira/rest";
import {
  DEFAULT_CHROME_EXECUTABLE,
  READY_FOR_TESTING_QC,
} from "../src/shared/config";
import { expandHome, readQcCredentials } from "../src/shared/env";

interface WorkflowOutput {
  ticket: string;
  environment: "QC" | "STG";
  sprint: string;
  plan: { name: string; id: string };
  build: { name: string; status: "created" | "already-exists" };
  testCase: {
    title: string;
    internalId: string;
    externalId?: string;
    status: "created" | "already-exists" | "reused-from-qc";
  };
  planLink: "added" | "already-linked";
  execution: "passed" | "already-passed";
  sbqcStatus?: "PASSED";
  stagingStatus?: "PASSED";
  jiraSync: "synced" | "already-synced";
  testRun: {
    key?: string;
    targetStatus?: string;
    status: "transitioned" | "already-ready" | "unchanged";
  };
}

function verifyTestLinkPreconditions(): string {
  const { username, password, otpSecret, jiraToken } = readQcCredentials();
  const required = {
    QC_USER: username,
    QC_PASS: password,
    QC_OTP_SECRET: otpSecret,
    QC_JIRA_TOKEN: jiraToken,
  };
  const missing = Object.entries(required)
    .filter(([, value]) => !value)
    .map(([name]) => name);
  if (missing.length > 0) {
    throw new Error(`Missing integration-test configuration: ${missing.join(", ")}.`);
  }

  const executablePath = expandHome(
    Bun.env.TESTLINK_CHROME_EXECUTABLE ?? DEFAULT_CHROME_EXECUTABLE,
  );
  if (!existsSync(executablePath)) {
    throw new Error(`Chrome executable does not exist: ${executablePath}`);
  }
  return username as string;
}

async function runCli(
  command: "testlink:run-qc" | "testlink:run-stg",
  ticket: string,
  userDataDir: string,
): Promise<WorkflowOutput> {
  const child = Bun.spawn(
    [process.execPath, "run", command, "--", ticket],
    {
      cwd: join(import.meta.dir, ".."),
      env: {
        ...Bun.env,
        TESTLINK_USER_DATA_DIR: userDataDir,
        TESTLINK_HEADLESS: Bun.env.TESTLINK_HEADLESS ?? "true",
      },
      stdout: "pipe",
      stderr: "inherit",
    },
  );
  const [stdout, exitCode] = await Promise.all([
    new Response(child.stdout).text(),
    child.exited,
  ]);
  if (exitCode !== 0) {
    throw new Error(`${command} failed for ${ticket} with exit code ${exitCode}.`);
  }
  return JSON.parse(stdout) as WorkflowOutput;
}

async function verifyFinalJiraState(
  ticket: string,
  summary: string,
  username: string,
): Promise<void> {
  const connection = readJiraConnection();
  const story = await jiraRequest<{
    fields?: {
      summary?: string;
      status?: { name?: string };
      assignee?: { name?: string };
      reporter?: { name?: string };
      labels?: string[];
      customfield_14100?: unknown;
      subtasks?: Array<{
        key?: string;
        fields?: { issuetype?: { name?: string } };
      }>;
      issuelinks?: Array<{
        inwardIssue?: { key?: string; fields?: { issuetype?: { name?: string } } };
        outwardIssue?: { key?: string; fields?: { issuetype?: { name?: string } } };
      }>;
    };
  }>(
    connection,
    `/rest/api/2/issue/${ticket}?fields=summary,status,assignee,reporter,labels,customfield_14100,subtasks,issuelinks`,
  );

  expect(story.fields?.summary).toBe(summary);
  expect(story.fields?.status?.name).toBe("In Test");
  expect(story.fields?.assignee?.name).toBe(username);
  expect(story.fields?.reporter?.name).toBe(username);
  expect(story.fields?.labels).toContain(REPORT_CLI_TEST_LABEL);
  expect(story.fields?.labels).toContain(username);
  expect(story.fields?.customfield_14100).toBeNull();

  const references = [
    ...(story.fields?.subtasks ?? []),
    ...(story.fields?.issuelinks ?? []).flatMap((link) => [
      link.inwardIssue,
      link.outwardIssue,
    ]),
  ];
  const testRunKeys = new Set(
    references
      .filter((reference) => reference?.fields?.issuetype?.name === "Test Run")
      .map((reference) => reference?.key)
      .filter((key): key is string => Boolean(key)),
  );
  expect(testRunKeys.size).toBe(1);

  const [testRunKey] = testRunKeys;
  const testRun = await jiraRequest<{
    fields?: {
      summary?: string;
      status?: { name?: string };
      issuetype?: { name?: string };
    };
  }>(connection, `/rest/api/2/issue/${testRunKey}?fields=summary,status,issuetype`);
  expect(testRun.fields?.summary).toBe(`Test report for ${ticket}`);
  expect(testRun.fields?.issuetype?.name).toBe("Test Run");
  expect(testRun.fields?.status?.name).toBe(READY_FOR_TESTING_QC);
}

const liveTest = Bun.env.RUN_LIVE_INTEGRATION === "true" ? test : test.skip;

liveTest(
  "creates a Jira fixture and verifies duplicate-safe QC and STG CLI runs",
  async () => {
    const username = verifyTestLinkPreconditions();
    const connection = readJiraConnection();
    const userDataDir = await mkdtemp(join(tmpdir(), "qc-report-integration-"));
    try {
      const fixture = await createReportCliFixture(connection, username);
      console.error(
        `[integration] Created ${fixture.url}. Cleanup: bun run jira:test-fixtures remove ${fixture.key}`,
      );
      const firstQc = await runCli("testlink:run-qc", fixture.key, userDataDir);
      const secondQc = await runCli("testlink:run-qc", fixture.key, userDataDir);
      const firstStg = await runCli("testlink:run-stg", fixture.key, userDataDir);
      const secondStg = await runCli("testlink:run-stg", fixture.key, userDataDir);

      expect(firstQc.ticket).toBe(fixture.key);
      expect(firstQc.environment).toBe("QC");
      expect(firstQc.build.status).toBe("created");
      expect(firstQc.testCase.status).toBe("created");
      expect(firstQc.planLink).toBe("added");
      expect(firstQc.execution).toBe("passed");
      expect(firstQc.sbqcStatus).toBe("PASSED");
      expect(firstQc.jiraSync).toBe("synced");
      expect(firstQc.testRun.status).toBe("transitioned");

      expect(secondQc.plan.id).toBe(firstQc.plan.id);
      expect(secondQc.build.status).toBe("already-exists");
      expect(secondQc.testCase.internalId).toBe(firstQc.testCase.internalId);
      expect(secondQc.testCase.status).toBe("already-exists");
      expect(secondQc.planLink).toBe("already-linked");
      expect(secondQc.execution).toBe("already-passed");
      expect(secondQc.sbqcStatus).toBe("PASSED");
      expect(secondQc.jiraSync).toBe("already-synced");
      expect(secondQc.testRun.key).toBe(firstQc.testRun.key);
      expect(secondQc.testRun.status).toBe("already-ready");

      expect(firstStg.environment).toBe("STG");
      expect(firstStg.plan.id).toBe(firstQc.plan.id);
      expect(firstStg.build.status).toBe("created");
      expect(firstStg.testCase.internalId).toBe(firstQc.testCase.internalId);
      expect(firstStg.testCase.status).toBe("reused-from-qc");
      expect(firstStg.planLink).toBe("already-linked");
      expect(firstStg.execution).toBe("passed");
      expect(firstStg.stagingStatus).toBe("PASSED");
      expect(firstStg.jiraSync).toBe("synced");
      expect(firstStg.testRun.status).toBe("unchanged");

      expect(secondStg.build.status).toBe("already-exists");
      expect(secondStg.testCase.internalId).toBe(firstQc.testCase.internalId);
      expect(secondStg.testCase.status).toBe("reused-from-qc");
      expect(secondStg.execution).toBe("already-passed");
      expect(secondStg.stagingStatus).toBe("PASSED");
      expect(secondStg.jiraSync).toBe("already-synced");

      await verifyFinalJiraState(fixture.key, fixture.summary, username);
    } finally {
      await rm(userDataDir, { recursive: true, force: true });
    }
  },
  1_800_000,
);
