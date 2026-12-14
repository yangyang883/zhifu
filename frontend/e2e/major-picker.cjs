const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const live = process.env.MAJOR_SYNTHETIC === '1'
const url = live ? process.env.LOOP_URL : 'http://127.0.0.1:4182/'
;(async()=>{
  const browser = await chromium.launch({channel:'msedge'})
  try {
    const p = await browser.newPage({viewport:{width:1360,height:920}})
    p.setDefaultTimeout(15000)
    if(live)await p.addInitScript(()=>{
      const original=window.fetch
      window.fetch=async(...args)=>{
        const r=await original(...args)
        if(r.url.endsWith('/chat/turn'))window.lastTurn=r.clone().text()
        return r
      }
    })
    p.on('dialog',d=>d.accept())
    // Reproduce loss of the secondary endpoint. The authenticated profile still carries the catalog.
    await p.route('**/api/local-workspaces',r=>r.abort())
    const box = name=>p.getByRole('combobox',{name,exact:true})
    const year=box('年级'), major=box('专业')
    let catalog=[]
    const verify=async(y,code,track='none')=>{
      await major.waitFor()
      assert.equal(await year.inputValue(),y)
      assert.equal(await major.inputValue(),code)
      const response=await p.waitForFunction(()=>document.querySelector('.active-student')?.textContent)
      const text=await response.jsonValue()
      assert.ok(text.includes(y))
      const selected=await major.locator('option:checked').innerText()
      assert.ok(text.includes(selected.replace('（双学士）','')))
      if(track!=='none')assert.ok(text.includes(track))
      const fetchProfile=p.waitForResponse(r=>r.url().endsWith('/personal-workspace') && r.request().method()==='GET')
      await p.getByRole('button',{name:'学业档案',exact:true}).first().click()
      const profile=await (await fetchProfile).json()
      catalog=profile.workspaces
      const dialog=p.getByRole('dialog')
      const intro=await dialog.locator('.dialog-intro').first().innerText()
      assert.equal(profile.curriculum.cohort,Number(y))
      assert.equal(profile.curriculum.major_code,code)
      assert.equal(profile.curriculum.program_track,track)
      assert.ok(intro.includes(y+'级') && intro.includes(selected.replace('（双学士）','')),intro)
      if(track!=='none')assert.ok(intro.includes(track))
      assert.ok(profile.catalog.file.startsWith(y+'/'))
      assert.ok((await dialog.innerText()).includes(profile.catalog.file))
      console.log(intro,profile.catalog.file)
      await dialog.getByRole('button',{name:'关闭弹窗'}).click()
    }
    const change=async(y,code,track='none')=>{
      if(await year.inputValue()!==y){
        await year.selectOption(y)
        assert.equal(await major.inputValue(),'')
      }
      const nav=p.waitForEvent('framenavigated')
      await major.selectOption(code)
      if(code==='080910T')await box('培养方向').selectOption({label:track==='none'?'普通班':track})
      await nav
      await verify(y,code,track)
    }
    await p.goto(url)
    await verify('2024','080910T')
    assert.deepEqual(await year.locator('option').allTextContents(),['2024级','2025级'])
    for(const y of ['2024','2025']){
      await year.selectOption(y)
      const names=await major.locator('option:not([disabled])').allTextContents()
      console.log(y,names.join(' / '))
      assert.equal(names.length,6)
      assert.equal(names.includes('电子商务'),y==='2024')
      assert.equal(names.includes('智能科学与技术'),y==='2025')
    }
    await p.getByRole('button',{name:'取消切换'}).click()
    await p.locator('#chat-input').fill('保留草稿')
    await year.selectOption('2025')
    await major.selectOption('080717T')
    await p.getByText('放弃未保存内容并切换').waitFor()
    await p.getByRole('button',{name:'取消切换'}).click()
    assert.equal(await p.locator('#chat-input').inputValue(),'保留草稿')
    await p.locator('#chat-input').fill('')
    await change('2025','080717T')
    await p.reload()
    await verify('2025','080717T')
    const ask=async(name,cohort)=>{
      const res=p.waitForResponse(r=>r.url().endsWith('/chat/turn'),{timeout:120000})
      await p.locator('#chat-input').fill('根据当前档案，我是哪一级、什么专业？请从我的专业目录中举一门课，附课号和学分。')
      await p.getByRole('button',{name:'发送消息'}).click()
      await (await res).finished()
      const events=(await p.evaluate(()=>window.lastTurn)).trim().split('\n').map(s=>JSON.parse(s))
      const {result,cards}=events.at(-1)
      console.log(result?.source,result?.message?.slice(0,220),cards?.tools)
      assert.equal(result?.source,'qwen')
      assert.equal(result?.curriculum?.cohort,cohort)
      assert.ok(cards?.tools.some(t=>/^(search_courses|course_details): ok/.test(t)))
      assert.ok(result.message.includes(name)&&result.message.includes(String(cohort)))
      await p.locator('.message.assistant').filter({hasText:result.request_id}).waitFor()
    }
    if(live)await ask('人工智能',2025)
    await change('2024','110209W')
    if(live)await ask('电子商务',2024)
    await change('2025','080910T','数字贸易实验班')
    await change('2024','080910T')
    if(!live){
      assert.equal(catalog.length,14)
      for(const {key} of catalog){
        if(key.cohort===2024 && key.major_code==='080910T' && key.program_track==='none')continue
        await change(String(key.cohort),key.major_code,key.program_track)
      }
    }
    await p.setViewportSize({width:390,height:844})
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  }finally{await browser.close()}
})()
