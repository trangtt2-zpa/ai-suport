import {
  deleteReportCliFixture,
  findReportCliFixtures,
  selectFixturesForRemoval,
} from "../jira/report-cli-cleanup";
import { readJiraConnection } from "../jira/rest";

interface Arguments {
  action: "scan" | "remove";
  execute: boolean;
  keys: string[];
  olderThanDays?: number;
}

function usage(): string {
  return [
    "Usage:",
    "  bun run jira:test-fixtures scan",
    "  bun run jira:test-fixtures remove PC-1234 [PC-1235] [--execute]",
    "  bun run jira:test-fixtures remove --older-than-days=7 [--execute]",
  ].join("\n");
}

function readArguments(): Arguments {
  const [action, ...args] = Bun.argv.slice(2);
  if (action === "--help" || action === undefined) {
    console.log(usage());
    process.exit(0);
  }
  if (action !== "scan" && action !== "remove") {
    throw new Error(`${usage()}\n\nInvalid action "${action}".`);
  }

  const ageArgument = args.find((argument) =>
    argument.startsWith("--older-than-days="),
  );
  const olderThanDays = ageArgument
    ? Number(ageArgument.slice("--older-than-days=".length))
    : undefined;
  if (
    olderThanDays !== undefined &&
    (!Number.isInteger(olderThanDays) || olderThanDays < 0)
  ) {
    throw new Error("--older-than-days must be a non-negative integer.");
  }

  const keys = args
    .filter((argument) => !argument.startsWith("--"))
    .map((key) => key.toUpperCase());
  if (keys.some((key) => !/^PC-\d+$/.test(key))) {
    throw new Error("Every explicit cleanup key must match PC-<number>.");
  }
  if (keys.length > 0 && olderThanDays !== undefined) {
    throw new Error("Choose explicit Jira keys or --older-than-days, not both.");
  }

  return {
    action,
    execute: args.includes("--execute"),
    keys,
    olderThanDays,
  };
}

async function main(): Promise<void> {
  const arguments_ = readArguments();
  const connection = readJiraConnection();
  const fixtures = await findReportCliFixtures(connection);
  if (arguments_.action === "scan") {
    console.log(
      JSON.stringify({ mode: "scan", count: fixtures.length, fixtures }, null, 2),
    );
    return;
  }

  const candidates = selectFixturesForRemoval(
    fixtures,
    arguments_.keys,
    arguments_.olderThanDays,
  );
  if (!arguments_.execute) {
    console.log(
      JSON.stringify(
        {
          mode: "dry-run",
          count: candidates.length,
          fixtures: candidates,
          executeWith: `${Bun.argv.join(" ")} --execute`,
        },
        null,
        2,
      ),
    );
    return;
  }

  for (const fixture of candidates) {
    await deleteReportCliFixture(connection, fixture.key);
  }
  console.log(
    JSON.stringify(
      {
        mode: "deleted",
        count: candidates.length,
        keys: candidates.map((fixture) => fixture.key),
      },
      null,
      2,
    ),
  );
}

await main();
