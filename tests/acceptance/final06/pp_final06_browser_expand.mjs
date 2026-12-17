import { chromium } from '/workspace/zhifu-catalog-base/frontend/node_modules/@playwright/test/index.mjs'
import fs from 'fs'
const OUTDIR='/workspace/FINAL-06-验收截图'
const CASES=JSON.parse(fs.readFileSync('/tmp/pp_final06_browser_payload.json','utf8'))
const BASE='http://127.0.0.1:3600'
const browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium',args:['--no-sandbox']})
for(const [tag,idx,label] of [['02_官方课程及政策来源',1,'展开官方来源'],['04_学期规划与候选对比',3,'展开']]){
  const c=CASES[idx]; const page=await browser.newPage({viewport:{width:1440,height:1000}})
  await page.addInitScript(({ws,sid,curriculum})=>{sessionStorage.setItem('local-workspace',ws);sessionStorage.setItem('pathpilot-current-session'+ws,JSON.stringify({id:sid,curriculum}))},{ws:c.ws,sid:c.sid,curriculum:c.curriculum})
  await page.route('**/api/chat/turn',r=>r.fulfill({status:200,contentType:'application/x-ndjson',body:c.ndjson}))
  await page.goto(BASE+'/',{waitUntil:'networkidle'}); await page.waitForTimeout(600)
  await page.locator('#chat-input').fill('（展示回放）'); await page.getByRole('button',{name:'发送消息'}).click(); await page.waitForTimeout(1800)
  const links=await page.getByText(/展开|查看|来源|候选|方案/).allTextContents()
  for(const t of ['展开官方来源','更多操作','查看逐项风险和依据','查看计算依据','查看自查依据']){
    const l=page.getByText(t,{exact:false}).first()
    if(await l.count()){ try{await l.click({timeout:1500})}catch{} }
  }
  await page.waitForTimeout(700)
  const body=(await page.locator('body').innerText()).slice(0,6000)
  const shot=`${OUTDIR}/final06_${tag}_展开.png`
  await page.screenshot({path:shot})
  console.log(tag,'links=',links.slice(0,12),'has_page=',/第\s*\d+\s*页/.test(body),'has_pdf=/\\.pdf/.test(body)','shot=',shot)
  console.log('  body_excerpt:',body.replace(/\n/g,' | ').slice(0,600))
  await page.close()
}
await browser.close()
