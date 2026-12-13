import {test,expect} from '@playwright/test'
import {observeTurns,readTurn} from './readTurn'

test('a loose list and a group follow-up keep unresolved entries',async({page})=>{
  const url=process.env.PATHPILOT_INTAKE_E2E_URL
  test.skip(!url,'Requires fresh synthetic 2024 student')
  test.setTimeout(240000)
  await page.setViewportSize({width:1600,height:1700})
  await observeTurns(page)
  await page.goto(url!)
  async function ask(text:string){
    await page.locator('#chat-input').fill(text)
    const pending=page.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:110000})
    await page.getByRole('button',{name:'发送消息'}).click()
    const result=await readTurn(await pending)
    expect(result.source).toBe('qwen')
    console.log(result.message.slice(0,160))
  }
  await ask('高等数学1，高等数学2，商务英语1，商务英语2，线性代数，随机过程，我是人工智能专业的学生')
  const card=page.getByRole('form',{name:'核对修读记录'})
  await expect(card.locator('fieldset')).toHaveCount(6)
  const values=(name:string)=>card.getByLabel(name).evaluateAll(els=>els.map(el=>(el as HTMLSelectElement).value))
  await expect.poll(()=>values('匹配课程')).toEqual(['MAT108','MAT109','','','CMP104','CMP226'])
  expect(await values('修读情况')).toEqual(Array(6).fill('UNKNOWN'))
  await ask('这几门我都过了')
  await expect.poll(()=>values('修读情况')).toEqual(Array(6).fill('PASSED'))
  const workspace=async()=>page.evaluate(()=>fetch('/api/personal-workspace').then(r=>r.json()))
  expect((await workspace()).records).toHaveLength(0)
  await card.screenshot({path:test.info().outputPath('matched.png')})
  await card.getByRole('button',{name:'确认保存 4 门课'}).click()
  await expect(card.locator('fieldset')).toHaveCount(2)
  expect((await workspace()).records).toHaveLength(4)
})
