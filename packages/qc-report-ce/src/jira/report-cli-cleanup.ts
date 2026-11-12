import { jiraRequest, type JiraConnection } from "./rest";
import { REPORT_CLI_TEST_LABEL } from "./report-cli-fixture";

interface JiraIssueReference {
  key?: string;
  fields?: {
    issuetype?: { name?: string };
  };
}

interface JiraFixtureIssue {
  key?: string;
  fields?: {
    summary?: string;
    status?: { name?: string };
    created?: string;
    subtasks?: JiraIssueReference[];
    issuelinks?: Array<{
      inwardIssue?: JiraIssueReference;
      outwardIssue?: JiraIssueReference;
    }>;
  };
}

export interface ReportCliFixtureRecord {
  key: string;
  summary: string;
  status: string;
  created: string;
  testRuns: string[];
}

export async function findReportCliFixtures(
  connection: JiraConnection,
): Promise<ReportCliFixtureRecord[]> {
  const jql = `project = PC AND labels = "${REPORT_CLI_TEST_LABEL}" ORDER BY created ASC`;
  const issues: JiraFixtureIssue[] = [];
  let startAt = 0;
  let total: number;
  do {
    const response = await jiraRequest<{
      issues?: JiraFixtureIssue[];
      total?: number;
    }>(
      connection,
      `/rest/api/2/search?jql=${encodeURIComponent(jql)}&fields=summary,status,created,subtasks,issuelinks&startAt=${startAt}&maxResults=100`,
    );
    const page = response.issues ?? [];
    if (page.length === 0) break;
    issues.push(...page);
    startAt += page.length;
    total = response.total ?? issues.length;
  } while (startAt < total);

  return issues.flatMap((issue) => {
    if (!issue.key) return [];
    const references = [
      ...(issue.fields?.subtasks ?? []),
      ...(issue.fields?.issuelinks ?? []).flatMap((link) => [
        link.inwardIssue,
        link.outwardIssue,
      ]),
    ];
    const testRuns = new Set(
      references
        .filter(
          (reference): reference is JiraIssueReference =>
            reference?.fields?.issuetype?.name === "Test Run" &&
            Boolean(reference.key),
        )
        .map((reference) => reference.key!),
    );
    return [
      {
        key: issue.key,
        summary: issue.fields?.summary ?? "",
        status: issue.fields?.status?.name ?? "",
        created: issue.fields?.created ?? "",
        testRuns: [...testRuns],
      },
    ];
  });
}

export function selectFixturesForRemoval(
  fixtures: ReportCliFixtureRecord[],
  keys: string[],
  olderThanDays: number | undefined,
  now = new Date(),
): ReportCliFixtureRecord[] {
  if (keys.length > 0) {
    const requested = new Set(keys.map((key) => key.toUpperCase()));
    const selected = fixtures.filter((fixture) => requested.has(fixture.key));
    const found = new Set(selected.map((fixture) => fixture.key));
    const missing = [...requested].filter((key) => !found.has(key));
    if (missing.length > 0) {
      throw new Error(
        `These keys are not labeled ${REPORT_CLI_TEST_LABEL}: ${missing.join(", ")}.`,
      );
    }
    return selected;
  }

  if (olderThanDays === undefined) {
    throw new Error("Remove requires Jira keys or --older-than-days=N.");
  }
  const cutoff = now.getTime() - olderThanDays * 86_400_000;
  return fixtures.filter((fixture) => Date.parse(fixture.created) < cutoff);
}

export async function deleteReportCliFixture(
  connection: JiraConnection,
  key: string,
): Promise<void> {
  await jiraRequest<void>(
    connection,
    `/rest/api/2/issue/${encodeURIComponent(key)}?deleteSubtasks=true`,
    { method: "DELETE" },
  );
}
