import type { Frame, Locator, Page } from "playwright";
import {
  ACTION_TIMEOUT,
  NAVIGATION_TIMEOUT,
  REPORT_TIMEOUT,
  SUITE_ROOT_PATH,
} from "../shared/config";
import { createOtp } from "../shared/otp";
import type { TestCaseRef } from "./types";

const PLAN_SELECT_TIMEOUT = 30_000;

async function openTestLinkPage(page: Page, url: string): Promise<void> {
  const response = await page.goto(url, {
    waitUntil: "domcontentloaded",
    timeout: NAVIGATION_TIMEOUT,
  });
  if (response && !response.ok()) {
    throw new Error(
      `TestLink returned HTTP ${response.status()} for ${url} (${await page.title()}).`,
    );
  }
}

export async function waitForFrame(
  page: Page,
  name: string,
  url?: RegExp,
): Promise<Frame> {
  const deadline = Date.now() + ACTION_TIMEOUT;
  while (Date.now() < deadline) {
    const frame = page
      .frames()
      .find(
        (candidate) =>
          candidate.name() === name && (!url || url.test(candidate.url())),
      );
    if (frame) return frame;
    await page.waitForTimeout(250);
  }
  throw new Error(
    `Timed out waiting for TestLink frame "${name}"${url ? ` at ${url}` : ""}.`,
  );
}

async function waitForFrameUrl(page: Page, url: RegExp): Promise<Frame> {
  const deadline = Date.now() + ACTION_TIMEOUT;
  while (Date.now() < deadline) {
    const frame = page.frames().find((candidate) => url.test(candidate.url()));
    if (frame) return frame;
    await page.waitForTimeout(250);
  }
  throw new Error(`Timed out waiting for TestLink frame at ${url}.`);
}

async function waitForPlanSelect(page: Page, planName: string): Promise<Locator> {
  const deadline = Date.now() + PLAN_SELECT_TIMEOUT;
  while (Date.now() < deadline) {
    for (const frame of page.frames()) {
      for (const select of await frame.locator("select").all()) {
        const option = select.locator("option", { hasText: planName });
        if (
          (await option.count()) > 0 &&
          (await option.first().textContent())?.trim() === planName
        ) {
          return select;
        }
      }
    }
    await page.waitForTimeout(250);
  }
  throw new Error(`Could not find test plan "${planName}".`);
}

export async function getHiddenOptionValue(
  select: Locator,
  label: string,
): Promise<string> {
  return select.evaluate((element, optionLabel) => {
    const htmlSelect = element as HTMLSelectElement;
    const option = [...htmlSelect.options].find(
      (candidate) => candidate.textContent?.trim() === optionLabel,
    );
    if (!option) throw new Error(`Option "${optionLabel}" was not found.`);
    return option.value;
  }, label);
}

