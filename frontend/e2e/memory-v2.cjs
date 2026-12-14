const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict')
const step=process.env.STEP, out='../artifacts/memory-v2/'+(process.env.EVIDENCE_DIR||'')+step
;(async()=>{
 const b=await chromium.launch({channel:'msedge'})
 try{
 const p=await b.newPage({viewport:{width:1480,height:1100}})
 await p.addInitScript(()=>{
  const original=window.fetch
  window.fetch=async(...args)=>{
   const start=performance.now();const r=await original(...args)
   if(r.url.endsWith('/chat/turn'))window.turn=(async()=>{const reader=r.clone().body.getReader(),decoder=new TextDecoder();let text='',first
   for(;;){const chunk=await reader.read();if(chunk.done)break;first??=performance.now()-start;text+=decoder.decode(chunk.value,{stream:true})}
   window.elapsed=[first,performance.now()-start];return text})()
   return r
  }
 })
 await p.goto(process.env.LOOP_URL||'http://127.0.0.1:5197/')
 const log=[]
 const workspace=()=>p.evaluate(()=>fetch('/api/personal-workspace').then(r=>r.json()))
 async function ask(text){
  const pending=p.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:120000})
  await p.locator('#chat-input').fill(text)
  await p.getByRole('button',{name:'发送消息'}).click()
  await (await pending).finished()
  const events=(await p.evaluate(()=>window.turn)).trim().split('\n').map(s=>JSON.parse(s))
  const last=events.at(-1), r=last.result
  const timing=await p.evaluate(()=>window.elapsed)
  if(!r){log.push({text,timing,error:last.failure?.error?.code||last.status});fs.writeFileSync(out+'.json',JSON.stringify(log,null,2));return}
  log.push({text,timing,calls:last.model_calls,source:r.source,memory:(await workspace()).memory,message:r.message,stages:events.map(x=>x.stage).filter(Boolean),cards:last.cards,request:r.request_id,planning:r.planning?.plan_candidates.map(c=>({codes:c.course_codes,credits:c.total_credits,unknown:c.has_unknown}))})
  fs.writeFileSync(out+'.json',JSON.stringify(log,null,2))
  console.log(r.message.slice(0,180),Object.keys(last.cards||{}))
  await p.locator('.message.assistant').filter({hasText:r.request_id}).waitFor()
  return r
 }
 if(step==='F'||step==='G'){
  await ask('综合素质评价有哪些权重？能当推免成绩吗？')
  await ask('我只想了解一下其他行业。假设下学期改成10学分，请模拟目标变化并分析风险，不修改原计划。')
  await ask('如果学期负担换成14学分，请再模拟一次。')
 }
 if(step==='I'){
  await ask('综合素质评价有哪些权重？能当推免成绩吗？')
  await ask('按学校正式文件，综测分数怎样加权计算？')
 }
 if(step==='H'){
  await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  await p.getByText('开启自动记忆',{exact:true}).click()
  await p.getByText('关闭自动记忆',{exact:true}).waitFor()
  await p.getByRole('button',{name:'关闭弹窗'}).click()
  await ask('我是2024级数据科学与大数据技术专业的学生，会一点编程，我的长期职业目标是数据分析。先给我一句入门建议。')
  assert.ok(!log.at(-1).memory.items.some(i=>i.kind==='category'))
 }
 if(step==='E'){
  await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  await p.getByText('开启自动记忆',{exact:true}).click()
  await p.getByText('关闭自动记忆',{exact:true}).waitFor()
  await p.getByRole('button',{name:'关闭弹窗'}).click()
  await ask('我数学基础比较薄弱，我的长期职业目标是网络安全。如何入门？')
  await ask('帮我做个人学分自查，已经获得多少学分，缺口在哪里？')
  await ask('我的发展目标改成了机器学习，按新目标重新推荐两门课。')
  await ask('以后每学期我都希望修16学分左右，这样的负担怎么样？')
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('请结合我的目标和学习负担偏好生成下学期修读方案。')
  await ask('请删除我的职业目标记忆，停止使用它。')
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('我之前存了什么职业目标？')
 }
 if(step==='D'){
  await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  await p.getByText('开启自动记忆',{exact:true}).click()
  await p.getByText('关闭自动记忆',{exact:true}).waitFor()
  await p.getByRole('button',{name:'关闭弹窗'}).click()
  await ask('以后每学期我都希望修16学分左右。请结合我的目标生成下学期修读方案。')
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('按我的学分偏好规划下学期。')
  await ask('我只是想了解统计行业，如果已经通过会计学，和现在相比会有什么不同？')
 }
 if(['A','B','C'].includes(step)){
  p.setDefaultTimeout(15000)
  const [base,goal,course,other,next,target]={
    A:['会一点编程','数据分析','程序设计基础','人工智能伦理与数据治理','机器学习',16],
    B:['数学基础比较薄弱','网络安全','计算机网络','程序设计基础','商业数据可视化',15],
    C:['对算法很感兴趣','图像识别','数据结构与算法分析','计算机网络','数据工程',17]
  }[step]
  const profile=async()=>p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  const close=async()=>p.getByRole('button',{name:'关闭弹窗'}).click()
  await profile()
  await p.getByText('开启自动记忆',{exact:true}).click()
  await p.getByText('关闭自动记忆',{exact:true}).waitFor()
  await close()
  await ask('我是2024级数据科学与大数据技术专业的学生，'+base+'，我的长期职业目标是'+goal+'。先给我一句入门建议。')
  await ask('请帮我填档案，'+course+'已通过，'+other+'还在修。')
  const save=p.getByRole('button',{name:'确认保存 2 门课'})
  if(await save.count()===0)await ask('请生成修读记录草稿：'+course+'已通过，'+other+'在修。')
  await save.click()
  await p.getByText(/已保存到个人档案/).waitFor()
  const data=await workspace()
  await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  await p.getByText('关闭自动记忆',{exact:true}).waitFor()
  await p.screenshot({path:out+'-profile.png'})
  await p.getByRole('button',{name:'关闭弹窗'}).click()
  log.push({records:data.records,diagnosis:data.diagnosis.credits})
  await ask('帮我做个人学分自查，已经获得多少学分，缺口在哪里？')
  await ask('结合我已学和在修的课，按'+goal+'方向推荐两门适合我的专业课，并解释值得补哪些技能。')
  async function makeRoute(g){
    await ask('现在目标是'+g+'，请生成两阶段的跨学期学习路线，给出专业课程、技能和实践项目。')
    if(!log.at(-1).cards?.academic_pathway)await ask('请把刚才的目标做成可以保存的跨学期学习路线。')
    if(log.at(-1).cards?.academic_pathway){
      await p.locator('.message.assistant').filter({hasText:log.at(-1).request}).getByText('核对并保存完整路线').click()
      await p.getByText('保存为个人路线新版本').click()
      await p.getByText('个人路线已保存。').waitFor()
      await p.getByRole('button',{name:'关闭弹窗'}).click()
      const saved=(await workspace()).pathways[0]
      assert.equal(saved.goal,log.at(-1).cards.academic_pathway.goal)
      log.push({saved})
    }
  }
  await makeRoute(goal)
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('我之前保存的路线目标是什么？第一阶段先做什么？')
  await ask('我所在专业的深度学习相关课程名称和学分是什么？')
  const recalled=log.at(-1).cards?.saved_pathway
  if(recalled)await p.getByRole('region',{name:'已保存的个人路线'}).getByText(recalled.goal,{exact:false}).first().waitFor()
  await ask('我的发展目标改成了'+next+'，按新目标重新推荐两门课。')
  await makeRoute(next)
  await ask('以后每学期我都希望修'+target+'学分左右，这样的负担怎么样？')
  await ask('请结合我的目标和学习负担偏好生成下学期修读方案。')
  await ask('下学期最多只能修12学分，请重新求解。')
  await ask('撤销刚才的学分上限，重新按我的长期偏好规划。')
  await ask('专业必修、通识与通修各要求多少学分？')
  await ask('综合素质评价有哪些权重？能当推免成绩吗？')
  await ask('我只想了解一下其他行业。假设下学期改成10学分，请模拟目标变化并分析风险，不修改原计划。')
  await ask('请删除我的职业目标记忆，停止使用它。')
  await profile()
  await p.getByText('关闭自动记忆',{exact:true}).click()
  await p.getByText('开启自动记忆',{exact:true}).waitFor()
  await close()
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('我一直喜欢统计建模，平时可以怎样练习？')
  const final=await workspace();log.push({finalRecords:final.records,finalCredits:final.diagnosis.credits,finalMemory:final.memory});fs.writeFileSync(out+'.json',JSON.stringify(log,null,2))
 }
 await p.screenshot({path:out+'.png'})
 }finally{await b.close()}
})()
