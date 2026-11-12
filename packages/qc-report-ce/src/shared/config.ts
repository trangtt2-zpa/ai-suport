// Bản CE (User Operation): plan theo sprint và cây suite theo tính năng (không theo năm như Payment Core).
export const PLAN_PREFIX = "[OPF][UO] - Regression - Sprint ";
// Gốc cây suite CE trong TestLink (dưới project ZaloPay); --suite là đường dẫn tương đối dưới gốc này.
// Hậu tố tên build theo môi trường — khớp quy ước CE khi tạo build ("<KEY> QC F", "<KEY> STG R", "<KEY> PRD F").
export const BUILD_SUFFIX = { QC: "F", STG: "R", PRD: "F" } as const;
/** Tên build đúng quy ước ce-ticket-test-flow 0.4 / webapp create_build_triplet: "<KEY> QC F", "<KEY> STG R", "<KEY> PRD F". */
export function buildTitleFor(ticket: string, environment: keyof typeof BUILD_SUFFIX): string {
  return `${ticket} ${environment} ${BUILD_SUFFIX[environment]}`;
}
export const SUITE_ROOT_PATH = ["Zalopay 2025", "63 ES Product - Customer Experience"];
export const DEFAULT_TESTLINK_URL = "https://testlink.zalopay.vn";
export const DEFAULT_JIRA_URL = "https://jira.zalopay.vn";
export const DEFAULT_USER_DATA_DIR = "~/.cache/chrome-devtools-mcp/qc-report";
export const DEFAULT_CHROME_EXECUTABLE =
  "~/.agent-browser/browsers/chrome-151.0.7922.34/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing";
export const ACTION_TIMEOUT = 300_000;
export const REPORT_TIMEOUT = 60_000;
export const NAVIGATION_TIMEOUT = 300_000;
export const READY_FOR_TESTING_QC = "Ready For Testing QC";
