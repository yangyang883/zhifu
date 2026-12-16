// Dedicated synthetic database only. Opt in by naming an isolated launcher run.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const [run,flow]=process.argv.slice(2)
assert(/^[\w-]+$/.test(run||'') && ['core','profile','policy','goals','follow','scenario','records','memory','advice'].includes(flow))
const out=path.resolve(__dirname,'../../.venv','acceptance-'+run)
const [api,web]=JSON.parse(fs.readFileSync(path.join(out,'pathpilot-launch.json'),'utf8').replace(/^\uFEFF/,''))
assert.equal(api.build,web.build)
const url='http://127.0.0.1:'+web.webPort
const log=[],file=path.join(out,flow)
;(async()=>{
 const b=await chromium.launch({channel:'msedge'})
 const p=await b.newPage({viewport:{width:1570,height:1080}})
 p.setDefaultTimeout(16000)
 const btn=name=>p.getByRole('button',{name,exact:typeof name==='string'}).first()
 const shot=async label=>p.screenshot({path:file+'-'+label+'.png',animations:'disabled'})
 const save=()=>fs.writeFileSync(file+'.json',JSON.stringify(log,null,2))
 await p.addInitScript(()=>{
   const orig=window.fetch
   window.fetch=async(...a)=>{
     const r=await orig(...a)
     if(r.url.endsWith('/chat/turn')) window.stream=r.clone().text()
     return r
   }
 })
 const get=()=>p.evaluate(()=>fetch('/api/personal-workspace',{headers:{'X-Local-Workspace':sessionStorage.getItem('local-workspace')||''}}).then(r=>r.json()))
 async function state(){
   const {memory,diagnosis,records,pathways,state_version,curriculum}=await get()
   return {curriculum,state_version,memory,records,credits:diagnosis?.credits,status:diagnosis?.record_status,route:pathways?.[0]}
 }
 async function ask(text){
   const t=Date.now()
   const pending=p.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:115000})
   if(!await p.locator('#chat-input').isVisible())await btn('规划对话').click()
   await p.locator('#chat-input').fill(text)
   await btn('发送消息').click()
   const res=await pending
   await res.finished()
   const events=(await p.evaluate(()=>window.stream)).trim().split('\n').map(JSON.parse)
   const {cards,result:r,failure,model_calls,course_draft}=events.at(-1)
   const trace=cards?.recommendationTrace
   const message=r?.message || failure?.message
   log.push({text,ms:Date.now()-t,status:failure?.error?.code||r?.status,source:r?.source,model_calls,
     cards,course_draft,message,planning:r?.planning?.plan_candidates?.map(c=>({id:c.candidate_id,codes:c.course_codes,credits:c.total_credits,unknown:c.has_unknown,score:c.soft_score})),
     simulated:r?.planning?.is_simulated,diff:r?.planning?.scenario_diff,session:r?.session_id,state:await state()})
   save()
   console.log(log.length,trace?.task,trace?.decisionError||'',cards?.tools,trace?.returned,message?.slice(0,95))
   if(trace)assert.equal(trace.build,api.build)
   if(r?.status==='ok')await p.locator('.message.assistant').last().waitFor()
   await p.waitForTimeout(450)
   await shot(log.length)
   assert(trace, 'missing backend trace')
   assert.equal(r?.source,'qwen')
   assert.equal(r.status,'ok')
   if(r.planning){
     assert.deepEqual(cards.basis.candidates.map(x=>x.id),r.planning.plan_candidates.map(x=>x.candidate_id))
     const credit=new Map(cards.planCourses.map(row=>[row.code,row.credits]))
     for(const row of r.planning.plan_candidates){
       assert.equal(row.course_codes.reduce((n,c)=>n+credit.get(c),0),row.total_credits)
       assert(row.total_credits<=(cards.basis.bounds.max_credits??Infinity))
       assert(row.total_credits>=(cards.basis.bounds.min_credits??0))
     }
   }
   return cards
 }
 async function fresh(){
    await btn(/新建学业规划/).click()
    await p.locator('#chat-input').waitFor()
 }
 try{
   await p.goto(url)
   await p.getByLabel('年级',{exact:true}).waitFor()
   const initial=await state()
   assert(initial.curriculum)
   if(flow==='core'||flow==='profile'||flow==='memory'){
     await btn('学业档案').click()
     if(!initial.memory?.enabled)await btn('开启自动记忆').click()
     await btn('关闭自动记忆').waitFor()
     await btn('关闭弹窗').click()
   }
   if(flow==='core'){
     await ask('我以后想做Java后端开发，目前只会基础语法。我还缺哪些能力？')
     await ask('结合本专业培养方案，推荐6门值得学的课。')
     await ask('假如我的数学底子比较薄弱，这几门先学哪门、再学哪门？')
     await ask('如果换成人工智能算法研究，请按这个假设重新推荐校内课程，原来的目标不变。')
     await ask('我希望以后每学期尽量修15学分，留点时间做自己的项目。')
     await fresh()
     await ask('下学期最多只能修12学分。请按我原本的职业目标和当前学分进度安排修读组合，说明每个方案的风险。')
     await btn('我的规划看板').click()
     if(await btn('对比').isVisible()){
       await btn('对比').click()
       await shot('compare')
       await btn('关闭弹窗').click()
     }
     await btn('规划对话').click()
     await ask('取消刚才的学分上限，长期偏好不变，再算一版方案。')
   }else if(flow==='profile'){
     await ask('我的目标是数据分析，擅长做可视化。我已经通过程序设计基础，计算机网络正在修，帮我填进个人档案。')
     const saveRows=btn(/确认保存.*门课/)
     if(await saveRows.count()){await saveRows.click();await p.getByText(/已保存到个人档案/).first().waitFor()}
     await ask('按我刚录入的档案做个人学分自查，分别说说已通过、在修与未知项。')
     const c=await ask('请按我的目标做一份分阶段的两学年发展路线，包括专业课程、技能和实践任务。')
     if(c?.academic_pathway){
       await btn('核对并保存完整路线').click()
       await btn('保存为个人路线新版本').click()
       await btn('标记完成').click()
       await btn('撤销完成').waitFor()
       await shot('progress')
       await btn('关闭弹窗').click()
       await fresh()
       await ask('我之前保存的长期路线目前完成到哪里了？下一步该做什么？')
     }
   }else if(flow==='records'){
     const pick=p.getByLabel('年级',{exact:true})
     await pick.selectOption('2025')
     const major=p.getByLabel('专业',{exact:true})
     const code=await major.locator('option').evaluateAll(items=>items.find(o=>o.value && o.value!=='080910T'&&!o.value.includes('+')).value)
     const reload=p.waitForEvent('load')
     await major.selectOption(code)
     if(await p.getByLabel('培养方向',{exact:true}).count())await p.getByLabel('培养方向',{exact:true}).selectOption({index:1})
     await reload
     await btn('学业档案').click()
     const current=await get()
     assert.equal(current.curriculum.major_code,code)
     assert.equal(current.curriculum.cohort,2025)
     const first=current.course_options[0]
     const check=async label=>{log.push({label,state:await state()});save();await shot(label)}
     const submit=async status=>{
       await p.getByRole('dialog').getByRole('combobox',{name:'修读状态'}).selectOption(status)
       const done=p.waitForResponse(r=>r.url().includes('/personal-workspace/records')&&r.request().method()!=='GET')
       await btn('保存自报记录').click()
       assert((await done).ok())
       await p.waitForTimeout(450)
       await check(status)
       assert.equal(log.at(-1).state.records[0].status,status)
     }
     await p.getByLabel('课程代码',{exact:true}).fill(first.code)
     await submit('FAILED')
     await btn('修改').click()
     await submit('PASSED')
     await btn('删除 '+first.code).click()
     await p.getByText('自报记录已删除。').first().waitFor()
     await check('deleted')
     assert.equal(log.at(-1).state.records.length,0)
     await btn('关闭弹窗').click()
     await ask('我现在绑定的是哪个年级、专业？查一下我这个专业的毕业学分要求。')
   }else if(flow==='memory'){
     await ask('我喜欢设计交互界面，数学比较吃力，以后每学期希望尽量修16学分。')
     await fresh()
     await ask('照我长期偏好的负担，排一份下学期修读组合。')
     await btn('学业档案').click()
     const remove=p.locator('.profile-fields div').filter({has:p.locator('input')}).filter({hasText:'学分'}).getByRole('button',{name:'删除',exact:true})
     await remove.first().click()
     await remove.first().waitFor({state:'hidden'})
     await btn('关闭弹窗').click()
     await fresh()
     await ask('请再给我一份下学期的课程组合。')
   }else if(flow==='advice'){
     await ask('读到大二，我还不知道自己擅长什么，有点迷茫。')
     await ask('我写代码喜欢看成品，不太想做理论推导，哪个方向适合我？')
     await ask('我想把技术用在产品上，接下来三个月怎么验证这个选择？')
   }else if(flow==='policy'){
     await ask('我们专业的毕业最低学分、专业必修和通识通修各有什么要求？请引用文件和页码。')
     await ask('学位授予和毕业有何区别？有适用于我这一级的学位政策原文吗？')
   }else if(flow==='goals'){
     await ask('我擅长统计，打算做量化分析。结合我的培养方案挑三门课。')
     await ask('现在我决定转向网络安全，请按新方向重新推荐三门。')
     await ask('后面那门为什么跟新目标有关？')
   }else if(flow==='follow'){
     await ask('我想做软件开发，按本专业培养方案推荐三门课并解释选择依据。')
     await ask('请分析这组课里与职业目标关联相对低的课。')
     await ask('保留其他课程，把第一门换成另一门。')
   }else{
     await ask('请根据我的修读记录拟下学期的方案，控制在10至14学分。')
     await ask('如果把学分目标改成10学分，请做一次模拟对比，不要改动原计划。')
   }
 }catch(e){await shot('error');throw e}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
