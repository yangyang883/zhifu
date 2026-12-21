import {test,expect} from '@playwright/test'

test('saved conversations reopen after starting a new chat and refreshing',async({page})=>{
  const curriculum={cohort:2024,major_code:'DEMO-AI',program_track:'standard',curriculum_id:'demo-ai-2024',curriculum_version:'demo-v1'}
  const messages=[{id:'u',role:'user',text:'下学期怎么选课？'},
    {id:'a',role:'assistant',text:'优先查看还没有修读的课程。'}]
  await page.addInitScript(()=>localStorage.setItem('pathpilot-auth-user',JSON.stringify({
    account:'2024080901',name:'体验同学',mode:'demo',loggedInAt:'2026-12-20T00:00:00Z'})))
  await page.route(url=>url.pathname.startsWith('/api/'),async route=>{
    const path=new URL(route.request().url()).pathname
    let data:unknown={}
    if(path==='/api/curricula')data=[curriculum]
    else if(path==='/api/sessions' && route.request().method()==='POST')data={session_id:'new',state_version:0}
    else if(path==='/api/sessions')data=[{session_id:'old',title:messages[0]!.text,message_count:2,updated_at:'2026-12-20'}]
    else if(path.startsWith('/api/sessions/')){
      const id=path.split('/').at(-1)
      data={session_id:id,state_version:0,revision:id==='old'?1:0,curriculum,
        result:null,memories:[],messages:id==='old'?messages:[]}
    }else return route.fulfill({status:503,json:{message:'此测试只验证历史对话'}})
    await route.fulfill({json:data})
  })
  await page.goto('/?mode=api')
  await expect(page.locator('.message.assistant')).toContainText(messages[1]!.text)
  await page.getByRole('button',{name:/新建学业规划/}).click()
  await expect(page.locator('.message')).toHaveCount(0)
  await page.getByRole('button',{name:/下学期怎么选课.*条消息/}).click()
  await expect(page.locator('.message.assistant')).toContainText(messages[1]!.text)
  await page.reload()
  await expect(page.locator('.message.assistant')).toContainText(messages[1]!.text)
  await expect(page.locator('.history-item.active')).toHaveCount(1)
  await page.screenshot({path:'test-results/chat-history.png',fullPage:true})
})
