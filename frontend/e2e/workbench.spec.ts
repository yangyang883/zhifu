import { test, expect } from '@playwright/test'
test('planning, memory confirmation and curriculum isolation',async({page})=>{
 await page.goto('/');await expect(page.getByRole('heading',{name:'每一步， 都朝着你的方向。'})).toBeVisible()
 await page.getByRole('button',{name:'规划下学期课程'}).click();await expect(page.locator('.message.assistant')).toHaveCount(1)
 await page.getByRole('button',{name:'对比',exact:true}).click();await expect(page.getByRole('dialog')).toBeVisible();await page.getByRole('button',{name:'关闭弹窗'}).click()
 await page.locator('#chat-input').fill('请记住以后不要安排早八');await page.getByRole('button',{name:'发送消息'}).click();await page.getByRole('button',{name:'保存到本机',exact:true}).click();await expect(page.getByText('已保存在本机演示区',{exact:true})).toBeVisible()
 await page.getByRole('combobox',{name:'培养方案',exact:true}).selectOption({index:2});await expect(page.locator('.message')).toHaveCount(0);await expect(page.locator('.plan-overview')).toHaveCount(0)
 await page.getByRole('button',{name:/删除偏好/}).click();await expect(page.locator('.memory-item')).toHaveCount(0)
})
test('mobile has no horizontal overflow and supports results tab',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.goto('/');await expect(page.locator('.mobile-tabs')).toBeVisible()
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
 await page.locator('.mobile-tabs button').nth(1).click();await expect(page.locator('.plan-overview')).toBeVisible()
 await page.screenshot({path:'test-results/mobile.png',fullPage:true})
})
test('backend failure is visible without demo fallback',async({page})=>{
 await page.route('**/api/curricula',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({message:'服务暂不可用'})}));await page.goto('/');await page.getByRole('combobox',{name:'数据连接模式'}).selectOption('api');await expect(page.getByRole('alert')).toContainText('服务暂不可用');await expect(page.locator('.plan-overview')).toHaveCount(0)
})
test('desktop preview',async({page})=>{await page.goto('/');await page.screenshot({path:'test-results/desktop.png',fullPage:true})})
test('ultrawide workspace fills available width and college logo loads',async({page})=>{
 await page.setViewportSize({width:2560,height:1440});await page.goto('/')
 const logo=page.getByRole('img',{name:/人工智能与数据科学学院院徽/});await expect(logo).toBeVisible()
 await expect.poll(()=>logo.evaluate((img:HTMLImageElement)=>img.naturalWidth)).toBeGreaterThan(0)
 const board=await page.locator('.results-pane').boundingBox();expect(board!.x+board!.width).toBeGreaterThan(2535)
 const workspace=await page.locator('.workspace').boundingBox();const sidebar=await page.locator('.sidebar').boundingBox();expect(Math.abs(workspace!.x-sidebar!.width)).toBeLessThan(2)
 await page.screenshot({path:'test-results/ultrawide.png',fullPage:true})
})
