import { describe, expect, test } from "bun:test";
import { createOtp } from "../src/shared/otp";

const RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ";

describe("createOtp", () => {
  test.each([
    [59_000, "287082"],
    [1_111_111_109_000, "081804"],
  ])("generates a six-digit TOTP at %d", (timestamp, expected) => {
    expect(createOtp(RFC_SECRET, timestamp)).toBe(expected);
  });

  test("requires a valid configured secret", () => {
    expect(() => createOtp(undefined)).toThrow("OTP secret is not configured");
    expect(() => createOtp("not-base32!")).toThrow("valid Base32");
  });
});
