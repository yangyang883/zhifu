import { test, expect } from '@playwright/test'

const enabled = process.env.PATHPILOT_REAL_API === '1' && Boolean(process.env.PATHPILOT_DEV_TOKEN)
test.skip(!enabled, '仅在 PATHPILOT_REAL_API=1 且提供 PATHPILOT_DEV_TOKEN 时运行真实后端验收。')

test('real Qwen: 18 credits -> 15 credits -> refresh restores the same session', async ({ page }) => {
  const token = process.env.PATHPILOT_DEV_TOKEN!
  await page.addInitScript((value: string) => {
    sessionStorage.setItem('pathpilot-dev-token', value)
  }, token)

  await page.goto('/')
  await page.getByRole('combobox', { name: '数据连接模式' }).selectOption('api')
  const curriculumSelect = page.getByRole('combobox', { name: '培养方案' })
  await expect.poll(async () => curriculumSelect.locator('option').count()).toBeGreaterThan(1)
  await curriculumSelect.selectOption({ index: 1 })

  await page.locator('#chat-input').fill('请帮我规划下学期的课程，我希望尽量修18个学分。')
  await page.getByRole('button', { name: '发送消息' }).click()
  await expect(page.locator('.message.assistant').last().locator('.source-chip')).toHaveText('Qwen 回复', { timeout: 120_000 })
  await expect(page.locator('.plan-overview')).toBeVisible({ timeout: 120_000 })

  await page.locator('#chat-input').fill('改为15学分。')
  await page.getByRole('button', { name: '发送消息' }).click()
  await expect(page.locator('.message.assistant')).toHaveCount(2, { timeout: 120_000 })
  await expect(page.locator('.message.assistant').last().locator('.source-chip')).toHaveText('Qwen 回复', { timeout: 120_000 })
  await expect(page.locator('.plan-overview')).toBeVisible({ timeout: 120_000 })
  await expect(page.locator('.plan-overview')).not.toContainText('上一轮候选')

  await page.screenshot({ path: 'test-results/d07-real-qwen-desktop.png', fullPage: true })
  await page.reload()
  await expect(page.locator('.message.assistant')).toHaveCount(2)
  await expect(page.locator('.plan-overview')).toBeVisible()
})
