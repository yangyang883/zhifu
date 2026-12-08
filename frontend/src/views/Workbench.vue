<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import Icon from '../components/AppIcon.vue'
import { createWorkbench } from '../stores/workbench'
import { clearDevelopmentToken, getHealth, hasDevelopmentToken, setDevelopmentToken } from '../api/client'
import { courses, demoCredits, majorName } from '../mocks/chat'
import { candidateStatus, coverageLabel, keyOf, planLabel, safeExternalUrl, sameCurriculum, type Mode } from '../domain'
import type { RuleIssue } from '../types/contracts'
import '../style.css'

const vm=reactive(createWorkbench())
const input=ref(''), mobileNav=ref(false), mobileTab=ref('chat')
const dialog=ref<'profile'|'history'|'compare'|'sources'|'help'|'connection'|null>(null)
const apiTokenInput=ref(''), apiTokenReady=ref(false)
const apiHealthMessage=ref(''), apiHealthState=ref<'idle'|'ok'|'error'>('idle')
const chatScroll=ref<HTMLElement|null>(null), inputEl=ref<HTMLTextAreaElement|null>(null)
const sourceRule=ref<RuleIssue|null>(null), filter=ref(''), coverageFilter=ref('all')
const dialogEl=ref<HTMLElement|null>(null)
let previousFocus:HTMLElement|null=null
const selectedKey=computed(()=>keyOf(vm.selected))
const sameCurriculumLocal=(c:Parameters<typeof sameCurriculum>[0])=>sameCurriculum(c,vm.selected)
const offered=computed(()=>vm.curricula.filter(c=>(!filter.value || `${c.cohort} ${majorName(c)} ${c.program_track}`.includes(filter.value)) && (coverageFilter.value==='all' || String(c.cohort)===coverageFilter.value)))
const auditRules=computed(()=>vm.shown?.audit?.rule_issues || [])
const auditCounts=computed(()=>({pass:auditRules.value.filter(r=>r.status==='PASS').length,fail:auditRules.value.filter(r=>r.status==='FAIL').length,unknown:auditRules.value.filter(r=>r.status==='UNKNOWN').length}))
const coverage=computed(()=>vm.shown?.coverage || 'PENDING')
const creditRows=computed(()=>vm.mode==='mock' && vm.shown ? demoCredits.map(r=>({...r,earned:vm.selected?.cohort===2025?Math.round(r.earned*.45):r.earned})) : [])
const earned=computed(()=>creditRows.value.reduce((s,r)=>s+r.earned,0))
const total=computed(()=>creditRows.value.reduce((s,r)=>s+r.required,0))
const progress=computed(()=>total.value?Math.round(earned.value/total.value*100):0)
const memoryLabels={long_term:'长期偏好',current_plan:'本次条件',fact:'学业事实',simulation:'模拟条件'}
const draftCourses=ref<{code:string;credits:number;status:string}[]>([])
const draftCode=ref(''),draftCredit=ref(3),draftStatus=ref('PASSED'),draftError=ref('')
watch(selectedKey,()=>{draftCourses.value=[];draftError.value='';try{const saved=JSON.parse(localStorage.getItem('pathpilot-course-draft:'+selectedKey.value) || '[]');if(Array.isArray(saved))draftCourses.value=saved.filter(x=>typeof x.code==='string' && Number.isFinite(x.credits))}catch{/* optional draft */}},{immediate:true})
function addCourse() {
  if(!vm.selected || !draftCode.value.trim() || !Number.isFinite(draftCredit.value) || draftCredit.value<=0 || draftCredit.value>30){draftError.value='请填写课程代码及 0—30 之间的学分。';return}
  if(draftCourses.value.some(c=>c.code===draftCode.value.trim())){draftError.value='这门课程已在草稿中。';return}
  draftCourses.value.push({code:draftCode.value.trim(),credits:draftCredit.value,status:draftStatus.value});draftCode.value='';draftError.value='';persistDraft()
}
function persistDraft(){try{localStorage.setItem('pathpilot-course-draft:'+selectedKey.value,JSON.stringify(draftCourses.value))}catch{draftError.value='本机存储不可用，草稿未保存。'}}
function downloadDraft(){const text='course_code,credits,status\n'+draftCourses.value.map(c=>`"${c.code.replace(/"/g,'""')}",${c.credits},${c.status}`).join('\n');const url=URL.createObjectURL(new Blob(['\uFEFF'+text],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='pathpilot-course-draft.csv';a.click();URL.revokeObjectURL(url)}
function choose(event:Event){const c=vm.curricula.find(c=>keyOf(c)===(event.target as HTMLSelectElement).value);vm.select(c || null)}
function openConnection(){apiTokenInput.value='';apiTokenReady.value=hasDevelopmentToken();apiHealthMessage.value='';apiHealthState.value='idle';dialog.value='connection'}
async function connectApi(){
  if(apiTokenInput.value.trim())setDevelopmentToken(apiTokenInput.value.trim())
  apiTokenReady.value=hasDevelopmentToken()
  if(!apiTokenReady.value){apiHealthState.value='error';apiHealthMessage.value='请先粘贴本机 PATHPILOT_DEV_TOKEN。凭据只保存在当前浏览器标签页的 sessionStorage。';return}
  apiHealthState.value='idle';apiHealthMessage.value='正在检查后端并读取真实培养方案目录…'
  try{
    const health=await getHealth()
    if(health.status!=='ok')throw new Error('后端健康检查未通过。')
    await vm.setMode('api')
    if(vm.error){apiHealthState.value='error';apiHealthMessage.value=vm.error;return}
    apiHealthState.value='ok';apiHealthMessage.value=`健康检查通过；GET /curricula 返回 ${vm.curricula.length} 项。没有用演示目录补齐。`
  }catch(e){apiHealthState.value='error';apiHealthMessage.value=e instanceof Error?e.message:'连接失败'}
}
function clearApiToken(){clearDevelopmentToken();apiTokenReady.value=false;apiTokenInput.value='';apiHealthState.value='idle';apiHealthMessage.value='已清除当前标签页的开发凭据。'}
async function send(text=input.value){if(!text.trim())return;input.value='';mobileTab.value='chat';await vm.send(text);await nextTick();chatScroll.value?.scrollTo({top:chatScroll.value.scrollHeight,behavior:'smooth'})}
function keydown(e:KeyboardEvent){if(e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();void send()}}
function showSources(rule?:RuleIssue){sourceRule.value=rule || null;dialog.value='sources'}
function courseName(code:string){return vm.mode==='mock' ? courses.find(c=>c.code===code)?.name || code : code}
function courseCredits(code:string){return vm.mode==='mock'?courses.find(c=>c.code===code)?.credits:null}
function focusTrap(e:KeyboardEvent){if(e.key!=='Tab')return;const items=dialogEl.value?.querySelectorAll<HTMLElement>('button:not(:disabled),input,select,a[href],textarea');if(!items?.length)return;const first=items[0],last=items[items.length-1];if(e.shiftKey && document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey && document.activeElement===last){e.preventDefault();first.focus()}}
watch(dialog,async value=>{if(value){previousFocus=document.activeElement as HTMLElement;await nextTick();dialogEl.value?.querySelector<HTMLElement>('button')?.focus()}else previousFocus?.focus()})
watch(()=>vm.messages.length,async()=>{await nextTick();chatScroll.value?.scrollTo({top:chatScroll.value.scrollHeight,behavior:'smooth'})})
onMounted(()=>{apiTokenReady.value=hasDevelopmentToken();if(vm.mode==='api')void vm.setMode('api')})
</script>

<template>
  <a class="skip-link" href="#chat-input">跳到对话输入</a>
  <div class="app-shell">
    <button v-if="mobileNav" class="nav-scrim" aria-label="关闭导航" @click="mobileNav=false"></button>
    <aside class="sidebar" :class="{open:mobileNav}" aria-label="主导航">
      <a class="brand" href="#" @click.prevent="vm.newChat();mobileNav=false"><span class="brand-symbol"><Icon name="Compass" :size="27"/></span><span><strong>智辅</strong><small>PathPilot</small></span></a>
      <button class="new-chat" @click="vm.newChat();mobileNav=false"><Icon name="Plus"/>新建学业规划<span class="shortcut">＋</span></button>
      <span class="nav-caption">我的工作空间</span>
      <nav class="nav-list">
        <button class="active" @click="dialog=null;mobileNav=false"><Icon name="MessageSquare"/>规划工作台</button>
        <button @click="dialog='profile';mobileNav=false"><Icon name="BookOpen"/>学业档案<span class="nav-dot"></span></button>
        <button @click="dialog='history';mobileNav=false"><Icon name="History"/>历史方案<span class="nav-count">{{vm.snapshots.length}}</span></button>
      </nav>
      <div class="sidebar-divider"></div><span class="nav-caption">本机方案快照</span>
      <div class="history-list"><button v-for="s in vm.snapshots.slice(0,5)" :key="s.id" @click="vm.openSnapshot(s)"><Icon name="MessageSquare" :size="15"/><span>{{s.title}}</span></button><p v-if="!vm.snapshots.length">保存一份方案，<br>让每次思考都有迹可循。</p></div>
      <div class="sidebar-bottom"><div class="school"><Icon name="GraduationCap" :size="30"/><span>人工智能与数据科学学院<small>学生课程项目 · 非官方系统</small></span></div><button class="help-link" @click="dialog='help'"><Icon name="CircleHelp"/>使用说明与数据边界</button><div class="user-card"><span class="avatar">同</span><span><strong>同学，你好</strong><small>一起规划下一步</small></span><Icon name="Settings2" :size="17"/></div></div>
    </aside>

    <div class="main-shell">
      <header class="topbar"><div class="topbar-title"><button class="icon-button mobile-menu" aria-label="打开导航" @click="mobileNav=true"><Icon name="Menu"/></button><div class="college-brand"><img src="/college-mark.png" alt="人工智能与数据科学学院院徽"/><span><strong>人工智能与数据科学学院</strong><small>智辅 · 学业规划助手</small></span></div><span class="workspace-breadcrumb">学业规划 <span class="breadcrumb">/</span> <strong>工作台</strong></span></div><div class="topbar-actions"><span class="mode-label"><i></i>{{vm.mode==='mock'?'本地演示':'真实后端 API'}}</span><select aria-label="数据连接模式" :value="vm.mode" @change="vm.setMode(($event.target as HTMLSelectElement).value as Mode)"><option value="mock">演示模式</option><option value="api">连接后端</option></select><button class="text-button connection-open" @click="openConnection"><Icon name="Settings2" :size="15"/>连接设置</button><button class="icon-button" aria-label="查看使用说明" @click="dialog='help'"><Icon name="CircleHelp"/></button></div></header>
      <section class="contextbar" aria-label="培养方案选择"><div class="context-symbol"><Icon name="GraduationCap" :size="21"/></div><div class="context-select"><span class="eyebrow">当前培养方案</span><select aria-label="培养方案" :value="selectedKey" @change="choose" :disabled="vm.loading"><option value="">{{vm.loading?'正在读取目录…':'选择年级、专业与培养项目'}}</option><option v-for="c in vm.curricula" :key="keyOf(c)" :value="keyOf(c)">{{c.cohort}}级 · {{majorName(c)}} · {{c.program_track==='standard'?'普通培养项目':c.program_track}} · {{c.curriculum_version}}</option></select></div><span class="badge amber">{{coverageLabel[coverage]}}</span><button class="text-button context-more" @click="dialog='profile'">管理档案<Icon name="ChevronRight" :size="15"/></button></section>
      <div class="demo-strip"><Icon name="CircleAlert" :size="15"/><span>{{vm.mode==='mock'?'当前使用模拟课程和学分，只用于体验交互，不作为正式修读依据。':'当前请求真实 HTTP / SQLite 后端；意图来源、审核模拟标识和规划模拟标识均按接口响应展示。连接失败不会切换到演示数据。'}}</span></div>
      <div v-if="vm.notice" class="notice" role="status"><Icon name="Check" :size="16"/><span>{{vm.notice}}</span><button class="icon-button" aria-label="关闭提示" @click="vm.notice='' "><Icon name="X" :size="15"/></button></div>
      <div class="mobile-tabs"><button :class="{selected:mobileTab==='chat'}" @click="mobileTab='chat'">对话规划</button><button :class="{selected:mobileTab==='results'}" @click="mobileTab='results'">方案与学分</button></div>
      <main class="workspace">
        <section class="chat-pane" :class="{'mobile-hidden':mobileTab!=='chat'}" aria-label="学业规划对话">
          <div class="chat-heading"><div><Icon name="Sparkles" :size="18"/><strong>你的学业规划助手</strong></div><span>从想法，到下一步</span></div>
          <div ref="chatScroll" class="chat-scroll" aria-live="polite" aria-relevant="additions">
            <div v-if="!vm.messages.length" class="welcome">
              <div class="welcome-mark"><Icon name="Compass" :size="36"/><span></span></div><span class="welcome-eyebrow">HELLO, EXPLORER</span><h1>每一步，<br>都朝着你的方向。</h1><p>告诉我你的目标与偏好。<br>我们一起梳理课程、学分，以及更多可能。</p>
              <div class="suggestions"><button @click="send(vm.mode==='api'?'请规划下学期':'帮我规划下学期16学分的课程')"><span class="suggestion-icon teal"><Icon name="Layers"/></span><span><strong>规划下学期课程</strong><small>从目标学分开始，找到适合的组合</small></span><Icon name="Plus" :size="16"/></button><button @click="send(vm.mode==='api'?'查学分':'我还差多少学分？请梳理课程要求')"><span class="suggestion-icon violet"><Icon name="BarChart3"/></span><span><strong>梳理我的学分进度</strong><small>看清已完成与待完成的部分</small></span><Icon name="Plus" :size="16"/></button><button :disabled="vm.mode==='api'" @click="send('以后尽量不要安排早八，请记住这个偏好')"><span class="suggestion-icon peach"><Icon name="Brain"/></span><span><strong>告诉你我的选课偏好</strong><small>{{vm.mode==='api'?'服务端记忆确认接口尚未接入':'先确认，再记住，让规划更懂你'}}</small></span><Icon name="Plus" :size="16"/></button></div>
              <div class="welcome-note"><Icon name="ShieldCheck" :size="15"/>每条建议，都应有据可查</div>
            </div>
            <article v-for="m in vm.messages" :key="m.id" class="message" :class="m.role"><div class="message-avatar"><Icon v-if="m.role==='assistant'" name="Compass" :size="18"/><Icon v-else name="UserRound" :size="17"/></div><div class="message-body"><div class="message-meta">{{m.role==='assistant'?'智辅 PathPilot':'我'}}<span v-if="m.source" class="source-chip">{{m.source==='mock'?'模拟回复':m.source==='qwen'?'Qwen 回复':'系统回复'}}</span></div><p>{{m.text}}</p><details v-if="m.requestId" class="request-info"><summary>查看请求信息</summary><code>{{m.requestId}}</code></details></div></article>
            <div v-if="vm.pending" class="thinking" role="status"><Icon name="LoaderCircle" class="spin"/>正在整理课程与规则…</div>
          </div>
          <div class="composer-area"><div v-if="vm.error" class="error-message" role="alert"><Icon name="CircleAlert"/><span>{{vm.error}}</span><button class="text-button" @click="vm.mode==='api' && !vm.curricula.length?vm.setMode('api'):send(vm.messages.filter(m=>m.role==='user').at(-1)?.text || '')">重试</button></div><form class="composer" @submit.prevent="send()"><label class="sr-only" for="chat-input">输入学业规划问题</label><textarea id="chat-input" ref="inputEl" v-model="input" placeholder="想修什么课？有什么偏好？和我聊聊…" rows="2" maxlength="4000" @keydown="keydown"></textarea><div class="composer-bottom"><button type="button" class="composer-context" @click="dialog='profile'"><Icon name="BookOpen" :size="16"/>学业档案</button><span class="enter-hint">Enter 发送 · Shift+Enter 换行</span><button class="send-button" type="submit" :disabled="vm.pending || !input.trim() || !vm.selected" aria-label="发送消息"><Icon :name="vm.pending?'LoaderCircle':'Send'" :class="{spin:vm.pending}" :size="19"/></button></div></form><p class="composer-caption">智辅提供辅助建议，最终修读要求请以学校正式培养方案为准。</p></div>
        </section>

        <aside class="results-pane" :class="{'mobile-hidden':mobileTab!=='results'}" aria-label="规划结果">
          <div class="results-heading"><h2>我的规划看板</h2><span>{{vm.responseStale?'上一轮结果':vm.scenario?'只读情景':vm.viewedSnapshot?'历史快照':vm.mode==='mock'?'演示工作区':'随对话更新'}}</span></div>
          <div v-if="vm.responseStale" class="stale-result-note" role="status"><strong>当前轮尚未更新结果</strong><p v-if="vm.latestTurn?.status==='clarify'">{{vm.latestTurn.clarification || vm.latestTurn.message}}</p><p v-else-if="vm.latestTurn?.status==='error'">{{vm.latestTurn.error?.message || vm.latestTurn.message}}</p><p>下方保留的是上一轮成功返回的审核与候选方案，尚未按本轮目标重新求解。</p></div>
          <div v-if="vm.scenario" class="scenario-note"><strong>情景推演 · 不会修改原方案</strong><p>{{vm.scenario.planning?.scenario_diff?.summary}}</p><button class="text-button" @click="vm.scenario=null">结束预览，回到原方案</button></div>
          <section class="result-card plan-card"><div class="card-title"><span class="card-icon teal"><Icon name="Layers"/></span><h3>推荐方案</h3><span v-if="vm.shown?.planning" class="badge neutral">{{vm.mode==='mock'?'演示':planLabel[vm.shown.planning.planning_status]}}</span><small v-if="vm.mode==='api' && vm.shown?.planning?.is_simulated" class="simulation-label">Planner 返回 is_simulated=true</small></div>
            <template v-if="vm.candidate"><div class="plan-tabs"><button v-for="(p,i) in vm.candidates" :key="p.candidate_id" :class="{selected:vm.activeCandidate===i}" @click="vm.activeCandidate=i">{{p.label}}</button><button class="compare-button" :disabled="vm.candidates.length<2" @click="dialog='compare'"><Icon name="GitCompareArrows" :size="15"/>对比</button></div><div class="plan-overview"><strong>{{vm.candidate.total_credits}}<span>学分</span></strong><span>{{vm.candidate.course_codes.length}} 门课程 · {{candidateStatus(vm.candidate)}}</span></div><ul class="course-list"><li v-for="code in vm.candidate.course_codes" :key="code"><span><i></i>{{courseName(code)}}</span><small>{{courseCredits(code) !== null ? `${courseCredits(code)} 学分` : code}}</small></li></ul><p class="plan-reason">{{vm.candidate.diff_summary || vm.candidate.soft_score_detail?.summary || '查看规则依据，了解候选方案的适用条件。'}}</p><div class="plan-alert"><Icon name="CircleAlert" :size="14"/>{{vm.candidate.has_unknown?'上课时间或其他规则仍待核实':'请查看方案规则及数据来源'}}</div><div class="card-footer plan-actions"><button class="text-button" @click="showSources()">查看依据<Icon name="ChevronRight" :size="14"/></button><button class="small-button" :disabled="!!vm.scenario || !!vm.viewedSnapshot" @click="vm.saveSnapshot()"><Icon name="Bookmark" :size="14"/>保存本机快照</button><button v-if="vm.mode==='api' && vm.shown?.planning?.plan_candidates?.length && !vm.scenario && !vm.viewedSnapshot" class="small-button primary" @click="send('改为12学分')">改为12学分并重新求解</button><button v-if="vm.mode==='api'" class="small-button" disabled>正式确认（待接入）</button><button v-if="vm.mode==='api'" class="small-button" disabled>服务端回滚（待接入）</button></div><p v-if="vm.sessionId" class="session-meta">服务端会话 {{vm.sessionId}} · 最近一次请求使用状态版本 {{vm.sessionVersion ?? '—'}}</p></template>
            <div v-else class="empty-state"><Icon name="Layers" :size="25"/><p>{{vm.shown?.planning?.infeasibility?.summary || '说说目标，开始你的第一份规划。'}}</p><span v-if="vm.shown?.planning">{{planLabel[vm.shown.planning.planning_status]}}</span><button class="text-button" :disabled="!vm.selected" @click="send('帮我规划下学期16学分的课程')">开始规划</button></div>
            <p v-if="vm.shown?.planning?.truncated" class="field-note">搜索已截断，已枚举 {{vm.shown.planning.enumerated_count}} 项，不代表已穷尽所有方案。</p>
            <details v-if="vm.shown?.planning?.relaxations?.length"><summary>查看条件调整建议</summary><p v-for="r in vm.shown.planning.relaxations" :key="r.suggestion_id">{{r.description}}</p></details><details v-if="vm.shown?.planning?.warnings?.length"><summary>查看求解告警与数据缺口（{{vm.shown.planning.warnings.length}}）</summary><ul class="warning-list"><li v-for="(w,i) in vm.shown.planning.warnings" :key="i">{{w}}</li></ul></details>
          </section>
          <section v-if="vm.mode==='api'" class="result-card audit-card">
            <div class="card-title"><span class="card-icon violet"><Icon name="BarChart3"/></span><h3>结构化学分审核</h3><span class="badge neutral">{{vm.shown?.audit?.coverage || '本轮未返回'}}</span></div>
            <template v-if="vm.shown?.audit">
              <div class="audit-counts"><div><strong class="pass">{{auditCounts.pass}}</strong><small>PASS</small></div><div><strong class="fail">{{auditCounts.fail}}</strong><small>FAIL</small></div><div><strong class="unknown">{{auditCounts.unknown}}</strong><small>UNKNOWN</small></div></div>
              <p v-if="vm.shown.audit.simulated" class="field-note">本次 CreditAudit 结果带 simulated=true 标识。它表示当前审核输入含模拟修读记录，不代表已核验个人真实修读事实。</p>
              <p v-if="vm.shown.audit.unknown_reason" class="field-note">主要数据缺口：{{vm.shown.audit.unknown_reason}}</p>
              <details v-if="auditRules.length"><summary>查看审核规则明细（{{auditRules.length}}）</summary><div v-for="r in auditRules" :key="r.rule_id" class="audit-rule"><div><strong>{{r.rule_id}}</strong><small :class="r.status.toLowerCase()">{{r.status}}</small></div><p>{{r.message}}</p><small>证据：{{r.evidence_level || '未提供'}} · 来源：{{r.source_ref || '未提供'}}</small></div></details>
              <details v-if="vm.shown.audit.evidence_refs?.length"><summary>查看审核证据引用（{{vm.shown.audit.evidence_refs.length}}）</summary><ul class="warning-list"><li v-for="ref in vm.shown.audit.evidence_refs" :key="ref">{{ref}}</li></ul></details>
              <p class="field-note">当前 CreditAudit 响应未提供按类别汇总的已获学分数值，因此不推算进度百分比或剩余学分。</p>
              <p v-if="vm.shown.audit.audited_at" class="session-meta">审核时间：{{new Date(vm.shown.audit.audited_at).toLocaleString('zh-CN')}}</p>
            </template>
            <div v-else class="empty-state compact"><p>{{vm.shown?.message || '当前响应未包含 CreditAuditResult。'}}</p><small>不会用演示学分填充真实审核结果。</small></div>
          </section>
          <section v-else class="result-card"><div class="card-title"><span class="card-icon violet"><Icon name="BarChart3"/></span><h3>学分进度</h3><span class="badge neutral">{{creditRows.length?'模拟数据':'待接入'}}</span></div><template v-if="creditRows.length"><div class="credit-overview"><div class="credit-ring" :style="{'--progress':`${progress}%`}"><span>{{progress}}<small>%</small></span></div><div><p><strong>{{earned}}</strong><span> / {{total}} 学分</span></p><small>已完成 · 还需 {{total-earned}} 学分</small></div></div><div v-for="r in creditRows" :key="r.name" class="credit-row"><div><span>{{r.name}}</span><small>{{r.earned}} / {{r.required}}</small></div><div class="progress-track" role="progressbar" :aria-label="r.name" :aria-valuenow="r.earned" :aria-valuemax="r.required" aria-valuemin="0"><span :style="{width:`${r.earned/r.required*100}%`}"></span></div></div></template><div v-else class="empty-state compact"><p>演示模式未生成学分进度。</p></div><button class="text-button credit-link" @click="dialog='profile'">查看学业档案<Icon name="ChevronRight" :size="14"/></button></section>
          <section class="result-card"><div class="card-title"><span class="card-icon mint"><Icon name="ShieldCheck"/></span><h3>规则检查</h3><small>{{vm.rules.length}} 项</small></div><div v-if="!vm.rules.length" class="empty-state compact"><p>暂无规则检查结果，不能视为已通过。</p></div><button v-for="r in vm.rules" :key="r.rule_id" class="rule-row" @click="showSources(r)"><Icon :name="r.status==='PASS'?'Check':r.status==='FAIL'?'X':'CircleAlert'" :class="r.status.toLowerCase()" :size="17"/><span>{{r.code==='TIME_CONFLICT'?'课程时间检查':r.rule_id==='DEMO-SCHEDULE'?'教学班时间与早八':r.message}}</span><small :class="r.status.toLowerCase()">{{r.status==='PASS'?'通过':r.status==='FAIL'?'冲突':'待核实'}}</small><Icon name="ChevronRight" :size="14"/></button><p class="field-note">未知条件会单独标出，避免把“未知”当“通过”。</p></section>
          <section class="result-card"><div class="card-title"><span class="card-icon peach"><Icon name="Brain"/></span><h3>我的记忆</h3><span class="badge neutral">{{vm.mode==='mock'?'仅本机演示':(vm.shown?.memory_candidates?.length?'后端候选':'生命周期待接入')}}</span></div><template v-if="vm.mode==='mock'"><div v-for="p in vm.preferences" :key="p.id" class="memory-item"><div><span class="memory-scope">{{memoryLabels[p.scope]}}</span><button class="icon-button" :aria-label="`删除偏好 ${p.content}`" @click="vm.removePreference(p.id)"><Icon name="Trash2" :size="14"/></button></div><p>{{p.content}}</p><div v-if="p.status==='pending'" class="memory-actions"><span>等待你的确认</span><button class="small-button primary" @click="vm.confirmPreference(p.id)">保存到本机</button><button class="text-button" @click="vm.removePreference(p.id)">取消</button></div><small v-else class="pass">已保存在本机演示区</small></div><div v-if="!vm.preferences.length" class="empty-state compact"><p>你的习惯，值得被记住。</p><small>试着说“以后尽量不安排早八”。<br>每条偏好都由你确认后保存。</small></div></template><template v-else><div v-for="p in vm.shown?.memory_candidates || []" :key="p.memory_id" class="memory-item"><span class="memory-scope">{{memoryLabels[p.category]}} · 待确认</span><p>{{p.content}}</p><small>后端尚未开放确认／删除接口，暂不能提交。</small></div><p v-if="!vm.shown?.memory_candidates?.length" class="field-note">后端尚未返回可管理记忆；确认、删除和评分变化的完整生命周期接口待接入。不会将本机演示偏好作为真实记忆展示。</p></template></section>
          <div class="results-caption"><Icon name="ShieldCheck" :size="14"/>规则有来源，偏好可管理，过程可追踪。</div>
        </aside>
      </main>
    </div>
  </div>

  <div v-if="dialog" class="modal-backdrop" @click.self="dialog=null" @keydown.esc="dialog=null" @keydown="focusTrap"><section ref="dialogEl" class="modal" role="dialog" aria-modal="true" aria-labelledby="dialog-title"><header><div><span class="eyebrow">PATHPILOT WORKSPACE</span><h2 id="dialog-title">{{{profile:'我的学业档案',history:'历史方案快照',compare:'方案 A / B 对比',sources:'规则与依据',help:'关于智辅',connection:'真实后端连接设置'}[dialog]}}</h2></div><button class="icon-button" aria-label="关闭弹窗" @click="dialog=null"><Icon name="X" :size="22"/></button></header>
    <template v-if="dialog==='connection'">
      <p class="dialog-intro">连接本机真实 Uvicorn 服务。开发凭据只保存在当前浏览器标签页的 sessionStorage，不写入项目文件或 localStorage。</p>
      <div class="connection-form">
        <label>PATHPILOT_DEV_TOKEN<input v-model="apiTokenInput" type="password" autocomplete="off" placeholder="粘贴终端生成的本机开发 token"/></label>
        <small>{{apiTokenReady?'当前标签页已有开发凭据。留空可继续使用现有凭据。':'尚未配置开发凭据。'}}</small>
        <div class="connection-actions"><button class="small-button primary" @click="connectApi">检查服务并读取真实目录</button><button class="small-button" @click="clearApiToken">清除本机凭据</button></div>
        <p v-if="apiHealthMessage" class="connection-status" :class="apiHealthState" role="status">{{apiHealthMessage}}</p>
      </div>
      <div class="section-separator"></div>
      <h3>本次真实联调请求</h3>
      <ul class="help-list"><li><strong>目录：</strong>GET /curricula</li><li><strong>会话：</strong>POST /sessions、GET /sessions/{session_id}</li><li><strong>规划：</strong>POST /chat/turn，附带 X-State-Version</li><li><strong>本地代理：</strong>Vite /api → http://127.0.0.1:8000</li></ul>
      <p class="field-note">当前隔离开发身份的目录范围由后端决定。前端只展示接口返回的方案，不会用演示目录补齐。</p>
    </template>
    <template v-if="dialog==='profile'"><p class="dialog-intro">按年级、专业、培养项目和版本选择方案。目录待核验不代表已正式支持。</p><div class="filter-row"><div class="search-field"><Icon name="Search" :size="17"/><input v-model="filter" aria-label="搜索培养方案" placeholder="搜索年级或专业"/></div><select v-model="coverageFilter" aria-label="筛选培养方案年级"><option value="all">全部年级</option><option value="2024">2024级</option><option value="2025">2025级</option></select></div><button v-for="c in offered" :key="keyOf(c)" class="curriculum-option" :class="{chosen:sameCurriculumLocal(c)}" @click="vm.select(c)"><span><strong>{{c.cohort}}级 · {{majorName(c)}}</strong><small>{{c.program_track}} · {{c.curriculum_id}} · {{c.curriculum_version}}</small></span><span class="badge neutral">接口目录项</span></button><p v-if="!offered.length" class="field-note">没有符合筛选条件的目录项；当前目录接口没有提供已核验状态。</p><div class="section-separator"></div><h3>已修课程草稿</h3><p class="field-note">用户自报，仅保存在本浏览器。尚未提交后端，不改变正式学分核算；导出后交数据模块对接。</p><form class="course-form" @submit.prevent="addCourse"><label>课程代码<input v-model="draftCode" placeholder="如 CS101" maxlength="60" required/></label><label>学分<input type="number" v-model.number="draftCredit" step="0.5" min="0.5" max="30" required/></label><label>修读状态<select v-model="draftStatus"><option value="PASSED">已通过</option><option value="IN_PROGRESS">在修</option><option value="FAILED">未通过</option></select></label><button class="small-button primary">添加</button></form><p v-if="draftError" role="alert" class="fail">{{draftError}}</p><div class="draft-table"><div v-for="(c,i) in draftCourses" :key="c.code"><span>{{c.code}}</span><span>{{c.credits}} 学分</span><small>{{c.status}}</small><button class="icon-button" :aria-label="`删除课程 ${c.code}`" @click="draftCourses.splice(i,1);persistDraft()"><Icon name="Trash2" :size="15"/></button></div></div><button class="small-button" :disabled="!draftCourses.length" @click="downloadDraft"><Icon name="Download" :size="15"/>导出自报课程 CSV</button></template>
    <template v-else-if="dialog==='history'"><p class="dialog-intro">以下仅为本机只读快照。正式后端历史查询、方案确认及历史回滚接口尚未接入。</p><div v-if="!vm.snapshots.length" class="empty-state"><Icon name="History" :size="32"/><p>还没有保存的方案。</p></div><button v-for="s in vm.snapshots" :key="s.id" class="history-option" @click="vm.openSnapshot(s);dialog=null"><span><strong>{{s.title}}</strong><small>{{new Date(s.createdAt).toLocaleString('zh-CN')}} · {{s.mode==='mock'?'演示快照':'后端响应快照'}}</small></span><span class="badge neutral">只读</span></button></template>
    <template v-else-if="dialog==='compare'"><p class="dialog-intro">{{vm.mode==='mock'?'课程名称与学分均为演示。':'课程与学分取自后端响应。'}}时间未知的方案不能标为无冲突。</p><div class="comparison-grid"><article v-for="c in vm.candidates.slice(0,2)" :key="c.candidate_id"><span class="badge teal-badge">{{c.label}}</span><h3>{{c.total_credits}} <small>学分</small></h3><p>{{candidateStatus(c)}}</p><ul><li v-for="code in c.course_codes" :key="code">{{courseName(code)}}</li></ul><p>{{c.diff_summary}}</p><small v-for="item in c.unmet_preferences" :key="item">待满足：{{item}}</small></article></div><button class="small-button" :disabled="vm.mode!=='mock'" @click="dialog=null;send('如果下学期延后机器学习基础，会有什么影响？')"><Icon name="GitCompareArrows" :size="16"/>体验只读情景推演</button><p v-if="vm.mode!=='mock'" class="field-note">当前后端未开放独立情景接口，可通过聊天请求后端解释。</p></template>
    <template v-else-if="dialog==='sources'"><p class="dialog-intro">{{sourceRule?.message || '以下证据随当前培养方案展示。证据引用本身不代表条件已核实。'}}</p><div v-for="r in sourceRule?[sourceRule]:vm.rules" :key="r.rule_id" class="evidence-item"><div><strong>{{r.rule_id}}</strong><span class="badge amber" v-if="r.status==='UNKNOWN'">待核实</span><span v-else class="badge neutral">{{r.status}}</span></div><p>{{r.message}}</p><dl><dt>证据类型</dt><dd>{{r.evidence_level || '未提供'}}</dd><dt>来源</dt><dd><a v-if="safeExternalUrl(r.source_ref)" :href="safeExternalUrl(r.source_ref)!" target="_blank" rel="noopener noreferrer">查看原始来源</a><span v-else>{{r.source_ref || '后端未提供来源'}}</span></dd><dt>待核实原因</dt><dd>{{r.unknown_reason || '未提供'}}</dd><dt>适用方案</dt><dd>{{r.curriculum?.curriculum_id || vm.selected?.curriculum_id}} · {{r.curriculum?.curriculum_version || vm.selected?.curriculum_version}}</dd><dt>核验时间</dt><dd>{{r.verified_at || '尚未核验'}}</dd></dl></div><p v-if="!vm.rules.length" class="field-note">尚无可展示的规则依据。</p></template>
    <template v-else><div class="about-brand"><span class="brand-symbol"><Icon name="Compass" :size="28"/></span><div><h3>智辅 · PathPilot</h3><p>让学业规划，更清楚一点。</p></div></div><p>面向学生的学业规划课程项目，采用对话、可管理记忆与有依据的课程建议。不代表学校官方教务系统，也不代替正式选课。</p><ul class="help-list"><li><strong>本地演示：</strong>固定模拟数据及规则分支，不调用大模型。偏好、课程草稿和方案快照保存在此浏览器。</li><li><strong>连接后端：</strong>使用当前 v3 工作流的 /curricula、/sessions 与 /chat/turn。每轮发送前读取服务端状态版本。</li><li><strong>未开放能力：</strong>服务端记忆确认／删除、正式方案确认／回滚、历史恢复和课程档案提交尚未接入。界面会保留状态提示，不伪造成功。</li><li><strong>你的数据：</strong>可通过浏览器清除此站点的本地数据；不要录入教务密码。</li></ul></template>
  </section></div>
</template>
