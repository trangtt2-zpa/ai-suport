import type { TargetEnvironment } from "../testlink/types";

const TEST_CASE_OPTION = /^--test-cases?=(.*)$/i;

export function isTestCaseIdArgument(value: string): boolean {
  return /^--test-cases?(?:=|$)/i.test(value);
}

export function parseAdditionalTestCaseIds(
  args: string[],
  environment: TargetEnvironment,
): string[] {
  const ids = args.flatMap((argument) => {
    if (!isTestCaseIdArgument(argument)) return [];
    const value = argument.match(TEST_CASE_OPTION)?.[1];
    if (!value) {
      throw new Error(
        'Missing test case ID. Example: --test-case=TEST-134000',
      );
    }
    return value.split(",").map((entry) => entry.trim());
  });

  const normalized = ids.map((id) => {
    const number = id.replace(/^TEST-/i, "");
    if (!/^[1-9]\d*$/.test(number)) {
      throw new Error(
        `Invalid TestLink test case ID "${id}". Expected TEST-134000 or 134000.`,
      );
    }
    return `TEST-${number}`;
  });

  // Bản CE: QC cũng nhận --test-case — chạy thêm các case có sẵn bên cạnh case tạo từ summary ticket.
  void environment;
  return [...new Set(normalized)];
}

export function usesExplicitTestCaseSelection(
  environment: TargetEnvironment,
  testCaseIds: string[],
): boolean {
  return environment !== "QC" && testCaseIds.length > 0;
}
