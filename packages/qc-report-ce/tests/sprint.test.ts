import { describe, expect, test } from "bun:test";
import { deriveSprint, normalizeSprint } from "../src/shared/sprint";

describe("normalizeSprint", () => {
  test.each([
    ["8B", "2026.08.B"],
    ["08.B", "2026.08.B"],
    ["2026.8.b", "2026.08.B"],
    ["Sprint 26.8.B", "2026.08.B"],
  ])("normalizes %s", (input, expected) => {
    expect(normalizeSprint(input, 2026)).toBe(expected);
  });

  test("rejects invalid values", () => {
    expect(() => normalizeSprint("iteration-eight", 2026)).toThrow(
      'Could not derive a sprint from "iteration-eight"',
    );
  });
});

describe("deriveSprint", () => {
  test("prefers the active Jira sprint", () => {
    expect(
      deriveSprint([
        "com.atlassian.greenhopper.service.sprint.Sprint@1[state=CLOSED,name=Sprint 26.07.B]",
        "com.atlassian.greenhopper.service.sprint.Sprint@2[state=ACTIVE,name=Sprint 26.08.A]",
      ]),
    ).toBe("2026.08.A");
  });
});
