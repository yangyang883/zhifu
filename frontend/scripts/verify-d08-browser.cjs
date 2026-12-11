
const { chromium } = require(process.cwd()+'/node_modules/@playwright/test');
const fs=require('fs');
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 const events=[], rounds=[], jobs=[];
 const dir=process.env.D08_OUTPUT;
 const sanitize=x=>JSON.parse(JSON.stringify(x).replace(/(确认 )[0-9a-f]{32}/g,'$1[REDACTED]'));
 await page.addInitScript(token=>sessionStorage.setItem('pathpilot-dev-token',token),process.env.PATHPILOT_DEV_TOKEN);
 page.on('response',r=>{
   if(!r.url().includes('/api/'))return;
   jobs.push((async()=>{
     const request=r.request();
     events.push(sanitize({method:request.method(),path:new URL(r.url()).pathname,status:r.status(),
        version:await request.headerValue('x-state-version'),request:request.postDataJSON(),body:await r.json()}));
   })().catch(()=>{}));
 });
 try {
   await page.goto('http://127.0.0.1:5186');
   const select=page.getByRole('combobox',{name:'培养方案',exact:true});
   await select.selectOption({index:1});
   const capture=async name=>rounds.push({name,board:await page.locator('.results-pane').textContent(),alert:await page.getByRole('alert').allTextContents()});
   const chat=async(name,text)=>{
     await page.locator('#chat-input').fill(text);
     const wait=page.waitForResponse(r=>r.url().endsWith('/api/chat/turn'),{timeout:47000}).catch(()=>null);
     await page.getByRole('button',{name:'发送消息'}).click();
     const response=await wait;
     await page.waitForTimeout(200);
     await capture(name);
     return response?.json().catch(()=>null);
   };
   await chat('A',process.env.D08_MODE==='mock'?'查学分':'请帮我看看目前的学分完成情况。');
   await page.screenshot({path:dir+'/desktop-audit.png',fullPage:true});
   await chat('B18',process.env.D08_MODE==='mock'?'尽量修18学分':'帮我规划下学期的课程，我希望尽量修18个学分。');
   await chat('B15',process.env.D08_MODE==='mock'?'改为12学分':'把目标学分改成15，其他要求保持不变。');
   if(process.env.D08_SCENARIO_ONLY) {
     await chat('G-simulation','如果下学期少修3学分');
     await page.screenshot({path:dir+'/desktop-scenario.png',fullPage:true});
     const forbidden = await page.evaluate(async token => (await fetch('/api/sessions/second-student-session',{
       headers:{Authorization:'Bearer '+token}
     })).status,process.env.PATHPILOT_DEV_TOKEN);
     rounds.push({name:'F-other-student-session',status:forbidden});
     return;
   }
   await chat('C68','下学期必须修6到8个学分。');
   await chat('C3','改成必须修3个学分，其他条件保持不变。');
   await chat('CU','取消刚才的学分限制。');
   await chat('D','随便看看。');
   await page.screenshot({path:dir+'/desktop-clarify.png',fullPage:true});
   await page.route('**/api/chat/turn',r=>r.fulfill({status:503,json:{message:'验收注入：服务暂不可用'}}),{times:1});
   await chat('E','请规划下学期课程。');
   const memory = await chat('G-pending','我希望以后都优先选择'+process.env.D08_GROUP+'。');
   const id=memory?.memory_candidates?.[0]?.memory_id;
   const card=page.locator('[data-memory-id]').filter({hasText:'待确认'});
   if(id && await card.count()) {
     const authorize=async name=>{
       const button=page.getByRole('button',{name:'授权记忆操作'});
       if(!await button.count())return;
       const response=page.waitForResponse(r=>r.url().endsWith('/api/chat/turn'));
       await button.click();
       await response;
       await page.waitForTimeout(250);
       await capture(name);
     };
     const proposed = page.waitForResponse(r=>r.url().endsWith('/api/chat/turn'));
     await page.getByRole('button',{name:'申请确认'}).click();
     await proposed;
     await page.waitForTimeout(350);
     await capture('G-propose-confirm');
     await authorize('G-confirm');
     await page.getByRole('button',{name:/新建学业规划/}).click();
     await chat('G-cross-session','请按我的已确认偏好规划下学期课程。');
     const deleting = page.waitForResponse(r=>r.url().endsWith('/api/chat/turn'));
     await page.getByRole('button',{name:'申请删除'}).click();
     await deleting;
     await page.waitForTimeout(350);
     await capture('G-propose-delete');
     await authorize('G-delete');
     await chat('G-replan','请重新规划下学期课程。');
   }
   await page.reload();
   await select.locator('option').nth(1).waitFor({state:'attached'});
   await page.waitForTimeout(400);
   await capture('F-refresh');
   await page.setViewportSize({width:390,height:844});
   await page.locator('.mobile-tabs button').nth(1).click();
   rounds.push({name:'H-mobile',fits:await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)});
   await page.screenshot({path:dir+'/mobile.png',fullPage:true});
 } finally {
   await Promise.allSettled(jobs);
   fs.writeFileSync(dir+'/browser.json',JSON.stringify(sanitize({events,rounds}),null,2));
   await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1});
