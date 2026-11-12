import { describe, expect, test } from "bun:test";
import { hasPassedExecution } from "../src/testlink/api";
import type { ReportExecution, TestReport } from "../src/testlink/types";

function execution(build: string): ReportExecution {
  return {
    testcase: { name: "Verify report CLI" },
    testplan: { id: 292799 },
    environment: { build: { name: build } },
    status: "p",
  };
}

describe("hasPassedExecution", () => {
  test("finds an earlier QC execution after STG becomes the latest execution", () => {
    const report: TestReport = {
      testMatrix: [
        {
          testcase: { name: "Verify report CLI" },
          platformExecutions: { null: execution("PC-100 STG R") },
        },
      ],
      testEnvionments: {
        STG: { R: { "PC-100 STG R": { null: [execution("PC-100 STG R")] } } },
        QC: { R: { "PC-100 QC R": { null: [execution("PC-100 QC R")] } } },
      },
    };

    expect(
      hasPassedExecution(report, "Verify report CLI", "292799", "PC-100 QC R"),
    ).toBeTrue();
    expect(
      hasPassedExecution(report, "Verify report CLI", "292799", "PC-100 STG R"),
    ).toBeTrue();
  });

  test("does not use another test case's history", () => {
    const other = execution("PC-100 QC R");
    other.testcase = { name: "Another case" };
    const report: TestReport = {
      testMatrix: [{ testcase: { name: "Verify report CLI" } }],
      testEnvionments: {
        QC: { R: { "PC-100 QC R": { null: [other] } } },
      },
    };

    expect(
      hasPassedExecution(report, "Verify report CLI", "292799", "PC-100 QC R"),
    ).toBeFalse();
  });

  test("does not accept an unnamed execution from global history", () => {
    const unnamed = execution("PC-100 QC R");
    delete unnamed.testcase;
    const report: TestReport = {
      testMatrix: [{ testcase: { name: "Verify report CLI" } }],
      testEnvionments: {
        QC: { R: { "PC-100 QC R": { null: [unnamed] } } },
      },
    };

    expect(
      hasPassedExecution(report, "Verify report CLI", "292799", "PC-100 QC R"),
    ).toBeFalse();
  });
});
