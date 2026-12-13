import {test,expect} from '@playwright/test'
import {observeTurns,readTurn} from './readTurn'

test('chat fills several course records but only explicit approval updates the profile',async({page})=>{
  const url=process.env.PATHPILOT_INTAKE_E2E_URL
  test.skip(!url,'Requires isolated live Native API')
  test.setTimeout(240000)
  await observeTurns(page)
  await page.goto(url!)
  async function ask(text:string){
    await page.locator('#chat-input').fill(text)
    const pending=page.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:110000})
    await page.getByRole('button',{name:'发送消息'}).click()
    const result=await readTurn(await pending)
    expect(result.source).toBe('qwen')
    console.log(result.message.slice(0,180))
    return result
  }
  await ask('帮我填到档案里吧，程序设计基础我过了，考了85分，人工智能伦理与数据治理还在上。')
  const card=page.getByRole('form',{name:'核对修读记录'})
  await expect(card).toBeVisible()
  await expect(card.getByLabel('匹配课程').first()).toHaveValue('CMP330')
  await expect(card.getByLabel('匹配课程').last()).toHaveValue('AIT202')
  await expect(card.getByLabel('成绩')).toHaveValue('85')
  const workspace=async()=>page.evaluate(()=>fetch('/api/personal-workspace').then(r=>r.json()))
  expect((await workspace()).records).toHaveLength(0)
  await card.getByLabel('成绩').fill('86')
  await page.screenshot({path:test.info().outputPath('draft.png'),animations:'disabled'})
  await card.getByRole('button',{name:'确认保存 2 门课'}).click()
  await expect(page.getByText(/已保存到个人档案/)).toBeVisible()
  expect((await workspace()).records).toEqual(expect.arrayContaining([
    expect.objectContaining({code:'CMP330',status:'PASSED',grade:86}),
    expect.objectContaining({code:'AIT202',status:'IN_PROGRESS',grade:null})]))
  const next=await ask('我刚存的哪门课还在上？另一门最后保存的是多少分？')
  expect(next.message).toMatch(/AIT202|人工智能伦理与数据治理/)
  expect(next.message).toContain('86')
  expect(next.message).not.toMatch(/没.*存|补录|生成录入|85|误差|笔误|四舍五入/)
  await expect(page.locator('form.course-sheet')).toHaveCount(0)
})
