import { describe, expect, test } from "bun:test";
import {
  buildReportCliFixtureBody,
  reportCliFixtureSummary,
} from "../src/jira/report-cli-fixture";

describe("buildReportCliFixtureBody", () => {
  test("creates a deterministic labeled Story in the nearest future sprint", () => {
    expect(
      buildReportCliFixtureBody(
        {
          id: 4833,
          name: "PCDPC - Sprint 26.09.A",
          startDate: "2026-08-20T07:00:00.000+07:00",
        },
        "[ADM] Report CLI integration 20260731T102030000Z",
        "qc-user",
      ),
    ).toEqual({
      fields: {
        project: { key: "PC" },
        summary: "[ADM] Report CLI integration 20260731T102030000Z",
        description:
          "h2. Purpose\nLive integration fixture for the qc-report CLI.\n\nCleanup label: test-for-report-cli",
        issuetype: { name: "Story" },
        priority: { name: "P2 (High)" },
        assignee: { name: "qc-user" },
        reporter: { name: "qc-user" },
        labels: ["test-for-report-cli", "qc-user"],
        customfield_10100: 4833,
        customfield_10101: "PC-1383",
        customfield_10801: 1,
        customfield_11417: "2026-08-20",
        customfield_11418: "2026-08-21",
        customfield_12100: { value: "Sandbox_QC" },
        customfield_13710: { value: "Payment Platform" },
        customfield_13711: { value: "Payment Core" },
      },
    });
  });
});

describe("reportCliFixtureSummary", () => {
  test("adds a deterministic unique timestamp", () => {
    expect(
      reportCliFixtureSummary(new Date("2026-07-31T10:20:30.000Z")),
    ).toBe("[ADM] Report CLI integration 20260731T102030000Z");
  });
});
