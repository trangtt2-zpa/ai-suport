import { describe, expect, test } from "bun:test";
import {
  parseAdditionalTestCaseIds,
  usesExplicitTestCaseSelection,
} from "../src/shared/test-case-ids";
import { parseExecutionTestCaseLink } from "../src/testlink/browser";

describe("parseAdditionalTestCaseIds", () => {
  test("accepts repeated, comma-separated, and numeric IDs", () => {
    expect(
      parseAdditionalTestCaseIds(
        [
          "--test-case=TEST-134000",
          "--test-cases=134001,TEST-134002",
          "--test-case=test-134000",
        ],
        "PRD",
      ),
    ).toEqual(["TEST-134000", "TEST-134001", "TEST-134002"]);
  });

  test("rejects invalid IDs", () => {
    expect(() =>
      parseAdditionalTestCaseIds(["--test-case=ABC-1"], "STG"),
    ).toThrow("Invalid TestLink test case ID");
  });

  test("CE fork: QC accepts extra test cases next to the Jira-derived one", () => {
    expect(
      parseAdditionalTestCaseIds(["--test-case=TEST-134000"], "QC"),
    ).toEqual(["TEST-134000"]);
  });
});

describe("usesExplicitTestCaseSelection", () => {
  test("uses IDs instead of the Jira-derived title for STG and PRD", () => {
    expect(usesExplicitTestCaseSelection("STG", ["TEST-134000"])).toBeTrue();
    expect(usesExplicitTestCaseSelection("PRD", ["TEST-134000"])).toBeTrue();
    expect(usesExplicitTestCaseSelection("PRD", [])).toBeFalse();
    expect(usesExplicitTestCaseSelection("QC", ["TEST-134000"])).toBeFalse();
  });
});

describe("parseExecutionTestCaseLink", () => {
  test("extracts TestLink internal and version IDs", () => {
    expect(
      parseExecutionTestCaseLink(
        "TEST-141718",
        "TEST-141718:Verify gRPC connections",
        "javascript:ST(292819,292820)",
      ),
    ).toEqual({
      title: "Verify gRPC connections",
      internalId: "292819",
      externalId: "141718",
      versionId: "292820",
    });
  });
});
