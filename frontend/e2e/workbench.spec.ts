import { test, expect, type Page } from '@playwright/test'
async function openDemo(page:Page) {
 await page.goto('/?mode=mock')
}
test('planning, memory confirmation and curriculum isolation',async({page})=>{
 await openDemo(page);await expect(page.getByRole('heading',{name:'你好，今天想聊聊你的学业吗？'})).toBeVisible()
 await expect(page.locator('.results-pane')).toBeHidden()
 await page.getByRole('button',{name:/制定学期规划/}).click();await expect(page.locator('.message.assistant')).toHaveCount(1)
 await page.getByRole('button',{name:'我的规划看板',exact:true}).click();await expect(page.locator('.plan-overview')).toBeVisible()
 await page.getByRole('button',{name:'对比',exact:true}).click();await expect(page.getByRole('dialog')).toBeVisible();await page.getByRole('button',{name:'关闭弹窗'}).click()
 await expect(page.locator('.results-pane')).toBeVisible()
 await page.getByRole('button',{name:'试存演示偏好'}).click();await page.getByRole('button',{name:'保存到本机',exact:true}).click();await expect(page.getByText('已保存在本机演示区',{exact:true})).toBeVisible()
 await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:2});await expect(page.locator('.message')).toHaveCount(0);await expect(page.locator('.plan-overview')).toHaveCount(0)
 await expect(page.locator('.chat-pane')).toBeVisible()
 await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
 await page.getByRole('button',{name:/删除偏好/}).click();await expect(page.locator('.memory-item')).toHaveCount(0)
})
test('mobile has no horizontal overflow and supports results tab',async({page})=>{
 await page.setViewportSize({width:390,height:844});await openDemo(page);await expect(page.locator('.mobile-tabs')).toBeVisible()
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
 await page.locator('.mobile-tabs button').nth(1).click();await expect(page.locator('.plan-overview')).toBeVisible()
 await page.screenshot({path:'test-results/mobile.png',fullPage:true})
})
test('backend failure is visible without demo fallback',async({page})=>{
 await page.route('**/api/curricula',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({message:'服务暂不可用'})}));await page.goto('/');await expect(page.getByRole('combobox',{name:'数据连接模式'})).toHaveCount(0);await expect(page.getByRole('alert')).toContainText('服务暂不可用');await expect(page.locator('.plan-overview')).toHaveCount(0)
})
test('free-form questions in demo leave the existing sample plan intact',async({page})=>{
 await openDemo(page)
 const before=await page.locator('.plan-overview').textContent()
 await page.locator('#chat-input').fill('事务隔离级别有什么区别？')
 await page.getByRole('button',{name:'发送消息'}).click()
 await expect(page.locator('.message.assistant')).toContainText('开放式课程、选课和职业咨询需要连接真实后端')
 await expect.poll(()=>page.locator('.plan-overview').textContent()).toBe(before)
})
test('desktop preview',async({page})=>{await page.goto('/');await page.screenshot({path:'test-results/desktop.png',fullPage:true})})
test('ultrawide workspace fills available width and college logo loads',async({page})=>{
 await page.setViewportSize({width:2560,height:1440});await page.goto('/')
 const logo=page.getByRole('img',{name:/人工智能与数据科学学院院徽/});await expect(logo).toBeVisible()
 await expect.poll(()=>logo.evaluate((img:HTMLImageElement)=>img.naturalWidth)).toBeGreaterThan(0)
 const workspace=await page.locator('.workspace').boundingBox();const sidebar=await page.locator('.sidebar').boundingBox();expect(Math.abs(workspace!.x-sidebar!.width)).toBeLessThan(2)
 await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
 const board=await page.locator('.results-pane').boundingBox();expect(board!.x+board!.width).toBeGreaterThan(2500)
 await page.screenshot({path:'test-results/ultrawide.png',fullPage:true})
})

