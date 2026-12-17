// FINAL-06 真实浏览器展示验收：把 24 轮已采集的真实回答/卡片以产品契约 NDJSON 回放，
// 拦截 /api/chat/turn，零模型调用；第 6 类注入真实 504 failure 检查恢复入口。
import { chromium } from '/workspace/zhifu-catalog-base/frontend/node_modules/@playwright/test/index.mjs'
import fs from 'fs'

const OUTDIR = '/workspace/FINAL-06-验收截图'
fs.mkdirSync(OUTDIR, { recursive: true })
const CASES = JSON.parse(fs.readFileSync('/tmp/pp_final06_browser_payload.json', 'utf8'))
const BASE = 'http://127.0.0.1:3600'
const LEAK = /active_constraints|saved_personal_profile|effective_confirmed_preferences|recommendationTrace|call_id|candidate_id|E-TURN-BUDGET|GATEWAY_TIMEOUT|UNKNOWN|PASSED|IN_PROGRESS|state_delta|trace\.task|tool_calls|memory_extract_skipped|plan_basis|goal_courses/
const MD_BAD = /\\\*|^#{1,6}\s*$|\|\s*\|/m
const browser = await chromium.launch({ headless: true, executablePath: '/usr/bin/chromium', args: ['--no-sandbox'] })
const rows = []

for (const c of CASES) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  await page.addInitScript(({ ws, sid, curriculum }) => {
    sessionStorage.setItem('local-workspace', ws)
    sessionStorage.setItem('pathpilot-current-session' + ws, JSON.stringify({ id: sid, curriculum }))
  }, { ws: c.ws, sid: c.sid, curriculum: c.curriculum })
  await page.route('**/api/chat/turn', route => route.fulfill({
    status: 200, contentType: 'application/x-ndjson', body: c.ndjson,
  }))
  await page.goto(BASE + '/', { waitUntil: 'networkidle' })
  await page.waitForTimeout(700)
  await page.locator('#chat-input').fill('（展示回放）')
  await page.getByRole('button', { name: '发送消息' }).click()
  await page.waitForTimeout(2200)
  const domTexts = await page.locator('.markdown-answer').allInnerTexts()
  const dom = domTexts.join('\n')
  const body = (await page.locator('body').innerText()).slice(0, 8000)
  const key = (c.ndjson.match(/"text":"([^"\\]{6,30})/) || [])[1] || ''
  const consistent = dom.length > 0 && (!key || dom.includes(key.slice(0, 6)))
  const sourcesBlock = body.includes('官方来源')
  const sourcesEmpty = sourcesBlock && !/\[\d+\]\s*\S/.test((body.split('官方来源')[1] || '').slice(0, 500))
  const sentences = dom.split(/[。！？\n]/).map(s => s.trim()).filter(s => s.length >= 14)
  const duplicates = [...new Set(sentences.filter((s, i) => sentences.indexOf(s) !== i))].slice(0, 3)
  const shot = `${OUTDIR}/final06_${c.tag}.png`
  await page.screenshot({ path: shot })
  const row = {
    tag: c.tag, turn: c.turn, note: c.note, ws: c.ws, sid: c.sid.slice(0, 10),
    curriculum: c.curriculum.curriculum_id, replayed_real_answer: true, model_calls: 0,
    message_len: c.message_len, dom_len: dom.length, consistent,
    internal_field_leak: LEAK.test(dom) || LEAK.test(body.slice(0, 4000)),
    markdown_bad: MD_BAD.test(dom), duplicate_paragraphs: duplicates,
    sources_block: sourcesBlock, sources_empty: sourcesEmpty,
    history_marked: /上一轮|历史结果|本轮/.test(body),
    dom_head: dom.slice(0, 260), shot,
  }
  rows.push(row)
  console.log(JSON.stringify({ ...row, dom_head: undefined }))
  await page.close()
}

// 第 6 类：注入真实 504 failure 事件（S1-T2 首次失败，脱敏），检查恢复入口
{
  const c = CASES[0]
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  await page.addInitScript(({ ws, sid, curriculum }) => {
    sessionStorage.setItem('local-workspace', ws)
    sessionStorage.setItem('pathpilot-current-session' + ws, JSON.stringify({ id: sid, curriculum }))
  }, { ws: c.ws, sid: c.sid, curriculum: c.curriculum })
  const failure = {
    failure: {
      request_id: 'd854bb0a6320461988e53fc745ac46ea', session_id: null, student_id: null,
      status: 'error', curriculum: null, coverage: 'PENDING',
      message: '模型回复超时了，可以直接重试。', source: 'system', state_delta: [],
      audit: null, planning: null, plans: [], issues: [], memory_candidates: [],
      error: { code: 'GATEWAY_TIMEOUT', message: '模型回复超时了，可以直接重试。' },
    }, status: 504,
  }
  await page.route('**/api/chat/turn', route => route.fulfill({
    status: 200, contentType: 'application/x-ndjson', body: JSON.stringify(failure) + '\n',
  }))
  await page.goto(BASE + '/', { waitUntil: 'networkidle' })
  await page.waitForTimeout(600)
  const t0 = Date.now()
  await page.locator('#chat-input').fill('（异常恢复检查）')
  await page.getByRole('button', { name: '发送消息' }).click()
  await page.waitForTimeout(2200)
  const body = (await page.locator('body').innerText()).slice(0, 4000)
  const shot = `${OUTDIR}/final06_06_异常状态与恢复入口.png`
  await page.screenshot({ path: shot })
  const row = {
    tag: '06_异常状态与恢复入口', note: '真实 504 failure 事件注入，不发模型请求',
    error_shown: body.includes('模型回复超时了，可以直接重试。'),
    retry_entry: /重试|重新发送|刷新/.test(body),
    infinite_loading: (await page.locator('.loading,.spinner,[aria-busy="true"]').count()) > 0,
    elapsed_s: (Date.now() - t0) / 1000, internal_field_leak: LEAK.test(body), shot,
  }
  rows.push(row)
  console.log(JSON.stringify(row))
  await page.close()
}
await browser.close()
fs.writeFileSync('/tmp/pp_final06_browser_result.json', JSON.stringify(rows, null, 1))
console.log('DONE', rows.length, 'browser checks')
