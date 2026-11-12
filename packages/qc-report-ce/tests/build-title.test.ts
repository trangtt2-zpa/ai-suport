import { describe, expect, test } from "bun:test";
import { buildTitleFor } from "../src/shared/config";

describe("buildTitleFor", () => {
  test("matches the names ce-ticket-test-flow creates in phase 0.4", () => {
    expect(buildTitleFor("PCPOP-163765", "QC")).toBe("PCPOP-163765 QC F");
    expect(buildTitleFor("PCPOP-163765", "STG")).toBe("PCPOP-163765 STG R");
    expect(buildTitleFor("PCPOP-163765", "PRD")).toBe("PCPOP-163765 PRD F");
  });
});
