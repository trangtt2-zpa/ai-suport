import { jiraRequest, type JiraConnection } from "./rest";

export const REPORT_CLI_TEST_LABEL = "test-for-report-cli";

export interface JiraSprint {
  id: number;
  name: string;
  startDate?: string;
}

export interface JiraCreateIssueBody {
  fields: Record<string, unknown>;
}

export interface ReportCliFixture {
  id: string;
  key: string;
  url: string;
  sprint: JiraSprint;
  summary: string;
}

const IN_TEST_TRANSITION_PATH = [
  "In Analysis",
  "Ready for DEV",
  "In Dev",
  "Walkthrough",
];
const INVOLVED_SERVICE = "pe:adm-tools:admin-tool-tpe";

function addDays(date: string, days: number): string {
  const value = new Date(`${date}T00:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}

export function reportCliFixtureSummary(timestamp = new Date()): string {
  const suffix = timestamp
    .toISOString()
    .replace(/[-:.]/g, "");
  return `[ADM] Report CLI integration ${suffix}`;
}

export function buildReportCliFixtureBody(
  sprint: JiraSprint,
  summary: string,
  username: string,
): JiraCreateIssueBody {
  const targetStart = sprint.startDate?.slice(0, 10);
  if (!targetStart) {
    throw new Error(`Future sprint ${sprint.id} has no start date.`);
  }

  return {
    fields: {
      project: { key: "PC" },
      summary,
      description: [
        "h2. Purpose",
        "Live integration fixture for the qc-report CLI.",
        "",
        `Cleanup label: ${REPORT_CLI_TEST_LABEL}`,
      ].join("\n"),
      issuetype: { name: "Story" },
      priority: { name: "P2 (High)" },
      assignee: { name: username },
      reporter: { name: username },
      labels: [REPORT_CLI_TEST_LABEL, username],
      customfield_10100: sprint.id,
      customfield_10101: "PC-1383",
      customfield_10801: 1,
      customfield_11417: targetStart,
      customfield_11418: addDays(targetStart, 1),
      customfield_12100: { value: "Sandbox_QC" },
      customfield_13710: { value: "Payment Platform" },
      customfield_13711: { value: "Payment Core" },
    },
  };
}

async function validateFixtureUser(
  connection: JiraConnection,
  username: string,
): Promise<void> {
  const user = await jiraRequest<{ name?: string; active?: boolean }>(
    connection,
    `/rest/api/2/user?username=${encodeURIComponent(username)}`,
  );
  if (user.name !== username || user.active !== true) {
    throw new Error(`QC_USER "${username}" is not an active Jira account.`);
  }
}

async function transitionIssue(
  connection: JiraConnection,
  issueKey: string,
  targetStatus: string,
): Promise<void> {
  const body = await jiraRequest<{
    transitions?: Array<{ id?: string; to?: { name?: string } }>;
  }>(connection, `/rest/api/2/issue/${issueKey}/transitions`);
  const transition = body.transitions?.find(
    (candidate) =>
      candidate.to?.name?.toLowerCase() === targetStatus.toLowerCase(),
  );
  if (!transition?.id) {
    const available = (body.transitions ?? [])
      .map((candidate) => candidate.to?.name)
      .filter(Boolean)
      .join(", ");
    throw new Error(
      `Jira does not offer a transition from ${issueKey} to "${targetStatus}". Available: ${available}.`,
    );
  }

  await jiraRequest<void>(
    connection,
    `/rest/api/2/issue/${issueKey}/transitions`,
    {
      method: "POST",
      body: JSON.stringify({ transition: { id: transition.id } }),
    },
  );
}

async function updateIssueFields(
  connection: JiraConnection,
  issueKey: string,
  fields: Record<string, unknown>,
): Promise<void> {
  await jiraRequest<void>(connection, `/rest/api/2/issue/${issueKey}`, {
    method: "PUT",
    body: JSON.stringify({ fields }),
  });
}

async function prepareStoryForTesting(
  connection: JiraConnection,
  issueKey: string,
): Promise<void> {
  for (const status of IN_TEST_TRANSITION_PATH) {
    await transitionIssue(connection, issueKey, status);
  }
  await updateIssueFields(connection, issueKey, {
    customfield_14100: [INVOLVED_SERVICE],
  });
  await transitionIssue(connection, issueKey, "Ready for testing");
  await transitionIssue(connection, issueKey, "In Test");
  try {
    await updateIssueFields(connection, issueKey, { customfield_14100: null });
  } catch {
    // Jira's field plugin can return HTTP 400 after applying the null value.
  }

  const issue = await jiraRequest<{
    fields?: { status?: { name?: string }; customfield_14100?: unknown };
  }>(connection, `/rest/api/2/issue/${issueKey}?fields=status,customfield_14100`);
  if (issue.fields?.status?.name?.toLowerCase() !== "in test") {
    throw new Error(`${issueKey} did not reach "In Test".`);
  }
  if (issue.fields?.customfield_14100 !== null) {
    throw new Error(`${issueKey} retained the temporary involved service.`);
  }
}

async function getNearestFutureSprint(
  connection: JiraConnection,
): Promise<JiraSprint> {
  const response = await jiraRequest<{ values?: JiraSprint[] }>(
    connection,
    "/rest/agile/1.0/board/1131/sprint?state=future&startAt=0&maxResults=50",
  );
  const sprint = response.values
    ?.filter((candidate) => candidate.startDate)
    .sort((left, right) =>
      String(left.startDate).localeCompare(String(right.startDate)),
    )[0];
  if (!sprint) throw new Error("Jira board 1131 has no dated future sprint.");
  return sprint;
}

export async function createReportCliFixture(
  connection: JiraConnection,
  username: string,
  timestamp = new Date(),
): Promise<ReportCliFixture> {
  await validateFixtureUser(connection, username);
  const sprint = await getNearestFutureSprint(connection);
  const summary = reportCliFixtureSummary(timestamp);
  const created = await jiraRequest<{ id: string; key: string }>(
    connection,
    "/rest/api/2/issue",
    {
      method: "POST",
      body: JSON.stringify(buildReportCliFixtureBody(sprint, summary, username)),
    },
  );

  try {
    await prepareStoryForTesting(connection, created.key);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(
      `Created ${created.key}, but failed to prepare it for integration testing: ${message}`,
    );
  }

  return {
    id: created.id,
    key: created.key,
    url: `${connection.baseUrl}/browse/${created.key}`,
    sprint,
    summary,
  };
}
