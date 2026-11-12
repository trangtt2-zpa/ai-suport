import { describe, expect, test } from "bun:test";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join, resolve } from "node:path";
import {
  ensureChromeProfileDirectory,
  expandHome,
  isTestLinkHeadless,
  parseProjectEnv,
  resolveQcCredentials,
} from "../src/shared/env";

describe("ensureChromeProfileDirectory", () => {
  test("creates a missing profile directory and its parents", () => {
    const root = mkdtempSync(join(tmpdir(), "qc-report-profile-"));
    const profile = join(root, "nested", "profile");

    try {
      ensureChromeProfileDirectory(profile);
      expect(existsSync(profile)).toBe(true);
      expect(() => ensureChromeProfileDirectory(profile)).not.toThrow();
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  test("reports a useful error when the profile path cannot be created", () => {
    const root = mkdtempSync(join(tmpdir(), "qc-report-profile-"));
    const file = join(root, "file");
    writeFileSync(file, "not a directory");

    try {
      expect(() => ensureChromeProfileDirectory(join(file, "profile"))).toThrow(
        `Could not create Chrome profile directory: ${join(file, "profile")}`,
      );
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
});

describe("parseProjectEnv", () => {
  test("parses values, quotes, comments, and embedded equals signs", () => {
    expect(
      parseProjectEnv(`
# QC credentials
QC_USER = tester
QC_PASS="secret=value"
EMPTY=
invalid line
`),
    ).toEqual({ QC_USER: "tester", QC_PASS: "secret=value", EMPTY: "" });
  });
});

describe("resolveQcCredentials", () => {
  test("uses only QC names and lets runtime values override the project file", () => {
    expect(
      resolveQcCredentials(
        { QC_USER: "runtime-user", QC_PASS: "runtime-pass" },
        {
          QC_USER: "file-user",
          QC_PASS: "file-pass",
          QC_OTP_SECRET: "file-otp",
          QC_JIRA_TOKEN: "file-token",
          USER: "legacy-user",
        },
      ),
    ).toEqual({
      username: "runtime-user",
      password: "runtime-pass",
      otpSecret: "file-otp",
      jiraToken: "file-token",
    });
  });
});

describe("expandHome", () => {
  test("expands home and relative paths", () => {
    expect(expandHome("~")).toBe(homedir());
    expect(expandHome("~/profiles/testlink")).toBe(
      resolve(homedir(), "profiles/testlink"),
    );
    expect(expandHome("relative/path")).toBe(resolve("relative/path"));
  });
});

describe("isTestLinkHeadless", () => {
  test("defaults to headless unless explicitly disabled", () => {
    const original = Bun.env.TESTLINK_HEADLESS;
    delete Bun.env.TESTLINK_HEADLESS;
    try {
      expect(isTestLinkHeadless(undefined)).toBe(true);
      expect(isTestLinkHeadless("true")).toBe(true);
      expect(isTestLinkHeadless("false")).toBe(false);
      expect(isTestLinkHeadless("FALSE")).toBe(false);
    } finally {
      if (original === undefined) delete Bun.env.TESTLINK_HEADLESS;
      else Bun.env.TESTLINK_HEADLESS = original;
    }
  });
});
