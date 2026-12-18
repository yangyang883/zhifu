import {readTurn,observeTurns} from './readTurn'
import {expect,test,type Page} from '@playwright/test'

test('intake and confirmed preferences survive a fresh browser session',async({page,browser})=>{
  const url=process.env.PATHPILOT_INTAKE_E2E_URL
  test.skip(!url,'Requires a fresh isolated database and real Qwen')
  test.setTimeout(360000)
  async function ask(p:Page,question:string){
    if(!await p.locator('#chat-input').isVisible())await p.getByRole('button',{name:'规划对话',exact:true}).first().click()
    await p.locator('#chat-input').fill(question)
    const pending=p.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:115000})
    await p.getByRole('button',{name:'发送消息'}).click()
    const response=await pending
    expect(response.status()).toBe(200)
    return readTurn(response)
  }
  await observeTurns(page)
  await page.goto(url!)
  const card=page.getByRole('region',{name:'你已经学完哪些课？'})
  const course=card.getByRole('checkbox').first()
  await expect(course).toBeVisible()
  const code=await course.inputValue()
  await card.getByRole('searchbox').fill(code)
  await course.check()
  await page.screenshot({animations:'disabled',path:test.info().outputPath('course-intake.png')})
  await card.getByRole('button',{name:/保存已选课程/}).click()
  await expect(page.getByText('已保存 1 门自报已通过课程，可在学业档案中修改。')).toBeVisible()
  const record=await ask(page,'我刚在学业档案里录入了哪门已通过的课？告诉我代码，顺便给一个复习建议。')
  expect(record.source).toBe('qwen')
  expect(record.message).toContain(code)
  expect(record.planning).toBeFalsy()
  const followup=await ask(page,'把刚才那条复习建议改成今晚十分钟就能做的事，接着上文说，最多两句话。')
  expect(followup.source).toBe('qwen')
  expect(followup.status).toBe('ok')
  expect(followup.planning).toBeFalsy()
  expect(followup.message.split('部分陈述')[0].trim()).not.toMatch(/[：:]\**$/)
  console.log('追问回答',followup.message.slice(0,180))
  const proposal=await ask(page,'以后每学期我倾向修16学分左右，请记住这个长期偏好。')
  expect(proposal.memory_candidates?.length || proposal.intent?.business_action).toBeTruthy()
  await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
  const authorize=page.getByRole('button',{name:/授权记忆操作/}).last()
  if(!await authorize.isVisible()){
    await page.getByRole('button',{name:'申请确认',exact:true}).last().click()
  }
  await authorize.click()
  await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
  await expect(page.locator('.memory-item').filter({hasText:'已确认'}).first()).toBeVisible()
  const fresh=await browser.newContext()
  try {
    const next=await fresh.newPage()
    await observeTurns(next)
    await next.goto(url!)
    const answer=await ask(next,'我已经确认的长期学分偏好是什么？用一句话回答就好。')
    expect(answer.source).toBe('qwen')
    expect(answer.message).toContain('16')
    expect(answer.planning).toBeFalsy()
    expect(answer.memory_candidates || []).toHaveLength(0)
  } finally {await fresh.close()}
})
