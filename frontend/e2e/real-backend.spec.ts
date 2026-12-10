import { test, expect } from '@playwright/test'

const enabled = process.env.PATHPILOT_REAL_API === '1' && Boolean(process.env.PATHPILOT_DEV_TOKEN)
test.skip(!enabled, '仅在 PATHPILOT_REAL_API=1 且提供 PATHPILOT_DEV_TOKEN 时运行真实后端验收。')

test('D07 HTTP: planning, versioned updates and session restoration', async ({ page, context }, testInfo) => {
  test.setTimeout(600_000)
  const qwen = process.env.PATHPILOT_AI_MODE === 'qwen'
  const token = process.env.PATHPILOT_DEV_TOKEN!
  await context.addInitScript((value: string) => {
    sessionStorage.setItem('pathpilot-dev-token', value)
  }, token)

  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('api')
  const curriculumSelect = page.getByRole('combobox', { name: '培养方案' })
  await expect.poll(async () => curriculumSelect.locator('option').count()).toBeGreaterThan(1)
  await curriculumSelect.selectOption({ index: 1 })

  const evidence = []
  const prompts = qwen ? [
    '帮我规划下学期的课程，我希望尽量修18个学分。',
    '把目标学分改成15，其他要求保持不变。',
    '下学期必须修6到8个学分。',
    '改成必须修3个学分，其他条件保持不变。',
    '取消刚才的学分限制。',
    '随便看看。',
  ] : ['尽量修18学分', '改为12学分']
  let sessionId: string | undefined
  for (const [index, message] of prompts.entries()) {
    const reply = page.waitForResponse(r => r.url().endsWith('/api/chat/turn'), { timeout: 125_000 })
    await page.locator('#chat-input').fill(message)
    await page.getByRole('button', { name: '发送消息' }).click()
    const http = await reply
    expect(http.status()).toBe(200)
    const request = http.request()
    const sent = request.postDataJSON()
    sessionId ??= sent.session_id
    expect(sent.session_id).toBe(sessionId)
    const version = Number(request.headers()['x-state-version'])
    const data = await http.json()
    expect(data.source).toBe(qwen ? 'qwen' : 'mock')
    expect(data.status).toBe(qwen && index === 5 ? 'clarify' : 'ok')
    if (index < (qwen ? 5 : 2)) {
      expect(data.state_delta.length).toBeGreaterThan(0)
      expect(data.planning).toBeTruthy()
      await expect(page.locator('.session-meta').filter({ hasText: '当前状态版本' })).toContainText(String(version + 1))
      await expect(page.getByRole('button', { name: '正式确认（待接入）' })).toBeDisabled()
      if (data.planning.is_simulated) await expect(page.locator('.simulation-label')).toBeVisible()
    } else {
      await expect(page.locator('.message.assistant').last()).toContainText(data.clarification)
    }
    if (index < 2) {
      expect(data.state_delta).toEqual(expect.arrayContaining([
        expect.objectContaining({ target: 'goal.target_credits', value: index === 0 ? 18 : qwen ? 15 : 12 }),
      ]))
    }
    if (qwen && index >= 2 && index <= 4) {
      expect(data.state_delta).toEqual(expect.arrayContaining([
        expect.objectContaining(index === 4 ? { target: 'constraints.credit_bounds', operation: 'REMOVE' } : {
          target: 'constraints.credit_bounds', value: index === 2 ? { min_credits: 6, max_credits: 8 } : { min_credits: 3, max_credits: 3 },
        }),
      ]))
    }
    evidence.push({ message, http_status: http.status(), version_before: version,
      version_after: version + Number(data.state_delta.length > 0), source: data.source, status: data.status,
      state_delta: data.state_delta, planning: data.planning })
  }
  await testInfo.attach('turn-evidence', { body: JSON.stringify(evidence, null, 2), contentType: 'application/json' })
  await page.screenshot({ path: `test-results/d07-http-${qwen ? 'qwen' : 'mock'}.png`, fullPage: true })
  await page.reload()
  await expect(page.locator('.message.assistant')).toHaveCount(prompts.length)
  const reopened = await context.newPage()
  const restoredSession = reopened.waitForResponse(r => r.url().endsWith(`/api/sessions/${sessionId}`))
  await reopened.goto('/')
  expect((await restoredSession).status()).toBe(200)
  await expect(reopened.locator('.message.assistant')).toHaveCount(prompts.length)
})
