/* Replay real (desensitized) acceptance records through the Vue workbench and
 * capture screenshots at fixed viewports. Usage: node scripts/replay-capture.cjs before|after
 * No production code is modified; API responses are intercepted via Playwright routes. */
const fs = require('fs')
const path = require('path')
const { chromium } = require('@playwright/test')

const PHASE = process.argv[2] || 'before'
const HERE = __dirname
const FRONTEND = path.join(HERE, '..')
const ROOT = path.join(FRONTEND, '..')
const OUT = path.join(FRONTEND, 'screenshots', PHASE)
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://127.0.0.1:5185'

const f08c = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests/acceptance/final08c/f08c_result_v2.json')))
const f08b = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests/acceptance/final08b/final08b_result.json')))

const curriculum = { cohort: 2024, major_code: '120102', program_track: 'none', curriculum_id: 'uibe-2024-120102-none', curriculum_version: '2024' }
const WS = 'c2540cfad96fe513'
const SID = f08c.sessions[WS]
const rec = (id) => f08c.results.find(r => r.id === id)
const recByMsg = (frag) => f08c.results.find(r => r.message.includes(frag))

function splitSources(answer) {
  const lines = answer.split('\n')
  const idx = lines.findIndex(l => l.trim() === '官方来源')
  const body = (idx >= 0 ? lines.slice(0, idx) : lines).join('\n').trim()
  const sources = []
  if (idx >= 0) for (const l of lines.slice(idx + 1)) {
    const m = l.match(/^\[(\d+)\]\s+(.+?)\s+·\s+第\s*(\d+)\s*页/)
    if (m) sources.push({ id: Number(m[1]), file: m[2], page: Number(m[3]) })
  }
  return { body, sources }
}

const personal = {
  major_name: '信息管理与信息系统',
  curriculum,
  state_version: 3,
  workspaces: [
    { workspace: WS, name: '2024级信息管理与信息系统', key: curriculum, major_name: '信息管理与信息系统', version: '2024', coverage: 'PARTIAL', official_verified: true },
    { workspace: 'd1857669502edf43', name: '2025级数字贸易实验班', key: { cohort: 2025, major_code: '080910T', program_track: '数字贸易实验班', curriculum_id: 'uibe-2025-080910T-数字贸易实验班', curriculum_version: '2025' }, major_name: '数字贸易实验班', version: '2025', coverage: 'PARTIAL', official_verified: true }
  ],
  profile: { goal: '往数据库系统开发方向发展', strengths: 'Python 编程基础较好', difficulties: '概率统计比较吃力', study_note: '正在学习数据库相关课程，希望补强统计基础。' },
  course_options: [{ code: 'BDT214', name: '数据库系统与前沿技术' }, { code: 'BDT106', name: '计算与数据科学导论' }, { code: 'BDT201', name: '操作系统原理' }],
  records: [
    { code: 'BDT106', name: '计算与数据科学导论', credits: 3, status: 'PASSED', grade: 88, source_type: 'USER_DECLARED' },
    { code: 'BDT201', name: '操作系统原理', credits: 4, status: 'IN_PROGRESS', source_type: 'USER_DECLARED' }
  ],
  confirmed_preferences: [{ memory_id: 'm1', content: '{"key":"target_credits","params":{"value":16}}' }],
  catalog: { activated: true, coverage: 'PARTIAL', file: '2024/09_信息学院本科培养方案.pdf' },
  diagnosis: {
    record_status: 'PARTIAL', credits: { PASSED: 31, IN_PROGRESS: 4 }, mandatory_known: true,
    mandatory_missing: ['BDT214'], unknown_credits: ['实践环节'], limitations: '个人录入用于自查，学分以当前培养方案目录为准。',
    audit: { curriculum, coverage: 'PARTIAL', rule_issues: [
      { rule_id: 'GRAD-TOTAL', status: 'UNKNOWN', message: '毕业最低总学分 171 学分，个人记录不完整，暂无法确认缺口。', evidence_level: 'SOURCE_BACKED', source_ref: '2024/09_信息学院本科培养方案.pdf · 第 42 页' }
    ], evidence_refs: ['2024/09_信息学院本科培养方案.pdf · 第 42 页'] }
  },
  pathways: [{ version: 1, goal: '数据库系统开发方向', stages: [
    { text: '打牢数据库与统计基础', completed: true }, { text: '完成数据库系统前沿技术课程', completed: false }, { text: '做一个数据建模小项目', completed: false }
  ] }],
  drafts: [], official: []
}