test('a delayed response cannot populate a different curriculum', async ({page}) => {
 const first = {cohort:2025,major_code:'080910T',program_track:'none',curriculum_id:'first',curriculum_version:'1'}
 const second = {...first,curriculum_id:'second'}
 await page.route('**/api/curricula', route => route.fulfill({json:[first, second]}))
 await page.route('**/api/sessions', route => route.fulfill({status:201,json:{session_id:'first-session',state_version:0}}))
 let releaseResponse!: () => void
 const responseReady = new Promise<void>(resolve => { releaseResponse = resolve })
 await page.route('**/api/chat/turn', async route => {
   await responseReady
   await route.fulfill({json:{request_id:'old-turn',session_id:'first-session',status:'ok',message:'上一培养方案回复',
     source:'qwen',coverage:'PARTIAL',curriculum:first,plans:[],issues:[],state_delta:[],memory_candidates:[]}})
 })
 await page.goto('/')
 const curriculum = page.getByRole('combobox',{name:'培养方案',exact:true})
 await curriculum.selectOption({index:1})
 await page.locator('#chat-input').fill('请规划')
 const sent = page.waitForRequest('**/api/chat/turn')
 await page.getByRole('button',{name:'发送消息'}).click()
 await sent
 await curriculum.selectOption({index:2})
 const received = page.waitForResponse('**/api/chat/turn')
 releaseResponse()
 await received
 await expect(page.locator('.message.assistant')).toHaveCount(0)
 await expect(page.locator('.plan-overview')).toHaveCount(0)
})

test('trusted switch receipt replaces the old session after authorization', async ({page}) => {
 const first={cohort:2025,major_code:'080910T',program_track:'none',curriculum_id:'first',curriculum_version:'1'}
 const second={...first,major_code:'080717T',curriculum_id:'second'}
 const token='确认 '+ 'a'.repeat(32)
 let posted=0
 await page.route('**/api/curricula',route=>route.fulfill({json:[first]}))
 await page.route('**/api/sessions',route=>route.fulfill({status:201,json:{session_id:'first-session',state_version:0}}))
 await page.route('**/api/sessions/*',route=>{
   const switched=route.request().url().endsWith('second-session')
   return route.fulfill({json:{session_id:switched?'second-session':'first-session',curriculum:switched?second:first,
     state_version:switched?1:0,revision:0,result:null,memories:[]}})
 })
 await page.route('**/api/chat/turn',route=>{
   posted++
   const request=route.request().postDataJSON()
   if(posted===2) expect(request.message).toBe(token)
   return route.fulfill({json:{request_id:'switch-'+posted,status:'ok',coverage:'PENDING',
     session_id:posted===1?'first-session':'second-session',curriculum:posted===1?first:second,
     source:posted===1?'qwen':'system',message:posted===1?'请回复「'+token+'」授权本次正式操作。':'已切换培养方案。',
     intent:posted===1?{business_action:{action:'SWITCH_CURRICULUM',curriculum:second}}:null,
     plans:[],issues:[],state_delta:[],memory_candidates:[]}})
 })
 await page.goto('/')
 await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:1})
 await page.locator('#chat-input').fill('申请切换到人工智能')
 await page.getByRole('button',{name:'发送消息'}).click()
 await page.getByRole('button',{name:'授权正式操作'}).click()
 await expect(page.locator('.message.assistant')).toContainText('已切换培养方案。')
 await expect(page.getByRole('combobox',{name:'培养方案',exact:true}).locator('option:checked')).toContainText('080717T')
 expect(await page.evaluate(()=>JSON.stringify(sessionStorage).includes('second-session'))).toBe(true)
 expect(await page.locator('.plan-overview').count()).toBe(0)
})

test('default mode recovers from missing token and sends open consultation to HTTP',async({page})=>{
 const key={cohort:2025,major_code:'080910T',program_track:'none',curriculum_id:'real',curriculum_version:'1'}
 const session={session_id:'session',state_version:0,curriculum:key,revision:1,result:null,memories:[]}
 await page.route('**/api/curricula',route=>route.request().headers().authorization
   ? route.fulfill({json:[key]}) : route.fulfill({status:401,json:{detail:'Development bearer token required'}}))
 await page.route('**/api/sessions',route=>route.fulfill({status:201,json:session}))
 await page.route('**/api/sessions/session',route=>route.fulfill({json:session}))
 let replies=0
 await page.route('**/api/chat/turn',route=>{
   replies++
   expect(route.request().headers()['x-state-version']).toBe('0')
   if(replies===2) return route.fulfill({status:503,json:{message:'Qwen 服务因账号账务状态不可用。'}})
   if(replies===3) return route.fulfill({status:504,contentType:'text/plain',body:'Gateway Timeout'})
   return route.fulfill({json:{request_id:'turn-1',session_id:'session',status:'ok',source:'qwen',
     curriculum:key,coverage:'PENDING',message:'请先明确目标，再结合课程要求取舍。',plans:[],issues:[],
     state_delta:[],memory_candidates:[],planning:null,audit:null}})
 })
 await page.goto('/')
 await expect(page.getByRole('combobox',{name:'数据连接模式'})).toHaveCount(0)
 await page.getByLabel('开发访问令牌').fill('fixture-token')
 await page.getByRole('button',{name:'连接业务后端'}).click()
 await expect(page.getByRole('combobox',{name:'培养方案',exact:true}).locator('option:checked')).toContainText('080910T')
 await page.locator('#chat-input').fill('想兼顾学业和科研，从哪里开始？')
 await page.getByRole('button',{name:'发送消息'}).click()
 await expect(page.locator('.message.assistant')).toContainText('智能回答')
 await expect(page.locator('.plan-overview')).toHaveCount(0)
 await page.locator('#chat-input').fill('如果时间有限呢？')
 await page.getByRole('button',{name:'发送消息'}).click()
 await expect(page.getByRole('alert')).toContainText('账号账务状态不可用')
 await expect(page.locator('.message.assistant')).toHaveCount(1)
 await expect(page.locator('.plan-overview')).toHaveCount(0)
 await page.locator('#chat-input').fill('再试一次')
 await page.getByRole('button',{name:'发送消息'}).click()
 await expect(page.getByRole('alert')).toContainText('网关等待后端超时')
 await expect(page.locator('.message.assistant')).toHaveCount(1)
 await expect(page.getByRole('combobox',{name:'数据连接模式'})).toHaveCount(0)
 await expect(page.getByRole('button',{name:'我的规划看板',exact:true})).toBeVisible()
})

