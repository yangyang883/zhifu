// Run with the API and frontend active. Uses a synthetic timetable and a new account.
import { chromium } from "@playwright/test";
import { strict as assert } from "node:assert";
import { resolve } from "node:path";
import { spawn } from "node:child_process";

const serving = !process.env.STUDENT_TEST_URL;
const url = process.env.STUDENT_TEST_URL || "http://127.0.0.1:5198";
const children = serving
  ? [
      spawn(
        resolve("../.venv/Scripts/python.exe"),
        ["-m", "uvicorn", "backend.app.student_http:app", "--port", "8028"],
        {
          cwd: resolve(".."),
          windowsHide: true,
          env: {
            ...process.env,
            PATHPILOT_OCR_MODE: "local",
            PATHPILOT_DEV_DB: resolve(
              "../.venv/browser-" + Date.now() + ".sqlite",
            ),
          },
          stdio: "inherit",
        },
      ),
      spawn(
        process.execPath,
        [
          "node_modules/vite/bin/vite.js",
          "--host",
          "127.0.0.1",
          "--port",
          "5198",
          "--strictPort",
        ],
        {
          cwd: resolve("."),
          windowsHide: true,
          env: {
            ...process.env,
            PATHPILOT_PROXY_TARGET: "http://127.0.0.1:8028",
          },
          stdio: "inherit",
        },
      ),
    ]
  : [];

const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1400, height: 900 },
  });
  page.setDefaultTimeout(20000);
  const username = `qa-${Date.now()}`;
  for (let i = 0; i < 60; i++) {
    try {
      if ((await fetch(url + "/api/health")).ok) break;
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  await page.goto(url);
  await page.getByRole("button", { name: "注册", exact: true }).click();
  await page.getByLabel("怎么称呼你").fill("测试同学");
  await page.getByLabel("用户名", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill("Student-test-921");
  await page.getByLabel("确认密码").fill("Student-test-921");
  await page.getByLabel("入学年份").selectOption("2024");
  await page
    .getByLabel("专业 / 培养项目")
    .selectOption("uibe-2024-080910T-none");
  await page.getByRole("button", { name: "注册并开始" }).click();
  await page.getByRole("button", { name: "导入课程", exact: true }).click();
  await page
    .locator("input[type=file]")
    .setInputFiles(
      resolve(
        process.env.TIMETABLE_IMAGE ||
          "../tests/fixtures-student-timetable.png",
      ),
    );
  await page.locator(".student-checkbox input").check();
  await page.getByRole("button", { name: "开始识别" }).click();
  await page
    .getByRole("heading", { name: "核对识别结果" })
    .waitFor({ timeout: 110000 });
  await page.getByLabel("批量设置已勾选课程").selectOption("PASSED");
  await page.getByRole("button", { name: "应用状态" }).click();
  await page.getByRole("button", { name: "确认导入 2 门课程" }).click();
  await page.getByText("已保存 2 门课程，学分进度已更新。").waitFor();
  assert.match(await page.locator(".credit-numbers").innerText(), /已通过\s*5/);
  await page.getByRole("button", { name: "查看模块明细" }).first().click();
  await page.getByRole("heading", { name: "通识课程 · 细分要求" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.getByRole("button", { name: "打开导航" }).click();
  await page.getByRole("button", { name: "我的课程", exact: true }).click();
  await page.locator("tbody tr").first().waitFor();
  assert.equal(await page.locator("tbody tr").count(), 2);
  console.log(
    "Browser passed: registration, image upload, actual OCR, confirmation, 5 credits, module detail and mobile navigation.",
  );
} finally {
  await browser.close();
  for (const child of children) child.kill();
}
