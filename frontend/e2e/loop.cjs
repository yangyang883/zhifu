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
 await p.goto('http://127.0.0.1:5197/')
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
  log.push({text,message:r.message,stages:events.map(x=>x.stage).filter(Boolean),cards:last.cards,request:r.request_id})
  fs.writeFileSync(out+'.json',JSON.stringify(log,null,2))
  console.log(r.message.slice(0,180),Object.keys(last.cards||{}))
  await p.locator('.message.assistant').last().waitFor()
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
 await p.screenshot({path:out+'.png'})
 }finally{await b.close()}
})()
