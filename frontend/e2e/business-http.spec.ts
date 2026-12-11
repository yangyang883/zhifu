import { expect, test } from '@playwright/test'

const token = process.env.PATHPILOT_DEV_TOKEN

test('real workspace rejects a backend explicitly configured with mock AI', async ({page}) => {
  test.skip(!token || process.env.PATHPILOT_E2E_BACKEND !== 'mock','Start Uvicorn with SQLite and mock AI mode')
  await page.addInitScript(value => sessionStorage.setItem('pathpilot-dev-token',value),token!)
  await page.goto('/')
  const response = page.waitForResponse(r => r.url().endsWith('/api/chat/turn'))
  await page.locator('#chat-input').fill('请规划下学期')
  await page.getByRole('button',{name:'发送消息'}).click()
  expect((await (await response).json()).source).toBe('mock')
  await expect(page.getByRole('alert')).toContainText('后端正在使用演示模式')
  await expect(page.locator('.message.assistant, .plan-overview')).toHaveCount(0)
})

test('Qwen configuration failure stays visible without demo fallback', async ({page}) => {
  test.skip(!token || process.env.PATHPILOT_E2E_BACKEND !== 'qwen-unconfigured','Start Uvicorn in Qwen mode without a Qwen key')
  await page.addInitScript(value => {
    sessionStorage.setItem('pathpilot-dev-token', value)
    sessionStorage.setItem('pathpilot-mode','api')
  }, token!)
  await page.goto('/')
  await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:1})
  const response = page.waitForResponse(r => r.url().endsWith('/api/chat/turn'))
  await page.locator('#chat-input').fill('关系数据库的事务隔离是什么？')
  await page.getByRole('button',{name:'发送消息'}).click()
  expect((await response).status()).toBeGreaterThanOrEqual(500)
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('combobox',{name:'数据连接模式'})).toHaveValue('api')
  await expect(page.locator('.message.assistant, .plan-overview')).toHaveCount(0)
})
