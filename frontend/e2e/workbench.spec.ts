import { test, expect } from '@playwright/test'

test('planning, memory confirmation and curriculum isolation', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('mock')
  await expect(page.getByRole('heading', { name: '每一步， 都朝着你的方向。' })).toBeVisible()
  await page.getByRole('button', { name: '规划下学期课程' }).click()
  await expect(page.locator('.message.assistant')).toHaveCount(1)
  await page.getByRole('button', { name: '对比', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByRole('button', { name: '关闭弹窗' }).click()
  await page.locator('#chat-input').fill('请记住以后不要安排早八')
  await page.getByRole('button', { name: '发送消息' }).click()
  await page.getByRole('button', { name: '保存到本机', exact: true }).click()
  await expect(page.getByText('已保存在本机演示区', { exact: true })).toBeVisible()
  await page.getByRole('combobox', { name: '培养方案', exact: true }).selectOption({ index: 2 })
  await expect(page.locator('.message')).toHaveCount(0)
  await expect(page.locator('.plan-overview')).toHaveCount(0)
  await page.getByRole('button', { name: /删除偏好/ }).click()
  await expect(page.locator('.memory-item')).toHaveCount(0)
})

test('mobile has no horizontal overflow and supports results tab', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('mock')
  await expect(page.locator('.mobile-tabs')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.locator('.mobile-tabs button').nth(1).click()
  await expect(page.locator('.plan-overview')).toBeVisible()
  await page.screenshot({ path: 'test-results/mobile.png', fullPage: true })
})

test('backend failure is visible without demo fallback', async ({ page }) => {
  await page.route('**/api/curricula', route => route.fulfill({
    status: 503,
    contentType: 'application/json',
    body: JSON.stringify({ message: '服务暂不可用' }),
  }))
  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('api')
  await expect(page.getByRole('alert')).toContainText('后端服务或隔离开发身份尚未就绪')
  await expect(page.locator('.plan-overview')).toHaveCount(0)
})

test('API clarification preserves the last result and stale versions stay view-only after reload', async ({ page }) => {
  const curriculum = {
    cohort: 2024,
    major_code: '080910T',
    program_track: 'none',
    curriculum_id: 'uibe-2024-080910T-none',
    curriculum_version: '1',
  }
  const curriculumValue = JSON.stringify([2024, '080910T', 'none', 'uibe-2024-080910T-none', '1'])
  let stateVersion = 0
  let turnCount = 0

  await page.route('**/api/curricula', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify([curriculum]),
  }))
  await page.route('**/api/sessions', async route => {
    expect(route.request().method()).toBe('POST')
    await route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({ session_id: 'session-member5', state_version: stateVersion }),
    })
  })
  await page.route('**/api/sessions/session-member5', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({ session_id: 'session-member5', state_version: stateVersion }),
  }))
  await page.route('**/api/chat/turn', async route => {
    turnCount += 1
    const suppliedVersion = route.request().headers()['x-state-version']
    if (turnCount === 1) {
      expect(suppliedVersion).toBe('0')
      stateVersion = 1
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          request_id: 'request-plan-1',
          session_id: 'session-member5',
          student_id: 'workflow-demo',
          status: 'ok',
          curriculum,
          coverage: 'PARTIAL',
          message: '规划求解已运行。',
          plans: [],
          issues: [],
          state_delta: [{ operation: 'ADD', target: 'goal.target_credits', value: 18, expected_version: 0 }],
          memory_candidates: [],
          source: 'qwen',
          audit: { curriculum, coverage: 'PARTIAL', rule_issues: [], simulated: false },
          planning: {
            request_id: 'request-plan-1',
            student_id: 'workflow-demo',
            curriculum,
            is_simulated: false,
            planning_status: 'OK',
            plan_candidates: [{
              candidate_id: 'candidate-18',
              label: '方案 A',
              course_codes: ['A101'],
              total_credits: 18,
              valid: true,
              has_unknown: false,
              hard_issues: [],
              is_simulated: false,
            }],
            errors: [],
            warnings: [],
          },
        }),
      })
    } else {
      expect(suppliedVersion).toBe('2')
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          request_id: 'request-clarify-2',
          session_id: 'session-member5',
          status: 'clarify',
          curriculum: null,
          coverage: 'PENDING',
          message: '请补充你希望执行的操作。',
          clarification: '请补充你希望执行的操作。',
          plans: [],
          issues: [],
          state_delta: [],
          memory_candidates: [],
          source: 'qwen',
          error: { code: 'INTENT_CLARIFICATION_REQUIRED', message: '请补充你希望执行的操作。' },
        }),
      })
    }
  })

  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('api')
  const curriculumSelect = page.getByRole('combobox', { name: '培养方案' })
  await expect(curriculumSelect.locator('option')).toHaveCount(2)
  await curriculumSelect.selectOption(curriculumValue)

  await page.locator('#chat-input').fill('请帮我规划下学期课程，尽量修18学分。')
  await page.getByRole('button', { name: '发送消息' }).click()
  await expect(page.locator('.plan-overview')).toContainText('18')
  await expect(page.locator('.message.assistant')).toHaveCount(1)

  // Simulate another authorized state change before the next turn.
  stateVersion = 2
  await page.locator('#chat-input').fill('请补充说明这个规划条件。')
  await page.getByRole('button', { name: '发送消息' }).click()
  await expect(page.locator('.message.assistant')).toHaveCount(2)
  await expect(page.locator('.message.assistant').last()).toContainText('请补充你希望执行的操作。')
  await expect(page.locator('.plan-overview')).toContainText('18')
  await expect(page.locator('.plan-overview')).toContainText('上一轮候选')
  await expect(page.locator('.field-note[role="status"]')).toContainText('候选生成时状态版本：1')
  await expect(page.locator('.field-note[role="status"]')).toContainText('当前会话状态版本：2')

  await page.reload()
  await expect(page.locator('.message.assistant')).toHaveCount(2)
  await expect(page.locator('.plan-overview')).toContainText('18')
  await expect(page.locator('.plan-overview')).toContainText('上一轮候选')

  for (const status of [502, 504]) {
    await page.route('**/api/chat/turn', route => route.fulfill({
      status,
      contentType: 'text/plain',
      body: 'Gateway failure',
    }), { times: 1 })
    await page.locator('#chat-input').fill('请重新求解。')
    await page.getByRole('button', { name: '发送消息' }).click()
    await expect(page.getByRole('alert')).toContainText(String(status))
    await expect(page.locator('.plan-overview')).toContainText('上一轮候选')
    await expect(page.getByRole('button', { name: '正式确认（待接入）' })).toBeDisabled()
  }
  await page.screenshot({ path: 'test-results/d07-gateway-stale.png', fullPage: true })
})

test('desktop preview', async ({ page }) => {
  await page.goto('/')
  await page.screenshot({ path: 'test-results/desktop.png', fullPage: true })
})

test('ultrawide workspace fills available width and college logo loads', async ({ page }) => {
  await page.setViewportSize({ width: 2560, height: 1440 })
  await page.goto('/')
  const logo = page.getByRole('img', { name: /人工智能与数据科学学院院徽/ })
  await expect(logo).toBeVisible()
  await expect.poll(() => logo.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  const board = await page.locator('.results-pane').boundingBox()
  expect(board!.x + board!.width).toBeGreaterThan(2535)
  const workspace = await page.locator('.workspace').boundingBox()
  const sidebar = await page.locator('.sidebar').boundingBox()
  expect(Math.abs(workspace!.x - sidebar!.width)).toBeLessThan(2)
  await page.screenshot({ path: 'test-results/ultrawide.png', fullPage: true })
})