test('RC4 answer renders Markdown and evidence with raw HTML and unsafe links disabled', async ({page}) => {
 const curriculum={cohort:2024,major_code:'080910T',program_track:'none',curriculum_id:'official',curriculum_version:'1'}
 await page.route('**/api/curricula',route=>route.fulfill({json:[curriculum]}))
 await page.route('**/api/sessions',route=>route.fulfill({status:201,json:{session_id:'one',state_version:0}}))
 await page.route('**/api/sessions/one',route=>route.fulfill({json:{session_id:'one',state_version:0,revision:1,curriculum,
   result:null,memories:[]}}))
 await page.route('**/api/chat/turn',route=>route.fulfill({json:{
   request_id:'safe',source:'qwen',status:'ok',coverage:'PARTIAL',curriculum,session_id:'one',student_id:'student',
   message:'## 选课建议\n\n**先学基础**。<img src=x onerror=alert(1)> [unsafe](javascript:alert%281%29)\n\n相关课程\n数据库系统（DB101） · 3 学分\n\n官方来源\n[1] 培养方案.pdf · 第 12 页',
   plans:[],issues:[],state_delta:[],memory_candidates:[],
 }}))
 await page.goto('/')
 await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:1})
 await page.locator('#chat-input').fill('怎么选数据库课？')
 await page.getByRole('button',{name:'发送消息'}).click()
 const answer=page.locator('.message.assistant')
 await expect(answer.getByRole('heading',{name:'选课建议'})).toBeVisible()
 await expect(answer.locator('strong').filter({hasText:'先学基础'})).toBeVisible()
 await expect(answer.getByText('数据库系统（DB101）')).toBeVisible()
 await answer.getByText('展开官方来源（1）').click()
 await expect(answer.getByText('[1] 培养方案.pdf · 第 12 页')).toBeVisible()
 await expect(answer.locator('img, script, a[href^="javascript:"]')).toHaveCount(0)
 await expect(page.locator('.plan-overview')).toHaveCount(0)
})

test('sidebar can be hidden and board is a separate view opened from the sidebar', async ({page}) => {
 await page.setViewportSize({width:1440,height:900});await openDemo(page)
 await expect(page.locator('.results-pane')).toBeHidden()
 await expect(page.locator('.chat-pane')).toBeVisible()
 await page.getByRole('button',{name:'隐藏侧边栏',exact:true}).click()
 await expect(page.locator('.sidebar')).toBeHidden()
 await page.reload()
 await expect(page.locator('.sidebar')).toBeHidden()
 await expect(page.getByRole('button',{name:'显示侧边栏',exact:true})).toBeVisible()
 await page.getByRole('button',{name:'显示侧边栏',exact:true}).click()
 await expect(page.locator('.sidebar')).toBeVisible()
 await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
 await expect(page.locator('.results-pane')).toBeVisible()
 await expect(page.getByRole('heading',{name:'我的规划看板'})).toBeVisible()
 await expect(page.locator('.chat-pane')).toBeHidden()
 await page.getByRole('button',{name:'规划对话',exact:true}).click()
 await expect(page.locator('.chat-pane')).toBeVisible()
 await expect(page.locator('.results-pane')).toBeHidden()
})
