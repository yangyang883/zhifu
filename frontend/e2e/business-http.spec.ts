import { expect, test } from '@playwright/test'

const token = process.env.PATHPILOT_DEV_TOKEN

test('Vue → Uvicorn → SQLite restores scoped planning and shows audit separately', async ({page}) => {
  test.skip(!token || process.env.PATHPILOT_E2E_BACKEND !== 'mock','Start Uvicorn with SQLite and mock AI mode')
  await page.addInitScript(value => {
    sessionStorage.setItem('pathpilot-dev-token', value)
    sessionStorage.setItem('pathpilot-mode','api')
  }, token!)
  await page.goto('/')
  await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:1})
  const chat = async (text: string) => {
    const response = page.waitForResponse(r => r.url().endsWith('/api/chat/turn') && r.request().method()==='POST')
    await page.locator('#chat-input').fill(text)
    await page.getByRole('button',{name:'发送消息'}).click()
    const result = await response
    expect(result.ok()).toBe(true)
    await expect(page.getByText('正在等待回复…')).toHaveCount(0)
    await expect(page.getByRole('alert')).toHaveCount(0)
    return result.json()
  }
  const first = await chat('请规划下学期')
  expect(first.planning).toBeTruthy()
  expect(first.source).toBe('mock')
  await expect(page.getByText(/本轮结果 · 第/)).toBeVisible()
  await chat('改为12学分')
  await expect(page.getByText(/本轮结果 · 第/)).toBeVisible()
  await page.screenshot({path:'test-results/http-desktop.png',fullPage:true})
  await page.reload()
  await expect(page.getByText('已恢复服务器会话、可用看板和记忆。')).toBeVisible()
  await expect(page.getByText(/本轮结果 · 第/)).toBeVisible()
  const audit = await chat('查学分')
  if (first.curriculum.major_code === 'SIM-CS') {
    expect(audit.audit).toBeNull()
    expect(audit.issues.some((issue: {status: string}) => issue.status === 'UNKNOWN')).toBe(true)
    await expect(page.getByText('查看本轮规则和数据缺口').last()).toBeVisible()
  } else {
    expect(audit.audit).toBeTruthy()
    await page.reload()
    await expect(page.getByText('已恢复服务器会话、可用看板和记忆。')).toBeVisible()
    await expect(page.getByText(/历史结果 · 第/)).toBeVisible()
  }
  await expect(page.getByText(/历史结果 · 第/)).toBeVisible()
  await expect(page.getByRole('button',{name:'申请确认规划'})).toHaveCount(0)
  await page.setViewportSize({width:390,height:844})
  await page.getByRole('button',{name:'方案与学分'}).click()
  await expect(page.getByRole('heading',{name:'学分进度'})).toBeVisible()
  await page.screenshot({path:'test-results/http-mobile.png',fullPage:true})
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
