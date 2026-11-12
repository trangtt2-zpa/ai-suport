import { DEFAULT_JIRA_URL } from "../shared/config";
import { readQcCredentials } from "../shared/env";

export interface JiraConnection {
  baseUrl: string;
  token: string;
}

export function readJiraConnection(): JiraConnection {
  const { jiraToken } = readQcCredentials();
  if (!jiraToken) throw new Error("QC_JIRA_TOKEN is not configured.");

  return {
    baseUrl: (Bun.env.JIRA_BASE_URL ?? DEFAULT_JIRA_URL).replace(/\/$/, ""),
    token: jiraToken,
  };
}

export async function jiraRequest<T>(
  connection: JiraConnection,
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${connection.baseUrl}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${connection.token}`,
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
    signal: AbortSignal.timeout(30_000),
  });
  if (!response.ok) {
    const detail = (await response.text()).trim();
    throw new Error(
      `Jira returned HTTP ${response.status} for ${path}${detail ? `: ${detail}` : "."}`,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