function turnResponse(message) {
  let r, cards = {}, answerText = ''
  if (message.includes('数据库系统开发') || message.includes('推荐')) {
    answerText = '结合你的目标与基础，我从专业课程里挑了 3 门最值得先看的课。课程类别与学分以官方目录为准，具体教学内容请对照大纲。'
    const recs = f08b.turns.find(t => t.recommendations && t.recommendations.length)?.recommendations || []
    cards = {
      answer: answerText, tools: ['recommend_courses: ok'], sources: [{ id: 1, file: '2024/09_信息学院本科培养方案.pdf', page: 37 }],
      recommendationTrace: { ...(rec('R2') || rec('R1')).trace, build: '4194167', protocol: 'native', pid: 1234, task: 'recommend', candidates: 12, returned: 3, publication: 'published', status: 'ok', userCount: 3, matching: { catalog: 24, program: 18, shared: 6, searched: 24, recalled: 12, scored: 8, strategy: '目录范围过滤 + 能力分层匹配', objectives: [{ skill: '数据库系统原理', terms: ['数据库'], capabilities: ['数据管理'], domains: ['数据库'], synonyms: [], weight: '1.0', mastery: '0.2', severity: '0.8', gap: 'build', foundation: 'unknown' }], externalInfo: '按分析性能力标签匹配' } },
      recommend_courses: { operation: 'recommend', limitations: '推荐是基于目录与分析性能力标签的相对比较，不代表成绩、课程质量或修读资格。', recommendations: recs.map((x, i) => ({
        course: { code: x.code, name: x.name, credits: 4, category: x.category, reference: 'turn:1' },
        reason: x.reason, skill: x.skill, score: x.score, match_basis: { source: 'course', term: x.skill, level: 'capability', factor: 0.8 },
        gap: 'build', foundation: 'unknown', prerequisite_status: 'UNKNOWN', caution: '官方先修待核实'
      })) }
    }
  } else if (message.includes('先修') || message.includes('凭什么') || message.includes('没进')) {
    r = rec('R7') || recByMsg('先修'); const s = splitSources(r.answer)
    cards = { answer: s.body, tools: r.tools, sources: r.sources, recommendationTrace: { ...r.trace, build: '4194167', protocol: 'native', pid: 1234 } }
  } else if (message.includes('培养方案') || message.includes('学分') || message.includes('毕业')) {
    r = rec('R5'); const s = splitSources(r.answer)
    cards = { answer: s.body, tools: r.tools, sources: r.sources, recommendationTrace: { ...r.trace, build: '4194167', protocol: 'native', pid: 1234 } }
  } else if (message.includes('BDT214') || message.includes('代码') || message.includes('多少学分') || message.includes('页码')) {
    r = rec('R2'); const s = splitSources(r.answer)
    cards = { answer: s.body, tools: r.tools, sources: r.sources, recommendationTrace: { ...r.trace, build: '4194167', protocol: 'native', pid: 1234 } }
  } else {
    r = rec('R1') || rec('R8')
    cards = { answer: r.answer, tools: [], sources: [], recommendationTrace: { ...r.trace, build: '4194167', protocol: 'native', pid: 1234 } }
  }
  if (message.includes('规划') || message.includes('学分组合')) {
    const plan = {
      request_id: 'plan-1', student_id: 'demo', curriculum, is_simulated: false, planning_status: 'OK', plan_version: null,
      plan_candidates: [
        { candidate_id: 'cand-a', label: '方案 A', course_codes: ['BDT214', 'BDT106', 'BDT201'], total_credits: 11, valid: true, has_unknown: true, unknown_count: 1, is_simulated: false,
          hard_issues: [{ rule_id: 'TIME', code: 'TIME_CONFLICT', status: 'UNKNOWN', message: '教学班上课时间待核实。' }], unmet_preferences: ['上课时间待核实'], diff_summary: '优先安排专业核心。' },
        { candidate_id: 'cand-b', label: '方案 B', course_codes: ['BDT214', 'BDT106'], total_credits: 7, valid: true, has_unknown: true, unknown_count: 1, is_simulated: false,
          hard_issues: [{ rule_id: 'TIME', code: 'TIME_CONFLICT', status: 'UNKNOWN', message: '教学班上课时间待核实。' }], unmet_preferences: [], diff_summary: '减少一门课，留出自主学习空间。' }
      ], truncated: false, errors: [], warnings: [], relaxations: [], scenario_diff: null
    }
    cards.planning = plan
  }
  return {
    request_id: 'req-' + Math.random().toString(16).slice(2), session_id: SID, student_id: 'demo',
    status: 'ok', source: 'qwen', coverage: 'PARTIAL', curriculum,
    message: cards.answer || answerText, plans: [], issues: [], state_delta: [], memory_candidates: [],
    planning: cards.planning || null, cards
  }
}

