import { test, expect, type Page } from '@playwright/test'
async function seedAuth(page:Page) {
 await page.addInitScript(()=>{
  if(!localStorage.getItem('pathpilot-auth-user')){
   localStorage.setItem('pathpilot-auth-user',JSON.stringify({account:'2024080901',name:'体验同学',mode:'demo',loggedInAt:'2026-12-18T00:00:00.000Z'}))
  }
 })
}
async function openDemo(page:Page) {
 await seedAuth(page)
 await page.goto('/?mode=mock')
}
async function openApp(page:Page) {
 await seedAuth(page)
 await page.goto('/')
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
 await page.route('**/api/curricula',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({message:'服务暂不可用'})}));await openApp(page);await expect(page.getByRole('combobox',{name:'数据连接模式'})).toHaveCount(0);await expect(page.getByRole('alert')).toContainText('服务暂不可用');await expect(page.locator('.plan-overview')).toHaveCount(0)
})
test('free-form questions in demo leave the existing sample plan intact',async({page})=>{
 await openDemo(page)
 const before=await page.locator('.plan-overview').textContent()
 await page.locator('#chat-input').fill('事务隔离级别有什么区别？')
 await page.getByRole('button',{name:'发送消息'}).click()
 await expect(page.locator('.message.assistant')).toContainText('开放式课程、选课和职业咨询需要连接真实后端')
 await expect.poll(()=>page.locator('.plan-overview').textContent()).toBe(before)
})
test('desktop preview',async({page})=>{await openApp(page);await page.screenshot({path:'test-results/desktop.png',fullPage:true})})
test('ultrawide workspace fills available width and college logo loads',async({page})=>{
 await page.setViewportSize({width:2560,height:1440});await openApp(page)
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
 await openApp(page)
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
 await openApp(page)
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
 await openApp(page)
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
 await openApp(page)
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

test('standalone login page enters workspace and supports logout and full-page workspace views', async ({page}) => {
 await page.setViewportSize({width:1366,height:768})
 await page.goto('/?mode=mock')
 await expect(page.getByRole('heading',{name:'登录进入工作区'})).toBeVisible()
 await page.getByRole('button',{name:'登录并进入工作台'}).click()
 await expect(page.getByRole('alert')).toContainText('请输入学号或用户名')

 await page.locator('#login-account').fill('2024080999')
 await page.locator('#login-name').fill('林同学')
 await page.locator('#login-password').fill('demo1234')
 await page.getByRole('button',{name:'登录并进入工作台'}).click()
 await expect(page.getByRole('heading',{name:'你好，今天想聊聊你的学业吗？'})).toBeVisible()
 await expect(page.locator('.user-card strong')).toHaveText('林同学')

 await page.locator('.nav-list button',{hasText:'学业档案'}).click()
 await expect(page.locator('.workspace-page')).toBeVisible()
 await expect(page.locator('.workspace-page-header h2')).toHaveText('我的学业档案')
 await expect(page.getByRole('dialog')).toHaveCount(0)
 await expect(page.locator('.nav-list button',{hasText:'学业诊断中心'})).toHaveCount(0)
 await expect(page.locator('.nav-list button',{hasText:'我的修读规划'})).toHaveCount(0)
 await expect(page.locator('.nav-list button',{hasText:'历史方案'})).toHaveCount(0)
 await expect(page.getByRole('button',{name:'管理档案'})).toHaveCount(0)

 await page.getByRole('button',{name:'返回规划对话'}).click()
 await expect(page.locator('.chat-pane')).toBeVisible()

 await page.getByRole('button',{name:'退出登录',exact:true}).click()
 await expect(page.getByRole('heading',{name:'登录进入工作区'})).toBeVisible()

 await page.getByRole('button',{name:'体验账号一键登录'}).click()
 await expect(page.locator('.user-card strong')).toHaveText('体验同学')
 await expect(page.locator('.chat-pane')).toBeVisible()
 await expect(page.locator('.workspace-breadcrumb')).toHaveCount(0)
 await expect(page.getByText('本机方案快照')).toHaveCount(0)
 await expect(page.getByText('暂无保存的方案。')).toHaveCount(0)

 // Issue 001 (Round 2): sidebar width is resizable by dragging the right-edge handle
 const sidebarBefore=await page.locator('.sidebar').boundingBox()
 const resizer=await page.locator('.sidebar-resizer').boundingBox()
 await page.mouse.move(resizer!.x + resizer!.width / 2, resizer!.y + 120)
 await page.mouse.down()
 await page.mouse.move(resizer!.x + 60, resizer!.y + 120, {steps:5})
 await page.mouse.up()
 const sidebarAfter=await page.locator('.sidebar').boundingBox()
 expect(sidebarAfter!.width).toBeGreaterThan(sidebarBefore!.width + 30)

 // Issue 002 (Round 2): default planning starter sends 26学分
 await page.getByRole('button',{name:/制定学期规划/}).click()
 await expect(page.locator('.message.user').first()).toContainText('帮我规划下学期26学分的课程')
})

test('record edit opens a modal dialog without filling top form and intake adapts to wide screen', async ({page}) => {
 await page.setViewportSize({width:1680,height:960})
 const key={cohort:2025,major_code:'080910T',program_track:'none',curriculum_id:'uibe-2025-080910T-none',curriculum_version:'1'}
 let stateVersion=1
 let records=[{code:'MAT109',name:'高等数学（二）',status:'PASSED',grade:100,credits:4,source_type:'USER_DECLARED'}]
 const makeWorkspace=()=>({
   curriculum:key,major_name:'数据科学与大数据技术',state_version:stateVersion,
   catalog:{activated:true,coverage:'VERIFIED',file:'demo.pdf'},
   records,
   course_options:[
     {code:'MAT109',name:'高等数学（二）',category:'通修课程',attribute:'必修',credits:4,group:'数学基础'},
     {code:'CMP330',name:'程序设计基础',category:'专业课程',attribute:'必修',credits:4,group:'专业基础'},
     {code:'GED200',name:'国家安全教育',category:'通识课程',attribute:'必修',credits:1,group:'公共必修'},
   ],
   profile:{goal:'',strengths:'',difficulties:'',study_note:''},
   diagnosis:{record_status:'PARTIAL',credits:{PASSED:4,IN_PROGRESS:0},mandatory_known:true,unknown_credits:[],mandatory_missing:[],limitations:'',progress:{
     completeness:'PARTIAL',course_required:142,earned:11,in_progress:2,remaining:131,practice_required:10,graduation_required:152,
     modules:[
       {name:'通识课程',category:'通识课程',required:14,earned:0,in_progress:0,remaining:14,status:'estimate',nested:false},
       {name:'通修课程',category:'通修课程',required:70,earned:6,in_progress:2,remaining:64,status:'estimate',nested:false},
       {name:'专业课程',category:'专业课程',required:58,earned:5,in_progress:0,remaining:53,status:'estimate',nested:false},
     ],
   },audit:{coverage:'PARTIAL',rule_issues:[
     {rule_id:'cat-专业课程',status:'UNKNOWN',message:'仅按已录入记录估算，实际缺口可能更小或为零。专业课程已获 5 学分，要求 58，缺口上限为 53',unknown_reason:'INCOMPLETE_RECORDS',course_codes:['CMP330']},
     {rule_id:'cat-通修课程',status:'FAIL',message:'通修课程已获 6 学分，要求 70，尚差 64',course_codes:['MAT109'],evidence_level:'SOURCE_BACKED',source_ref:'demo.pdf'},
     {rule_id:'audit-gap-personal-review',status:'UNKNOWN',message:'这是个人自查；学生自报修读记录未经教务核验。',unknown_reason:'这是个人自查；学生自报修读记录未经教务核验。'},
   ]}},
   confirmed_preferences:[],drafts:[],official:[],pathways:[],workspaces:[],memory:null,
 })
 await page.route('**/api/curricula',r=>r.fulfill({json:[key]}))
 await page.route('**/api/sessions',r=>r.fulfill({status:201,json:{session_id:'s1',state_version:stateVersion}}))
 await page.route('**/api/sessions/s1',r=>r.fulfill({json:{session_id:'s1',state_version:stateVersion,revision:0,curriculum:key,result:null,memories:[]}}))
 await page.route('**/api/personal-workspace/intake',r=>r.fulfill({json:{
   needed:true,curriculum:key,state_version:stateVersion,
   courses:Array.from({length:12},(_,i)=>({code:`CMP10${i}`,name:`示例课程 ${i+1}`,category:'专业课程',group:'专业基础'})),
 }}))
 await page.route('**/api/personal-workspace',r=>r.fulfill({json:makeWorkspace()}))
 await page.route('**/api/personal-workspace/records/MAT109',async r=>{
   const body=r.request().postDataJSON()
   stateVersion++
   records=[{...records[0],status:body.status,grade:body.grade}]
   await r.fulfill({json:makeWorkspace()})
 })
 await page.route('**/api/student/recognize',r=>r.fulfill({json:{
   curriculum:key,state_version:stateVersion,document_type:'transcript',
   notice:'识别结果尚未保存，请核对课程和状态后确认导入。',
   rows:[{name:'程序设计基础',recognized_code:'CMP330',code:'CMP330',status:'PASSED',grade:93,options:['CMP330'],matched:true,selected:true,warning:'请核对截图中的课程及修读状态'}],
 }}))
 await page.route('**/api/personal-workspace/records',async r=>{
   const body=r.request().postDataJSON()
   stateVersion++
   for(const item of body.records){
     if(!records.some(x=>x.code===item.code)){
       records=[...records,{code:item.code,name:'程序设计基础',status:item.status,grade:item.grade ?? null,credits:4,source_type:'USER_DECLARED'}]
     }
   }
   await r.fulfill({json:makeWorkspace()})
 })

 await openApp(page)
 // Issue 003: intake card and welcome expand with viewport width (not stuck at 620px / 820px)
 const intakeBox=await page.locator('.course-intake').boundingBox()
 const welcomeBox=await page.locator('.welcome').boundingBox()
 expect(intakeBox!.width).toBeGreaterThan(1000)
 expect(welcomeBox!.width).toBeGreaterThan(1000)

 // Issue 004 & 005: no topbar breadcrumb and no sidebar snapshot caption
 await expect(page.locator('.workspace-breadcrumb')).toHaveCount(0)
 await expect(page.getByText('本机方案快照')).toHaveCount(0)

 // Issue 001 & 003 (Round 3) & Issue 005 (Team feedback): OCR upload card sits ABOVE manual record entry and imports as USER_DECLARED
 await page.locator('.nav-list button',{hasText:'学业档案'}).click()
 const ocrCardBox=await page.locator('.ocr-card').boundingBox()
 const manualFormBox=await page.locator('.record-fields').boundingBox()
 expect(ocrCardBox!.y).toBeLessThan(manualFormBox!.y)
 await page.locator('.ocr-card input[type="file"]').setInputFiles({
   name:'transcript.png',mimeType:'image/png',buffer:Buffer.from([0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a]),
 })
 await expect(page.locator('.ocr-draft-row')).toHaveCount(1)
 await page.getByRole('button',{name:/确认导入为自报记录/}).click()
 await expect(page.locator('.record-code',{hasText:'CMP330'})).toBeVisible()
 await expect(page.locator('.record-name').first()).toBeVisible()
 await expect(page.locator('.record-code',{hasText:'MAT109'})).toBeVisible()
 await expect(page.locator('.record-actions button.danger-link').first()).toHaveText('删除')
 await page.locator('.record-row',{hasText:'MAT109'}).getByRole('button',{name:'修改',exact:true}).click()
 const modal=page.getByRole('dialog')
 await expect(modal).toBeVisible()
 await expect(page.locator('.record-fields .course-code-input-wrap input')).toHaveValue('')
 await modal.getByLabel('修改修读状态').selectOption('PASSED')
 await modal.locator('input[type="number"]').fill('95')
 await modal.getByRole('button',{name:'保存修改'}).click()
 await expect(modal).toHaveCount(0)
 await expect(page.getByText('95 分')).toBeVisible()

 // Issue 003 (Round 4) & Issue 004 (Round 5): course picker modal + unified inline preview & aligned row
 await expect(page.locator('#profile-courses')).toHaveCount(0)
 await expect(page.locator('.record-fields label').first()).toContainText('修读课程')
 await page.getByRole('button',{name:'检索课程',exact:true}).click()
 const picker=page.getByRole('dialog',{name:'检索课程'})
 await expect(picker).toBeVisible()
 await picker.getByRole('button',{name:'通识课程',exact:true}).click()
 await expect(picker.locator('.picker-item')).toHaveCount(1)
 await picker.locator('.picker-item',{hasText:'GED200'}).click()
 await expect(picker).toHaveCount(0)
 await expect(page.locator('.record-fields .course-code-input')).toHaveValue('GED200')
 await expect(page.locator('.record-fields .picked-course-inline')).toContainText('国家安全教育')
 const codeFieldBox=await page.locator('.record-fields .course-code-field').boundingBox()
 const statusSelectBox=await page.locator('.record-fields select').boundingBox()
 expect(Math.abs(codeFieldBox!.y - statusSelectBox!.y)).toBeLessThan(3)
 expect(Math.abs(codeFieldBox!.height - statusSelectBox!.height)).toBeLessThan(3)

 // Issue 001 (Round 5): summary draft details is placed at the bottom of the profile card (after save button)
 const saveProfileBox=await page.getByRole('button',{name:'保存个人资料'}).boundingBox()
 const summaryPreviewBox=await page.locator('.summary-preview').boundingBox()
 expect(summaryPreviewBox!.y).toBeGreaterThan(saveProfileBox!.y)

 // Issue 001 (Round 4): pathway save button is compact and labeled "保存"
 await page.locator('.nav-list button',{hasText:'长期发展路线'}).click()
 const routeSaveBtn=page.locator('.route-actions button').first()
 await expect(routeSaveBtn).toHaveText('保存')
 const routeSaveBox=await routeSaveBtn.boundingBox()
 expect(routeSaveBox!.width).toBeLessThan(200)

 // Issue 002, 003 (Round 5) & Round 4: board subtitle under title, unified rules card title, pseudo-rule filtered
 await page.getByRole('button',{name:'我的规划看板',exact:true}).click()
 // Visual credit donut chart & 3 module progress bars on board
 await expect(page.locator('.credit-donut')).toBeVisible()
 await expect(page.locator('.credit-donut')).toContainText('8%')
 await expect(page.locator('.credit-module-card')).toHaveCount(3)
 await expect(page.locator('.credit-module-bar')).toHaveCount(3)
 const boardTitleBox=await page.locator('.results-heading h2').boundingBox()
 const boardSubBox=await page.locator('.results-heading .results-subtitle').boundingBox()
 expect(boardSubBox!.y).toBeGreaterThan(boardTitleBox!.y)
 expect(Math.abs(boardSubBox!.x - boardTitleBox!.x)).toBeLessThan(4)
 await expect(page.locator('.rules-card .card-title h3')).toHaveText('规则检查')
 await expect(page.locator('.rules-card .card-title .badge')).toHaveText('2 项')
 await expect(page.locator('.rules-estimate-note')).toHaveText('仅按已录入记录估算，实际缺口可能更小或为零')
 const ruleRows=page.locator('.rules-card .rule-row')
 await expect(ruleRows).toHaveCount(2)
 const ruleTexts=await ruleRows.allTextContents()
 expect(ruleTexts.some(t=>t.includes('专业课程已获 5 学分'))).toBe(true)
 expect(ruleTexts.every(t=>!t.includes('仅按已录入记录估算'))).toBe(true)
 expect(ruleTexts.every(t=>!t.includes('这是个人自查'))).toBe(true)

 // FAIL rule hides 待核实原因 / 核验时间 and shows 涉及课程
 await ruleRows.nth(1).click()
 const failModal=page.getByRole('dialog')
 await expect(failModal).toContainText('未满足')
 await expect(failModal).toContainText('涉及课程')
 await expect(failModal).not.toContainText('待核实原因')
 await expect(failModal).not.toContainText('核验时间')
 await failModal.getByRole('button',{name:'关闭弹窗'}).click()

 // UNKNOWN rule shows actionable 如何核实 guidance
 await ruleRows.nth(0).click()
 const unknownModal=page.getByRole('dialog')
 await expect(unknownModal).toContainText('待核实')
 await expect(unknownModal).toContainText('如何核实')
 await expect(unknownModal).toContainText('学业档案')
 await unknownModal.getByRole('button',{name:'关闭弹窗'}).click()
})
