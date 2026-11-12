import { describe, expect, test } from "bun:test";
import { parseSuitePath } from "../src/shared/suite-path";

describe("parseSuitePath", () => {
  test("splits on > and trims, keeping names that contain /", () => {
    expect(parseSuitePath(["PCPOP-1", "--suite=CXM & CSToolv4 > Thu hồi"])).toEqual([
      "CXM & CSToolv4",
      "Thu hồi",
    ]);
    expect(parseSuitePath(["--suite=ZPA/ZPI > Zalopay Chat > Chatbot"])).toEqual([
      "ZPA/ZPI",
      "Zalopay Chat",
      "Chatbot",
    ]);
  });

  test("returns empty when --suite is absent", () => {
    expect(parseSuitePath(["PCPOP-1", "--environment=QC"])).toEqual([]);
  });

  test("rejects an empty value or an empty segment", () => {
    expect(() => parseSuitePath(["--suite="])).toThrow("Missing suite path");
    expect(() => parseSuitePath(["--suite=A >  > B"])).toThrow("empty segment");
  });
});