async function routeApi(page, mode = 'normal') {
  await page.route(url => {
    const p = new URL(url).pathname
    return p.startsWith('/api/')
  }, async route => {
    const url = route.request().url(), method = route.request().method()
    const json = (data, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (url.includes('/api/curricula') && method === 'GET') return mode === 'error' ? json({ message: '服务暂不可用' }, 503) : json([curriculum])
    if (url.includes('/api/local-workspaces')) return json(personal.workspaces)
    if (url.includes('/api/sessions') && method === 'POST') return json({ session_id: SID, state_version: 3 }, 201)
    if (url.includes('/api/sessions/')) return json({ session_id: SID, state_version: 3, revision: 2, curriculum, result: null, memories: [] })
    if (url.includes('/api/personal-workspace/intake')) return json({ curriculum, state_version: 3, needed: false, courses: [] })
    if (url.includes('/api/personal-workspace') && method === 'GET') return json(personal)
    if (url.includes('/api/chat/turn')) {
      const body = JSON.parse(route.request().postData() || '{}')
      return json(turnResponse(body.message || ''))
    }
    return json({})
  })
}

const VIEWPORTS = [
  { name: '1366x768', width: 1366, height: 768 },
  { name: '1440x900', width: 1440, height: 900 },
  { name: '1920x1080', width: 1920, height: 1080 },
  { name: 'mobile', width: 390, height: 844 }
]

async function shoot(page, name) {
  await page.screenshot({ path: path.join(OUT, name + '.png'), fullPage: false })
  console.log('  shot', name)
}

async function run() {
  const browser = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] })
  for (const vp of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1 })
    const page = await ctx.newPage()
    await routeApi(page)
    await page.goto(BASE + '/', { waitUntil: 'networkidle' })
    await page.waitForTimeout(600)
    console.log('[' + PHASE + ' ' + vp.name + ']')
    await shoot(page, vp.name + '-01-home')

    // open profile dialog (navigation check)
    const navProfile = page.getByRole('button', { name: /学业档案/ }).first()
    if (await navProfile.count()) { await navProfile.click(); await page.waitForTimeout(400); await shoot(page, vp.name + '-02-profile'); await page.getByRole('button', { name: '关闭弹窗' }).click() }

    // send consultation (plain answer)
    await page.locator('#chat-input').fill('结合我的情况说说选课思路就好，不用列具体课程。')
    await page.getByRole('button', { name: '发送消息' }).click()
    await page.waitForTimeout(1200)
    await shoot(page, vp.name + '-03-consult')

    // single course lookup with sources
    await page.locator('#chat-input').fill('BDT214这门课的学分和类别是什么？')
    await page.getByRole('button', { name: '发送消息' }).click()
    await page.waitForTimeout(1200)
    await shoot(page, vp.name + '-04-course')
    const src = page.getByText(/展开官方来源/)
    if (await src.count()) { await src.first().click(); await page.waitForTimeout(300); await shoot(page, vp.name + '-05-sources') }

    // recommendation
    await page.locator('#chat-input').fill('从专业课程里推荐3门最值得先看的课')
    await page.getByRole('button', { name: '发送消息' }).click()
    await page.waitForTimeout(1400)
    await shoot(page, vp.name + '-06-recommend')

    // planning board (mock mode for real plan fixture)
    if (vp.name !== 'mobile') {
      await page.getByRole('button', { name: '我的规划看板', exact: true }).click()
      await page.waitForTimeout(400)
      await shoot(page, vp.name + '-07-board')
      const cmp = page.getByRole('button', { name: '对比', exact: true })
      if (await cmp.count() && !(await cmp.isDisabled())) { await cmp.click(); await page.waitForTimeout(300); await shoot(page, vp.name + '-08-compare'); await page.getByRole('button', { name: '关闭弹窗' }).click() }
    }
    await ctx.close()
  }

  // mock-mode scenario screenshots at 1440x900 (real UI fixture: board/compare/memory/empty)
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  await page.goto(BASE + '/?mode=mock', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  await page.getByRole('button', { name: /制定学期规划/ }).click()
  await page.waitForTimeout(700)
  await page.getByRole('button', { name: '我的规划看板', exact: true }).click()
  await page.waitForTimeout(300)
  await shoot(page, 'mock-01-board')
  await page.getByRole('button', { name: '对比', exact: true }).click()
  await page.waitForTimeout(300)
  await shoot(page, 'mock-02-compare')
  await page.getByRole('button', { name: '关闭弹窗' }).click()
  await ctx.close()
  await browser.close()
  console.log('DONE', PHASE, OUT)
}
run().catch(e => { console.error(e); process.exit(1) })