async function selectHiddenOption(
  select: Locator,
  label: string,
): Promise<string> {
  const value = await getHiddenOptionValue(select, label);
  await select.evaluate((element, optionValue) => {
    const htmlSelect = element as HTMLSelectElement;
    if (htmlSelect.value !== optionValue) {
      htmlSelect.value = optionValue;
      htmlSelect.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }, value);
  return value;
}

export async function logInIfNeeded(
  page: Page,
  baseUrl: string,
  username: string,
  password: string,
  otpSecret: string,
): Promise<boolean> {
  await openTestLinkPage(page, `${baseUrl}/index.php`);

  const login = page.locator("#tl_login");
  if ((await login.count()) === 0) return false;

  for (let attempt = 0; attempt < 2; attempt += 1) {
    await login.fill(username);
    await page.locator("#tl_password").fill(`${password}${createOtp(otpSecret)}`);
    await page.locator("#tl_login_button").click();
    await page.waitForLoadState("domcontentloaded", {
      timeout: NAVIGATION_TIMEOUT,
    });
    await page.waitForTimeout(500);

    const rejected =
      page.url().includes("login.php") ||
      (await page.locator("#tl_login").count()) > 0;
    if (!rejected) return true;
    if (attempt === 0) {
      const nextOtpWindow = 30_000 - (Date.now() % 30_000) + 1_000;
      console.error(
        `[testlink] Login rejected; retrying with the next OTP in ${(nextOtpWindow / 1_000).toFixed(1)}s.`,
      );
      await page.waitForTimeout(nextOtpWindow);
    }
  }

  throw new Error(
    "TestLink rejected the configured username, password, or generated OTP twice.",
  );
}

export async function selectPlan(
  page: Page,
  baseUrl: string,
  planName: string,
): Promise<string> {
  await openTestLinkPage(page, `${baseUrl}/index.php`);
  const select = await waitForPlanSelect(page, planName);
  const planId = await selectHiddenOption(select, planName);
  await page.waitForTimeout(750);
  return planId;
}

export async function createOrReuseBuild(
  page: Page,
  baseUrl: string,
  planId: string,
  title: string,
  options: { allowCreate?: boolean } = {},
): Promise<"created" | "already-exists"> {
  const buildViewUrl = `${baseUrl}/lib/plan/buildView.php?tplan_id=${planId}`;
  await page.goto(buildViewUrl, {
    waitUntil: "domcontentloaded",
    timeout: NAVIGATION_TIMEOUT,
  });
  const buildFrame = await waitForFrameUrl(
    page,
    /\/lib\/plan\/buildView\.php/,
  );
  if ((await buildFrame.getByText(title, { exact: true }).count()) > 0) {
    return "already-exists";
  }
  // Bản CE: build do ce-ticket-test-flow (giai đoạn 0.4) tạo; báo cáo chỉ dùng lại, không tạo thêm.
  if (options.allowCreate === false) {
    throw new Error(
      `Build "${title}" does not exist on plan ${planId}. Create it first (ce-ticket-test-flow phase 0.4); this workflow only reuses builds.`,
    );
  }

  await buildFrame
    .locator(
      'input[name="create_build_top"], input[name="create_build_bottom"]',
    )
    .first()
    .click();
  await buildFrame.waitForURL(/\/lib\/plan\/buildEdit\.php/, {
    timeout: NAVIGATION_TIMEOUT,
  });
  await buildFrame
    .locator('input[name="build_name"], input[required]')
    .first()
    .fill(title);
  await buildFrame
    .getByRole("button", { name: "Create", exact: true })
    .click();
  await buildFrame.goto(buildViewUrl, {
    waitUntil: "domcontentloaded",
    timeout: NAVIGATION_TIMEOUT,
  });
  await buildFrame
    .getByText(title, { exact: true })
    .waitFor({ timeout: ACTION_TIMEOUT });
  return "created";
}

async function ensureTreeNodeExpanded(link: Locator): Promise<void> {
  const node = link.locator("xpath=ancestor::li[1]/div[1]");
  if ((await node.getAttribute("class"))?.includes("x-tree-node-expanded")) {
    return;
  }

  const toggle = node.locator(
    "xpath=.//img[contains(@class, 'x-tree-ec-icon')]",
  );
  await toggle.evaluate((element) => (element as HTMLElement).click());
  const deadline = Date.now() + ACTION_TIMEOUT;
  while (Date.now() < deadline) {
    if ((await node.getAttribute("class"))?.includes("x-tree-node-expanded")) {
      return;
    }
    await link.page().waitForTimeout(100);
  }
  throw new Error(
    `Could not expand TestLink tree node "${(await link.textContent())?.trim()}".`,
  );
}

async function expandUntilVisible(
  parent: Locator,
  child: Locator,
): Promise<void> {
  if ((await child.count()) === 0 || !(await child.isVisible())) {
    await ensureTreeNodeExpanded(parent);
    await child.waitFor({ timeout: ACTION_TIMEOUT });
  }
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Link trong cây TestLink có text đúng `name`, chấp nhận hậu tố đếm "(12)". */
function treeLink(tree: Frame, name: string): Locator {
  return tree
    .locator("a")
    .filter({ hasText: new RegExp(`^\\s*${escapeRegExp(name)}\\s*(\\(\\d+\\))?\\s*$`) })
    .first();
}

/**
 * Mở dần cây suite: project ZaloPay > SUITE_ROOT_PATH > suitePath, bấm vào suite cuối.
 * Bản CE chia suite theo tính năng (không theo năm như Payment Core).
 */
async function openSuite(
  page: Page,
  suitePath: string[],
): Promise<{ tree: Frame; suite: Locator; suiteId: string }> {
  if (suitePath.length === 0) {
    throw new Error("Suite path is empty. Pass --suite=\"Parent > Child\".");
  }
  const tree = await waitForFrame(page, "treeframe");
  let current = tree.getByRole("link", { name: /^ZaloPay/ }).first();
  for (const name of [...SUITE_ROOT_PATH, ...suitePath]) {
    const child = treeLink(tree, name);
    await expandUntilVisible(current, child);
    current = child;
  }

  const href = await current.getAttribute("href");
  const suiteId = href?.match(/ETS\((\d+)\)/)?.[1];
  if (!suiteId) {
    throw new Error(
      `Could not determine the TestLink ID for suite "${suitePath.join(" > ")}".`,
    );
  }
  await current.evaluate((element) => (element as HTMLElement).click());
  return { tree, suite: current, suiteId };
}

async function findTestCase(
  tree: Frame,
  title: string,
): Promise<TestCaseRef | null> {
  const links = tree.locator("a").filter({ hasText: title });
  for (let index = 0; index < (await links.count()); index += 1) {
    const link = links.nth(index);
    const text = (await link.textContent())?.trim() ?? "";
    if (!text.endsWith(title)) continue;
    const href = await link.getAttribute("href");
    const internalId = href?.match(/ET\((\d+)\)/)?.[1];
    if (!internalId) continue;
    return {
      title,
      internalId,
      externalId: text.match(/TEST-(\d+)/)?.[1],
    };
  }
  return null;
}

async function waitForTestCase(
  page: Page,
  title: string,
): Promise<TestCaseRef> {
  const deadline = Date.now() + REPORT_TIMEOUT;
  while (Date.now() < deadline) {
    const tree = page.frames().find((frame) => frame.name() === "treeframe");
    if (tree) {
      const testCase = await findTestCase(tree, title);
      if (testCase) return testCase;
    }
    await page.waitForTimeout(250);
  }
  throw new Error(
    `TestLink did not show the created test case "${title}" in the tree.`,
  );
}

export async function createOrReuseTestCase(
  page: Page,
  baseUrl: string,
  suitePath: string[],
  title: string,
  knownTestCase?: TestCaseRef,
): Promise<{
  status: "created" | "already-exists";
  testCase: TestCaseRef;
}> {
  if (knownTestCase) {
    return { status: "already-exists", testCase: knownTestCase };
  }

  await page.goto(`${baseUrl}/lib/general/frmWorkArea.php?feature=editTc`, {
    waitUntil: "domcontentloaded",
    timeout: NAVIGATION_TIMEOUT,
  });
  const { tree, suite, suiteId } = await openSuite(page, suitePath);
  await ensureTreeNodeExpanded(suite);
  let testCase = await findTestCase(tree, title);
  if (testCase) return { status: "already-exists", testCase };

  const detail = await waitForFrame(
    page,
    "workframe",
    new RegExp(`archiveData\\.php.*id=${suiteId}`),
  );
  await detail
    .getByRole("button", { name: "New Test Case", exact: true })
    .click();
  const editor = await waitForFrame(
    page,
    "workframe",
    /\/lib\/testcases\/tcEdit\.php/,
  );
  await editor.getByRole("textbox", { name: "Test Case Title" }).fill(title);
  await editor
    .getByRole("button", { name: "Create", exact: true })
    .first()
    .click();
  testCase = await waitForTestCase(page, title);
  return { status: "created", testCase };
}

async function findTestCaseRow(
  frame: Frame,
  title: string,
): Promise<Locator> {
  const row = frame.locator("tr").filter({ hasText: title }).first();
  await row.waitFor({ timeout: ACTION_TIMEOUT });
  return row;
}

export async function addTestCaseToPlan(
  page: Page,
  baseUrl: string,
  suitePath: string[],
  testCase: TestCaseRef,
): Promise<"added" | "already-linked"> {
  await page.goto(
    `${baseUrl}/lib/general/frmWorkArea.php?feature=planAddTC`,
    {
      waitUntil: "domcontentloaded",
      timeout: NAVIGATION_TIMEOUT,
    },
  );
  await openSuite(page, suitePath);
  let detail = await waitForFrame(
    page,
    "workframe",
    /\/lib\/plan\/planAddTC\.php/,
  );
  let row = await findTestCaseRow(detail, testCase.title);

  const versionSelect = row.locator(
    `select[name="tcversion_for_tcid[${testCase.internalId}]"]`,
  );
  if ((await versionSelect.count()) > 0) {
    testCase.versionId = await versionSelect.inputValue();
  }
  const linked = row.locator(
    `input[name="linked_version[${testCase.internalId}]"]`,
  );
  if ((await linked.count()) > 0) {
    testCase.versionId = await linked.inputValue();
    return "already-linked";
  }

  const checkbox = row.locator(
    `input[name^="achecked_tc[${testCase.internalId}]"]`,
  );
  if ((await checkbox.count()) === 0) {
    throw new Error(
      `Could not find the add checkbox for test case ${testCase.internalId}.`,
    );
  }
  const checked = detail.locator('input[name^="achecked_tc"]:checked');
  while ((await checked.count()) > 0) {
    await checked.first().uncheck({ force: true });
  }
  await checkbox.check({ force: true });
  await detail.locator('input[name="doAddRemove"]').click();

  await page.waitForTimeout(500);
  detail = await waitForFrame(
    page,
    "workframe",
    /\/lib\/plan\/planAddTC\.php/,
  );
  row = await findTestCaseRow(detail, testCase.title);
  const linkedAfterAdd = row.locator(
    `input[name="linked_version[${testCase.internalId}]"]`,
  );
  await linkedAfterAdd.waitFor({
    state: "attached",
    timeout: ACTION_TIMEOUT,
  });
  testCase.versionId = await linkedAfterAdd.inputValue();
  return "added";
}

export async function executePassed(
  page: Page,
  baseUrl: string,
  planId: string,
  buildTitle: string,
  testCase: TestCaseRef,
): Promise<void> {
  if (!testCase.versionId) {
    throw new Error(
      `Could not determine the version ID for test case ${testCase.internalId}.`,
    );
  }

  await page.goto(
    `${baseUrl}/lib/general/frmWorkArea.php?feature=executeTest`,
    {
      waitUntil: "domcontentloaded",
      timeout: NAVIGATION_TIMEOUT,
    },
  );
  const tree = await waitForFrame(
    page,
    "treeframe",
    /\/lib\/execute\/execNavigator\.php/,
  );
  const build = tree.locator('select[name="setting_build"]');
  const buildId = await getHiddenOptionValue(build, buildTitle);
  const detail = await waitForFrame(page, "workframe");
  const executionUrl = new URL("/lib/execute/execSetResults.php", baseUrl);
  executionUrl.search = new URLSearchParams({
    version_id: testCase.versionId,
    level: "testcase",
    id: testCase.internalId,
    tplan_id: planId,
    setting_build: buildId,
    setting_platform: "0",
    caller: "undefined",
  }).toString();
  await detail.goto(executionUrl.href, {
    waitUntil: "domcontentloaded",
    timeout: NAVIGATION_TIMEOUT,
  });
  await detail
    .getByText(`Build ${buildTitle}`, { exact: true })
    .waitFor({ timeout: ACTION_TIMEOUT });
  const passed = detail.getByRole("button", { name: "Passed", exact: true });
  await passed.waitFor({ state: "visible", timeout: ACTION_TIMEOUT });
  await passed.click();
  await detail
    .getByText("Passed", { exact: true })
    .first()
    .waitFor({ timeout: ACTION_TIMEOUT });
}

export function parseExecutionTestCaseLink(
  externalId: string,
  text: string,
  href: string,
): TestCaseRef | undefined {
  const match = href.match(/^javascript:ST\((\d+),(\d+)\)$/);
  const prefix = `${externalId}:`;
  if (!match || !text.startsWith(prefix)) return undefined;
  const numericExternalId = externalId.match(/^TEST-(\d+)$/)?.[1];
  if (!numericExternalId) return undefined;
  return {
    title: text.slice(prefix.length).trim(),
    internalId: match[1],
    externalId: numericExternalId,
    versionId: match[2],
  };
}

async function findExecutionTestCase(
  page: Page,
  tree: Frame,
  externalId: string,
): Promise<TestCaseRef | undefined> {
  const deadline = Date.now() + ACTION_TIMEOUT;
  while (Date.now() < deadline) {
    const links = tree.locator('a[href^="javascript:ST("]').filter({
      hasText: externalId,
    });
    for (let index = 0; index < (await links.count()); index += 1) {
      const link = links.nth(index);
      const testCase = parseExecutionTestCaseLink(
        externalId,
        (await link.textContent())?.trim() ?? "",
        (await link.getAttribute("href")) ?? "",
      );
      if (testCase) return testCase;
    }

    const collapsed = tree.locator("div.x-tree-node-collapsed").first();
    if ((await collapsed.count()) === 0) return undefined;
    const toggle = collapsed.locator("img.x-tree-ec-icon");
    await toggle.evaluate((element) => (element as HTMLElement).click());
    await page.waitForTimeout(250);
  }
  return undefined;
}

export async function resolveExecutionTestCase(
  page: Page,
  baseUrl: string,
  externalId: string,
): Promise<TestCaseRef> {
  await page.goto(
    `${baseUrl}/lib/general/frmWorkArea.php?feature=executeTest`,
    {
      waitUntil: "domcontentloaded",
      timeout: NAVIGATION_TIMEOUT,
    },
  );
  const tree = await waitForFrame(
    page,
    "treeframe",
    /\/lib\/execute\/execNavigator\.php/,
  );
  await tree.locator('input[name="filter_tc_id"]').fill(externalId);
  await tree.locator("#doUpdateTree").click();
  await tree
    .locator('input[name="filter_tc_id"]')
    .waitFor({ timeout: ACTION_TIMEOUT });

  const testCase = await findExecutionTestCase(page, tree, externalId);
  if (!testCase) {
    throw new Error(
      `Could not find ${externalId} in the selected TestLink test plan. Add it to the plan or choose another test case ID.`,
    );
  }
  return testCase;
}
