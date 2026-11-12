import { ACTION_TIMEOUT, READY_FOR_TESTING_QC } from "../shared/config";
import { deriveSprint, normalizeSprint } from "../shared/sprint";

interface JiraIssueReference {
  key?: string;
  fields?: {
    summary?: string;
    status?: { name?: string };
    issuetype?: { name?: string };
  };
}

interface JiraIssueLink {
  inwardIssue?: JiraIssueReference;
  outwardIssue?: JiraIssueReference;
}

export interface JiraIssue {
  summary: string;
  sprint: string;
  status: string;
}

const jiraHeaders = (token: string) => ({
  Authorization: `Bearer ${token}`,
  Accept: "application/json",
});

export async function fetchJiraIssue(
  jiraUrl: string,
  ticket: string,
  token: string,
  explicitSprint?: string,
): Promise<JiraIssue> {
  const response = await fetch(
    `${jiraUrl}/rest/api/2/issue/${encodeURIComponent(ticket)}?fields=summary,status,customfield_10100`,
    { headers: jiraHeaders(token) },
  );
  if (!response.ok) {
    throw new Error(`Jira returned HTTP ${response.status} for ${ticket}.`);
  }

  const body = (await response.json()) as {
    fields?: {
      summary?: string;
      status?: { name?: string };
      customfield_10100?: unknown;
    };
  };
  const summary = body.fields?.summary?.trim();
  if (!summary) throw new Error(`Jira did not return a summary for ${ticket}.`);
  const status = body.fields?.status?.name?.trim();
  if (!status) throw new Error(`Jira did not return a status for ${ticket}.`);

  return {
    summary,
    status,
    sprint: explicitSprint
      ? normalizeSprint(explicitSprint)
      : deriveSprint(body.fields?.customfield_10100),
  };
}

async function fetchJiraStatus(
  jiraUrl: string,
  key: string,
  token: string,
): Promise<string> {
  const response = await fetch(
    `${jiraUrl}/rest/api/2/issue/${encodeURIComponent(key)}?fields=status`,
    { headers: jiraHeaders(token) },
  );
  if (!response.ok) {
    throw new Error(`Jira returned HTTP ${response.status} for ${key}.`);
  }

  const body = (await response.json()) as {
    fields?: { status?: { name?: string } };
  };
  const status = body.fields?.status?.name?.trim();
  if (!status) throw new Error(`Jira did not return a status for ${key}.`);
  return status;
}

async function findLinkedTestRun(
  jiraUrl: string,
  ticket: string,
  token: string,
): Promise<{ key: string; status: string }> {
  const response = await fetch(
    `${jiraUrl}/rest/api/2/issue/${encodeURIComponent(ticket)}?fields=subtasks,issuelinks`,
    { headers: jiraHeaders(token) },
  );
  if (!response.ok) {
    throw new Error(`Jira returned HTTP ${response.status} for ${ticket}.`);
  }

  const body = (await response.json()) as {
    fields?: { subtasks?: JiraIssueReference[]; issuelinks?: JiraIssueLink[] };
  };
  const references = [
    ...(body.fields?.subtasks ?? []),
    ...(body.fields?.issuelinks ?? []).flatMap((link) =>
      [link.inwardIssue, link.outwardIssue].filter(
        (issue): issue is JiraIssueReference => issue !== undefined,
      ),
    ),
  ];
  const testRuns = new Map<string, JiraIssueReference>();
  for (const reference of references) {
    if (reference.key && reference.fields?.issuetype?.name === "Test Run") {
      testRuns.set(reference.key, reference);
    }
  }

  const expectedSummary = `Test report for ${ticket}`;
  const exact = [...testRuns.values()].filter(
    (reference) => reference.fields?.summary?.trim() === expectedSummary,
  );
  const candidates = exact.length > 0 ? exact : [...testRuns.values()];
  if (candidates.length !== 1 || !candidates[0].key) {
    const keys = candidates
      .map((candidate) => candidate.key)
      .filter(Boolean)
      .join(", ");
    throw new Error(
      candidates.length === 0
        ? `Could not find a linked Test Run for ${ticket}.`
        : `Found multiple linked Test Runs for ${ticket}: ${keys}.`,
    );
  }

  return {
    key: candidates[0].key,
    status: await fetchJiraStatus(jiraUrl, candidates[0].key, token),
  };
}

export async function transitionTestRunReadyForQc(
  jiraUrl: string,
  ticket: string,
  token: string,
): Promise<{ key: string; status: "transitioned" | "already-ready" }> {
  const testRun = await findLinkedTestRun(jiraUrl, ticket, token);
  if (testRun.status === READY_FOR_TESTING_QC) {
    return { key: testRun.key, status: "already-ready" };
  }

  const transitionsResponse = await fetch(
    `${jiraUrl}/rest/api/2/issue/${encodeURIComponent(testRun.key)}/transitions`,
    { headers: jiraHeaders(token) },
  );
  if (!transitionsResponse.ok) {
    throw new Error(
      `Jira returned HTTP ${transitionsResponse.status} for ${testRun.key} transitions.`,
    );
  }
  const transitionsBody = (await transitionsResponse.json()) as {
    transitions?: Array<{ id?: string; name?: string; to?: { name?: string } }>;
  };
  const transition = transitionsBody.transitions?.find(
    (candidate) =>
      candidate.name?.toLowerCase() === READY_FOR_TESTING_QC.toLowerCase() ||
      candidate.to?.name?.toLowerCase() === READY_FOR_TESTING_QC.toLowerCase(),
  );
  if (!transition?.id) {
    throw new Error(
      `Jira does not offer the "${READY_FOR_TESTING_QC}" transition for ${testRun.key} from "${testRun.status}".`,
    );
  }

  const transitionResponse = await fetch(
    `${jiraUrl}/rest/api/2/issue/${encodeURIComponent(testRun.key)}/transitions`,
    {
      method: "POST",
      headers: {
        ...jiraHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ transition: { id: transition.id } }),
    },
  );
  if (!transitionResponse.ok) {
    const responseText = await transitionResponse.text();
    let detail = responseText;
    try {
      const body = JSON.parse(responseText) as {
        errorMessages?: string[];
        errors?: Record<string, string>;
      };
      detail = [
        ...(body.errorMessages ?? []),
        ...Object.values(body.errors ?? {}),
      ].join("; ");
    } catch {
      // Preserve the raw Jira response when it is not JSON.
    }
    throw new Error(
      `Jira returned HTTP ${transitionResponse.status} transitioning ${testRun.key}${detail ? `: ${detail}` : "."}`,
    );
  }

  const deadline = Date.now() + ACTION_TIMEOUT;
  while (Date.now() < deadline) {
    if (
      (await fetchJiraStatus(jiraUrl, testRun.key, token)) ===
      READY_FOR_TESTING_QC
    ) {
      return { key: testRun.key, status: "transitioned" };
    }
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 1_000));
  }
  throw new Error(
    `Jira did not move ${testRun.key} to "${READY_FOR_TESTING_QC}".`,
  );
}
