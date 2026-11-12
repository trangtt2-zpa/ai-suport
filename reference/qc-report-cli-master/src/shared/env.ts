import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { resolve } from "node:path";

export interface QcCredentials {
  username?: string;
  password?: string;
  otpSecret?: string;
  jiraToken?: string;
}

export function expandHome(path: string): string {
  if (path === "~") return homedir();
  if (path.startsWith("~/")) return resolve(homedir(), path.slice(2));
  return resolve(path);
}

export function ensureChromeProfileDirectory(path: string): void {
  try {
    mkdirSync(path, { recursive: true });
  } catch (error) {
    throw new Error(`Could not create Chrome profile directory: ${path}`, {
      cause: error,
    });
  }
}

export function isTestLinkHeadless(
  value = Bun.env.TESTLINK_HEADLESS,
): boolean {
  return value?.toLowerCase() !== "false";
}

export function parseProjectEnv(text: string): Record<string, string> {
  return Object.fromEntries(
    text
      .split(/\r?\n/)
      .filter((line) => line.trim() && !line.trimStart().startsWith("#"))
      .flatMap((line) => {
        const separator = line.indexOf("=");
        if (separator < 1) return [];
        const key = line.slice(0, separator).trim();
        const value = line
          .slice(separator + 1)
          .trim()
          .replace(/^(['"])(.*)\1$/, "$2");
        return [[key, value]];
      }),
  );
}

export function readProjectEnv(path = resolve(".env")): Record<string, string> {
  return existsSync(path) ? parseProjectEnv(readFileSync(path, "utf8")) : {};
}

export function resolveQcCredentials(
  runtimeEnv: Record<string, string | undefined>,
  projectEnv: Record<string, string>,
): QcCredentials {
  return {
    username: runtimeEnv.QC_USER ?? projectEnv.QC_USER,
    password: runtimeEnv.QC_PASS ?? projectEnv.QC_PASS,
    otpSecret: runtimeEnv.QC_OTP_SECRET ?? projectEnv.QC_OTP_SECRET,
    jiraToken: runtimeEnv.QC_JIRA_TOKEN ?? projectEnv.QC_JIRA_TOKEN,
  };
}

export function readQcCredentials(
  path = resolve(".env"),
  runtimeEnv: Record<string, string | undefined> = Bun.env,
): QcCredentials {
  return resolveQcCredentials(runtimeEnv, readProjectEnv(path));
}
