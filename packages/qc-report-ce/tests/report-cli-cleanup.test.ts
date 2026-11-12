import { describe, expect, test } from "bun:test";
import {
  selectFixturesForRemoval,
  type ReportCliFixtureRecord,
} from "../src/jira/report-cli-cleanup";

const fixtures: ReportCliFixtureRecord[] = [
  {
    key: "PC-100",
    summary: "old",
    status: "In Test",
    created: "2026-07-01T00:00:00.000Z",
    testRuns: ["PC-101"],
  },
  {
    key: "PC-200",
    summary: "new",
    status: "In Test",
    created: "2026-07-30T00:00:00.000Z",
    testRuns: [],
  },
];

describe("selectFixturesForRemoval", () => {
  test("selects only explicitly requested labeled fixtures", () => {
    expect(selectFixturesForRemoval(fixtures, ["pc-200"], undefined)).toEqual([
      fixtures[1],
    ]);
  });

  test("rejects explicit keys outside the labeled search result", () => {
    expect(() =>
      selectFixturesForRemoval(fixtures, ["PC-999"], undefined),
    ).toThrow("not labeled test-for-report-cli");
  });

  test("selects fixtures older than the requested age", () => {
    expect(
      selectFixturesForRemoval(
        fixtures,
        [],
        7,
        new Date("2026-07-31T00:00:00.000Z"),
      ),
    ).toEqual([fixtures[0]]);
  });
});
