#!/usr/bin/env bun

import { existsSync } from "node:fs";
import packageMetadata from "../../package.json" with { type: "json" };
import {
  DEFAULT_CHROME_EXECUTABLE,
  DEFAULT_JIRA_URL,
  DEFAULT_TESTLINK_URL,
  DEFAULT_USER_DATA_DIR,
} from "../shared/config";
import {
  ensureChromeProfileDirectory,
  expandHome,
  isTestLinkHeadless,
  readQcCredentials,
} from "../shared/env";
import {
  ENVIRONMENT_CONFIG,
  type TargetEnvironment,
} from "../testlink/types";
import {
  isTestCaseIdArgument,
  parseAdditionalTestCaseIds,
} from "../shared/test-case-ids";
import { parseSuitePath } from "../shared/suite-path";
import { runTestLinkQc } from "../workflows/run-testlink-qc";

function readArguments(): {
  environment: TargetEnvironment;
  ticket: string;
  sprint?: string;
  additionalTestCaseIds: string[];
  suitePath: string[];
} {
  const args = Bun.argv.slice(2);
  const environmentArgument = args.find((value) =>
    value.startsWith("--environment="),
  );
  const environment = (
    environmentArgument?.split("=", 2)[1]?.toUpperCase() ?? "QC"
  ) as TargetEnvironment;
  if (!(environment in ENVIRONMENT_CONFIG)) {
    throw new Error(
      `Invalid environment "${environment}". Expected QC, STG, or PRD.`,
    );
  }

  const [ticket, sprint] = args.filter(
    (value) => !value.startsWith("--") && !isTestCaseIdArgument(value),
  );
  if (!ticket || !/^[A-Z][A-Z0-9]+-\d+$/i.test(ticket)) {
    throw new Error(
      `Missing or invalid Jira ticket. Example: bun run testlink:run-${environment.toLowerCase()} -- PC-1617`,
    );
  }
  return {
    environment,
    ticket: ticket.toUpperCase(),
    sprint,
    additionalTestCaseIds: parseAdditionalTestCaseIds(args, environment),
    suitePath: parseSuitePath(args),
  };
}

async function main(): Promise<void> {
  const { environment, ticket, sprint, additionalTestCaseIds, suitePath } =
    readArguments();
  const { username, password, otpSecret, jiraToken } = readQcCredentials();
  if (!username || !password || !otpSecret || !jiraToken) {
    throw new Error(
      ".env must define QC_USER, QC_PASS, QC_OTP_SECRET, and QC_JIRA_TOKEN.",
    );
  }

  const baseUrl = (
    Bun.env.TESTLINK_BASE_URL ?? DEFAULT_TESTLINK_URL
  ).replace(/\/$/, "");
  const jiraUrl = (Bun.env.JIRA_BASE_URL ?? DEFAULT_JIRA_URL).replace(/\/$/, "");
  const userDataDir = expandHome(
    Bun.env.TESTLINK_USER_DATA_DIR ?? DEFAULT_USER_DATA_DIR,
  );
  const executablePath = expandHome(
    Bun.env.TESTLINK_CHROME_EXECUTABLE ?? DEFAULT_CHROME_EXECUTABLE,
  );
  ensureChromeProfileDirectory(userDataDir);
  if (!existsSync(executablePath)) {
    throw new Error(`Chrome executable does not exist: ${executablePath}`);
  }

  const result = await runTestLinkQc({
    environment,
    ticket,
    explicitSprint: sprint,
    additionalTestCaseIds,
    suitePath,
    username,
    password,
    otpSecret,
    jiraToken,
    baseUrl,
    jiraUrl,
    userDataDir,
    executablePath,
    headless: isTestLinkHeadless(),
  });
  console.log(JSON.stringify(result, null, 2));
}

if (Bun.argv.includes("--version")) {
  console.log(packageMetadata.version);
} else {
  await main();
}
