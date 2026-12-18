const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict')
const step=process.env.STEP, out='../artifacts/product-loop/'+step
;(async()=>{
 const b=await chromium.launch({channel:'msedge'})
 try{
 const p=await b.newPage({viewport:{width:1480,height:1100}})
 await p.addInitScript(()=>{
  const original=window.fetch
  window.fetch=async(...args)=>{
   const r=await original(...args)
   if(r.url.endsWith('/chat/turn'))window.turn=r.clone().text()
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
  assert.equal(r?.source,'qwen',JSON.stringify(last.failure))
  log.push({text,message:r.message,stages:events.map(x=>x.stage).filter(Boolean),cards:last.cards,request:r.request_id,planning:r.planning?.plan_candidates.map(c=>({codes:c.course_codes,credits:c.total_credits,unknown:c.has_unknown}))})
  fs.writeFileSync(out+'.json',JSON.stringify(log,null,2))
  console.log(r.message.slice(0,180),Object.keys(last.cards||{}))
  await p.locator('.message.assistant').filter({hasText:r.request_id}).waitFor()
  return r
 }
 if(step==='1'){
  await ask('帮我把程序设计基础已通过、人工智能伦理与数据治理在修录到我的档案里')
  await p.getByRole('button',{name:'确认保存 2 门课'}).click()
  await p.getByText(/已保存到个人档案/).waitFor()
  const data=await workspace()
  console.log(data.diagnosis.credits)
  const r=await ask('帮我查一下个人已经获得多少学分，还差哪些学分？')
  assert.ok(r.audit && r.message.includes('已通过 4 学分，在修 2 学分'))
 }
 if(step==='2'){
  const a=await ask('我做过一些小程序，想往数据可视化发展，推荐两门适合我的专业课。')
  const z=await ask('我改主意了，现在想做网络安全，重新推荐两门。')
  for(const r of [a,z])assert.match(r.message,/recommend_courses: ok/)
 }
 if(step==='3'){
  const policy=await ask('学校学士学位授予办法的版本能确定吗？现在能直接照这个判断吗？')
  assert.match(policy.message,/search_policies: ok/)
  assert.doesNotMatch(policy.message,/\d{3}-\d{7}/)
  const rules=await ask('按我的培养方案，专业必修、通识课程和通修课程分别要求多少学分？')
  assert.match(rules.message,/search_rules: ok/)
  for(const n of [45,14,70])assert.ok(rules.message.includes(String(n)))
 }
 if(step==='4'){
  await ask('我会一点编程，想做统计建模，推荐适合我的专业课。')
  const rec=log.at(-1).cards.recommend_courses.recommendations
  assert.ok(rec.length && log.at(-1).cards.sources.length)
  await p.getByRole('region',{name:'相关课程'}).getByText(rec[0].course.name,{exact:false}).first().waitFor()
 }
 if(step==='5'){
  await ask('我学过一点统计，希望以后做商业数据分析。请用本校课程设计一条跨学期的学习路线，分两阶段，写清技能和项目。')
  const route=log.at(-1).cards.academic_pathway
  assert.ok(route.stages.length>=2)
  await p.getByText('核对并保存完整路线').click()
  await p.getByText('保存为个人路线新版本').click()
  await p.getByText('个人路线已保存。').waitFor()
  const saved=(await workspace()).pathways[0]
  assert.ok(saved.stages[0].text.includes(route.stages[0].practice))
  await p.getByText('标记完成',{exact:true}).first().click()
  await p.getByText('撤销完成',{exact:true}).first().waitFor()
  await p.getByRole('button',{name:'关闭弹窗'}).click()
  await p.getByRole('button',{name:/新建学业规划/}).click()
  await ask('我已经保存的路线是什么目标？我标了哪个阶段完成？')
 }
 if(step==='6'){
  await ask('我想学深度学习，这门课怎么样？')
  assert.match(log.at(-1).message,/BDT208/)
  await ask('我想往机器学习方向走，请帮我实际规划下学期的课程，目标16学分。')
  assert.ok(log.at(-1).cards.planCourses?.length)
 }
 if(['A','B','C'].includes(step)){
  p.setDefaultTimeout(15000)
  const [base,goal,course,other,next,target]={
    A:['会一点编程','数据分析','程序设计基础','人工智能伦理与数据治理','机器学习',16],
    B:['数学基础比较薄弱','网络安全','计算机网络','程序设计基础','商业数据可视化',15],
    C:['对算法很感兴趣','图像识别','数据结构与算法分析','计算机网络','数据工程',17]
  }[step]
  await ask('我是2024级数据科学与大数据技术专业的学生，'+base+'，想往'+goal+'方向走。先给我一句入门建议。')
  await ask('请帮我填档案，'+course+'已通过，'+other+'还在修。')
  const save=p.getByRole('button',{name:'确认保存 2 门课'})
  if(await save.count()===0)await ask('请生成修读记录草稿：'+course+'已通过，'+other+'在修。')
  await save.click()
  await p.getByText(/已保存到个人档案/).waitFor()
  const data=await workspace()
  await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
  await p.getByLabel('发展目标',{exact:true}).fill(goal)
  await p.getByLabel('能力自述').fill(base)
  await p.getByText('保存个人资料',{exact:true}).click()
  await p.getByText('个人目标及能力自述已保存。').waitFor()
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
  const recalled=log.at(-1).cards?.saved_pathway
  if(recalled)await p.getByRole('region',{name:'已保存的个人路线'}).getByText(recalled.goal,{exact:false}).first().waitFor()
  await ask('我的发展目标改成了'+next+'，按新目标重新推荐两门课。')
  await makeRoute(next)
  await ask('以后每学期我倾向修'+target+'学分左右，请记住这个长期偏好。')
  const authorize=p.getByRole('button',{name:/授权记忆操作/}).last()
  await authorize.waitFor({timeout:5000}).catch(async()=>{await p.getByText('申请确认',{exact:true}).last().click()})
  await authorize.waitFor()
  {
    await authorize.click()
    await p.locator('.memory-item').filter({hasText:'已确认'}).first().waitFor()
    log.push({preference:target,confirmed:true})
  }
  await ask('请按我的已确认偏好和新的'+next+'目标，为我生成下学期课程修读方案。')
 }
 await p.screenshot({path:out+'.png'})
 }finally{await b.close()}
})()
