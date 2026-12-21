<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import {getPersonalWorkspace,type PersonalWorkspace as WorkspaceData} from '../api/client'
import ChatCourses from '../components/ChatCourses.vue'
import MajorPicker from "../components/MajorPicker.vue"
import CourseIntake from '../components/CourseIntake.vue'
import PersonalWorkspace from '../components/PersonalWorkspace.vue'
import AgentAnswer from '../components/AgentAnswer.vue'
import MajorCredits from '../components/MajorCredits.vue'
import Icon from '../components/AppIcon.vue'
import { createWorkbench } from '../stores/workbench'
import { courses, demoCredits, majorName } from '../mocks/chat'
import { candidateStatus, coverageLabel, keyOf, memoryContentLabel, planLabel, splitAnswer, safeExternalUrl, sameCurriculum } from '../domain'
import type { AuthUser } from '../auth'
import type { RuleIssue } from '../types/contracts'
import '../style.css'

const props = defineProps<{ user?: AuthUser | null }>()
const emit = defineEmits<{ logout: [] }>()

const vm=reactive(createWorkbench())
const devToken=ref('')
async function connect(){const token=devToken.value.trim(); if(!token)return; devToken.value=''; await vm.connectWithToken(token)}
const input=ref(''), mobileNav=ref(false)
type WorkspaceView = 'chat'|'board'|'profile'|'pathway'
const activeView=ref<WorkspaceView>('chat')
const sidebarCollapsed=ref(false)
try{sidebarCollapsed.value=localStorage.getItem('pathpilot-sidebar-hidden')==='1'}catch{/* storage optional */}
function toggleSidebar(){sidebarCollapsed.value=!sidebarCollapsed.value;try{localStorage.setItem('pathpilot-sidebar-hidden',sidebarCollapsed.value?'1':'0')}catch{/* storage optional */}}
const SIDEBAR_MIN=180, SIDEBAR_MAX=360, SIDEBAR_DEFAULT=224
const sidebarWidth=ref(SIDEBAR_DEFAULT)
const isResizingSidebar=ref(false)
try{
  const savedW=Number(localStorage.getItem('pathpilot-sidebar-width'))
  if(Number.isFinite(savedW) && savedW>=SIDEBAR_MIN && savedW<=SIDEBAR_MAX) sidebarWidth.value=Math.round(savedW)
}catch{/* storage optional */}
function persistSidebarWidth(width:number){try{localStorage.setItem('pathpilot-sidebar-width',String(Math.round(width)))}catch{/* storage optional */}}
function resetSidebarWidth(){sidebarWidth.value=SIDEBAR_DEFAULT;persistSidebarWidth(SIDEBAR_DEFAULT)}
function startSidebarResize(event:PointerEvent){
  if(event.button!==0)return
  event.preventDefault()
  const startX=event.clientX, startWidth=sidebarWidth.value
  isResizingSidebar.value=true
  const onMove=(e:PointerEvent)=>{
    const next=Math.min(SIDEBAR_MAX,Math.max(SIDEBAR_MIN,Math.round(startWidth+(e.clientX-startX))))
    sidebarWidth.value=next
  }
  const onUp=()=>{
    isResizingSidebar.value=false
    persistSidebarWidth(sidebarWidth.value)
    window.removeEventListener('pointermove',onMove)
    window.removeEventListener('pointerup',onUp)
    window.removeEventListener('pointercancel',onUp)
  }
  window.addEventListener('pointermove',onMove)
  window.addEventListener('pointerup',onUp)
  window.addEventListener('pointercancel',onUp)
}
const dialog=ref<'compare'|'sources'|'help'|null>(null)
const viewTitles:Record<WorkspaceView,string>={
  chat:'规划对话',
  board:'我的规划看板',
  profile:'我的学业档案',
  pathway:'长期发展路线',
}
const routeAnswer=ref('')
const suggestedRoute=ref<import('../domain').RouteSuggestion>()
function openView(next:WorkspaceView){
  activeView.value=next
  dialog.value=null
  mobileNav.value=false
}
function openPathway(answer='',route?:import('../domain').RouteSuggestion){
  suggestedRoute.value=route
  routeAnswer.value=answer
  activeView.value='pathway'
  dialog.value=null
  mobileNav.value=false
}
function startNewChat(){
  vm.newChat()
  activeView.value='chat'
  dialog.value=null
  mobileNav.value=false
}
async function resumeChat(id:string){
  await vm.openSession(id)
  openView('chat')
}
watch(()=>[keyOf(vm.selected),vm.mode],()=>{routeAnswer.value='';suggestedRoute.value=undefined;dialog.value=null;activeView.value='chat'})
const chatScroll=ref<HTMLElement|null>(null), inputEl=ref<HTMLTextAreaElement|null>(null)
const sourceRule=ref<RuleIssue|null>(null), filter=ref(''), coverageFilter=ref('all')
const dialogEl=ref<HTMLElement|null>(null)
let previousFocus:HTMLElement|null=null
const selectedKey=computed(()=>keyOf(vm.selected))
const sameCurriculumLocal=(c:Parameters<typeof sameCurriculum>[0])=>sameCurriculum(c,vm.selected)
const offered=computed(()=>vm.curricula.filter(c=>(!filter.value || `${c.cohort} ${majorName(c)} ${c.program_track}`.includes(filter.value)) && (coverageFilter.value!=='verified')))
const changingWorkspace=ref(false)
const personal=ref<WorkspaceData|null>(null)
let checkNumber=0
async function refreshDiagnosis(){
  const number=++checkNumber
  if (!personal.value || !sameCurriculumLocal(personal.value.curriculum) || vm.mode!=='api' || vm.needsDevToken) personal.value=null
  if(vm.mode!=='api' || !vm.selected || vm.needsDevToken)return
  try{
    const data=await getPersonalWorkspace()
    if(number===checkNumber && sameCurriculumLocal(data.curriculum))personal.value=data
  }catch{
    if(number===checkNumber) personal.value=null
    // The existing profile and diagnosis dialogs provide error details and retry.
  }
}
watch([selectedKey,()=>vm.mode,()=>vm.needsDevToken],refreshDiagnosis)
function personalChanged(){
  void vm.refreshWorkspaceState()
  void refreshDiagnosis()
}
watch(activeView,(value,old)=>{ if(old==='profile' && value!=='profile') void refreshDiagnosis() })
watch(()=>vm.pending,(busy,wasBusy)=>{ if(wasBusy && !busy) void refreshDiagnosis() })
const hintLabels:Record<string,string>={goal:'发展目标',strengths:'能力',difficulties:'学习困难',interest:'兴趣',method:'学习方法',category:'课程偏好',credits:'每学期软目标'}
const diagnosis=computed(()=>personal.value?.diagnosis)
const boardProgress=computed(()=>diagnosis.value?.progress ?? null)
const boardProgressPercent=computed(()=>{
  const p=boardProgress.value
  if(!p || !p.course_required) return 0
  return Math.min(100, Math.round((p.earned / p.course_required) * 100))
})
const boardDonutStyle=computed(()=>({
  background: `conic-gradient(#008da8 0 ${boardProgressPercent.value}%, #e6eef1 ${boardProgressPercent.value}% 100%)`,
}))
const boardPrimaryModules=computed(()=>(boardProgress.value?.modules ?? []).filter(m=>!m.nested))
const expandedBoardModule=ref('')
function modulePercent(earnedVal:number, requiredVal:number|null){
  if(!requiredVal) return 0
  return Math.min(100, Math.round((earnedVal / requiredVal) * 100))
}
function boardModuleStatusText(m:{required:number|null;status:string}){
  if(m.required===null) return '要求待核验'
  if(m.status==='met') return '数量已满足'
  if(m.status==='gap') return '尚未修满'
  return '待完成 · 估算'
}
const nextStep=computed(()=>{
  const failed=personal.value?.records.filter(r=>r.status==='FAILED') || []
  if(failed.length)return '先核对'+failed.map(r=>r.name || r.code).slice(0,2).join('、')+'的重修要求。'
  const missing=diagnosis.value?.mandatory_missing || []
  if(missing.length)return '有 '+missing.length+' 门必修课未找到通过记录，请先核对档案。'
  if(!personal.value?.records.length)return '补充修读记录后可重新核对学分缺口。'
  const issue=diagnosis.value?.audit?.rule_issues?.find(r=>r.status==='FAIL')
  return issue?.message || '查看下方规则检查，核实仍缺少依据的毕业条件。'
})
const ESTIMATE_PREFIX='仅按已录入记录估算，实际缺口可能更小或为零。'
const boardRules=computed<RuleIssue[]>(()=>{
  const list:RuleIssue[]=[]
  const seen=new Set<string>()
  for (const r of vm.rules) {
    if (r.rule_id==='audit-gap-personal-review') continue
    if (!seen.has(r.rule_id)) { seen.add(r.rule_id); list.push(r) }
  }
  if (!vm.scenario && diagnosis.value?.audit?.rule_issues?.length) {
    for (const r of diagnosis.value.audit.rule_issues) {
      if (r.rule_id==='audit-gap-personal-review') continue
      if (!seen.has(r.rule_id)) { seen.add(r.rule_id); list.push(r) }
    }
  }
  return list
})
const hasEstimatedRules=computed(()=>boardRules.value.some(r=>r.message.includes(ESTIMATE_PREFIX)))
function formatRuleMessage(r:RuleIssue):string{
  if(r.code==='TIME_CONFLICT')return '课程时间检查'
  if(r.rule_id==='DEMO-SCHEDULE')return '教学班时间'
  return r.message.split(ESTIMATE_PREFIX).join('').trim()
}
function ruleStatusLabel(status:RuleIssue['status']):string{
  if(status==='PASS')return '已通过'
  if(status==='FAIL')return '未满足'
  return '待核实'
}
function evidenceLevelLabel(level?:string|null):string{
  if(level==='SOURCE_BACKED')return '官方培养方案来源'
  if(level==='COMPUTED')return '系统规则计算'
  if(level==='UNKNOWN')return '证据待补充'
  return level || '未提供'
}
function unknownReasonLabel(r:RuleIssue):string{
  if(r.unknown_reason==='INCOMPLETE_RECORDS')return '个人学业档案记录尚不完整，当前为按已录入记录估算'
  if(r.unknown_reason)return r.unknown_reason
  return '当前缺少完整核验依据'
}
function verifyGuide(r:RuleIssue):string|null{
  if(r.status!=='UNKNOWN')return null
  const text=`${r.rule_id} ${r.code || ''} ${r.message} ${r.unknown_reason || ''}`
  if(r.code==='TIME_CONFLICT' || r.rule_id==='DEMO-SCHEDULE' || /时间|早八|周五|教学班/.test(text)){
    return '当前系统尚未接入当期教务排课时间数据，无法自动核验上课时间冲突、早八与周五空课；选课前请在学校教务系统核对教学班上课时间。'
  }
  if(r.code==='COURSE_EXISTS' || r.rule_id==='hard-course-exists'){
    return '当前培养方案目录尚有部分条目待核验；请对照学校教务系统最新培养方案或本专业培养方案 PDF 原文，确认候选课程代码及本学期实际开课情况。'
  }
  if(r.code==='PREREQUISITE_MET' || r.rule_id.includes('prereq') || /先修/.test(text)){
    return '培养方案正文未列出完整先修条款；选课前请查阅课程教学大纲或向开课院系/教务老师确认先修门槛。'
  }
  if(r.unknown_reason==='INCOMPLETE_RECORDS'){
    return '可在「学业档案」补全全部已通过/在修课程，或点击「我已录全修读记录」刷新估算；正式毕业资格请以教务系统成绩单为准。'
  }
  if(r.rule_id.includes('practice') || r.rule_id.includes('min_total') || /实践/.test(text)){
    return '实践教学学分（含实习、毕业论文/设计、社会实践等）需在学校教务系统核对实践环节认定明细。'
  }
  return '请对照学校教务系统最新培养方案及个人成绩单核实该项条件。'
}
const rulesDetailsEl=ref<HTMLDetailsElement|null>(null)
function focusRulesCard(){
  if(rulesDetailsEl.value){
    rulesDetailsEl.value.open=true
    rulesDetailsEl.value.scrollIntoView({behavior:'smooth',block:'nearest'})
  }
}
function answerKind(m:{source?:string;cards?:{metrics?:{calls:number};tools?:string[]}}):string{
  if(m.source==='mock')return '演示回答'
  if(m.source==='system')return '系统计算'
  if(m.source==='qwen'){
    const calls=m.cards?.metrics?.calls
    if(calls===0)return (m.cards?.tools||[]).length?'官方资料查询':'系统回答'
    return '智能回答'
  }
  return '智辅回答'
}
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
async function send(text=input.value, preview=false, stay=false){if(!text.trim() || vm.pending || vm.loading)return;input.value='';if(!stay)activeView.value='chat';await vm.send(text, preview);await nextTick();chatScroll.value?.scrollTo({top:chatScroll.value.scrollHeight,behavior:'smooth'})}
function keydown(e:KeyboardEvent){if(e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();void send()}}
function showSources(rule?:RuleIssue){sourceRule.value=rule || null;dialog.value='sources'}
const planCourses = computed(() => vm.messages.find(m=>m.requestId===vm.shown?.request_id)?.cards?.planCourses?.map(c=>({title:c.name+'（'+c.code+'）',details:c.credits==null?'':c.credits+' 学分'})) ?? splitAnswer(vm.shown?.message || '').planCourses)
const compared = computed(() => vm.candidates.slice(0, 2))
const sharedCourses = computed(() => {
  const [first, second] = compared.value
  return first && second ? first.course_codes.filter(code => second.course_codes.includes(code)) : []
})
function courseName(code:string) {
  if (vm.mode === 'mock') return courses.find(course => course.code === code)?.name || code
  const found = planCourses.value.find(course => course.title.endsWith('（' + code + '）'))
  return found ? [found.title, found.details].filter(Boolean).join(' · ') : code
}
function courseCredits(code:string){return vm.mode==='mock'?courses.find(c=>c.code===code)?.credits:null}
function focusTrap(e:KeyboardEvent){if(e.key!=='Tab')return;const items=dialogEl.value?.querySelectorAll<HTMLElement>('button:not(:disabled),input,select,a[href],textarea');if(!items?.length)return;const first=items[0],last=items[items.length-1];if(e.shiftKey && document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey && document.activeElement===last){e.preventDefault();first.focus()}}
watch(dialog,async value=>{if(value){previousFocus=document.activeElement as HTMLElement;await nextTick();dialogEl.value?.querySelector<HTMLElement>('button')?.focus()}else previousFocus?.focus()})
watch(()=>vm.streamingText,async text=>{
  if(!text)return
  const pane=chatScroll.value
  if(!pane || pane.scrollHeight-pane.scrollTop-pane.clientHeight>100)return
  await nextTick()
  pane.scrollTop=pane.scrollHeight
})
watch(()=>vm.messages.length,async()=>{await nextTick();chatScroll.value?.scrollTo({top:chatScroll.value.scrollHeight,behavior:'smooth'})})
const syncIdentity = () => { vm.syncIdentity() }
onMounted(() => {
  window.addEventListener('focus',syncIdentity)
  if(vm.mode==='api') void vm.setMode('api')
})
onUnmounted(() => window.removeEventListener('focus',syncIdentity))
</script>

<template>
  <a class="skip-link" href="#chat-input">跳到对话输入</a>
  <div class="app-shell" :class="{collapsed:sidebarCollapsed,resizing:isResizingSidebar}" :style="{'--sidebar':sidebarWidth+'px'}">
    <button v-if="mobileNav" class="nav-scrim" aria-label="关闭导航" @click="mobileNav=false"></button>
    <aside class="sidebar" :inert="changingWorkspace" :class="{open:mobileNav}" aria-label="主导航">
      <div class="brand-row">
        <a class="brand" href="#" @click.prevent="startNewChat()"><span class="brand-symbol"><Icon name="Compass" :size="27"/></span><span><strong>智辅</strong><small>PathPilot</small></span></a>
        <button class="icon-button sidebar-toggle" type="button" aria-label="隐藏侧边栏" title="隐藏侧边栏" @click="toggleSidebar"><Icon name="PanelLeftClose" :size="18"/></button>
      </div>
      <button class="new-chat" :disabled="vm.pending || vm.loading" @click="startNewChat()"><Icon name="Plus"/>新建学业规划<span class="shortcut">＋</span></button>
      <span class="nav-caption">我的工作空间</span>
      <nav class="nav-list">
        <button :class="{active:activeView==='chat' && !dialog}" @click="openView('chat')"><Icon name="MessageSquare"/>规划对话</button>
        <button :class="{active:activeView==='board' && !dialog}" @click="openView('board')"><Icon name="Layers"/>我的规划看板</button>
        <button :class="{active:activeView==='profile' && !dialog}" @click="openView('profile')"><Icon name="BookOpen"/>学业档案<span class="nav-dot"></span></button>
        <button v-if="vm.mode==='api'" :class="{active:activeView==='pathway' && !dialog}" @click="openPathway()"><Icon name="Compass"/>长期发展路线</button>
      </nav>
      <section v-if="vm.mode==='api'" class="chat-history" aria-label="历史对话">
        <div class="history-heading"><span class="nav-caption">历史对话</span><button type="button" class="text-button" :disabled="vm.loading || vm.pending" @click="vm.refreshSessions()">刷新</button></div>
        <p v-if="!vm.sessions.length" class="history-empty">发送消息后自动保存</p>
        <button v-for="session in vm.sessions" :key="session.session_id" type="button"
          class="history-item" :class="{active:vm.currentSessionId===session.session_id}"
          :aria-current="vm.currentSessionId===session.session_id ? 'true' : undefined"
          :disabled="vm.pending || vm.loading" :title="session.title" @click="resumeChat(session.session_id)">
          <span>{{session.title}}</span><small>{{session.message_count}} 条消息</small>
        </button>
      </section>
      <div class="sidebar-bottom">
        <div class="school"><Icon name="GraduationCap" :size="30"/><span>人工智能与数据科学学院<small>学生课程项目 · 非官方系统</small></span></div>
        <button class="help-link" @click="dialog='help'"><Icon name="CircleHelp"/>使用说明与数据边界</button>
        <div v-if="props.user" class="user-card">
          <span class="avatar logged">{{props.user.name.slice(0,1)}}</span>
          <span class="user-info">
            <strong>{{props.user.name}}</strong>
            <small>{{props.user.account}}</small>
          </span>
          <button type="button" class="icon-button user-logout-btn" aria-label="退出登录" title="退出登录" @click="emit('logout')"><Icon name="LogOut" :size="16"/></button>
        </div>
      </div>
      <div class="sidebar-resizer" role="separator" aria-orientation="vertical" aria-label="调整侧边栏宽度" title="拖动调整侧边栏宽度（双击恢复默认）" @pointerdown="startSidebarResize" @dblclick="resetSidebarWidth"></div>
    </aside>

    <div class="main-shell">
      <header class="topbar" :inert="changingWorkspace"><div class="topbar-title"><button v-if="sidebarCollapsed" class="icon-button sidebar-reveal" type="button" aria-label="显示侧边栏" title="显示侧边栏" @click="toggleSidebar"><Icon name="PanelLeftOpen" :size="18"/></button><button class="icon-button mobile-menu" aria-label="打开导航" @click="mobileNav=true"><Icon name="Menu"/></button><div class="college-brand compact"><img src="/college-mark.png" alt="人工智能与数据科学学院院徽"/><span><strong>人工智能与数据科学学院</strong></span></div></div><span class="topbar-product">智辅 PathPilot</span></header>
      <section class="contextbar" aria-label="培养方案选择"><div class="context-symbol"><Icon name="GraduationCap" :size="21"/></div><MajorPicker v-if="vm.mode==='api' && vm.curricula.length===1 && vm.selected && vm.selected.curriculum_id.startsWith('uibe-')" :current="vm.selected" :account-mode="props.user?.mode==='account'" @pending="changingWorkspace=$event" :dirty="!!input.trim() || vm.messages.some(m=>!!m.draft && !m.replaced)" :catalog="personal?.workspaces" :name="personal?.major_name" :disabled="vm.pending || vm.loading || !!vm.authorization" :key="selectedKey"/><div v-else class="context-select"><span class="eyebrow">当前培养方案</span><select aria-label="培养方案" :value="selectedKey" @change="choose" :disabled="vm.loading"><option value="">{{vm.loading?'正在读取目录…':'选择年级、专业与培养项目'}}</option><option v-for="c in vm.curricula" :key="keyOf(c)" :value="keyOf(c)">{{c.cohort}}级 · {{majorName(c)}} · {{c.program_track==='standard'?'普通培养项目':c.program_track}} · {{c.curriculum_version}}</option></select></div><span class="badge amber">{{coverageLabel[coverage]}}</span></section>
      <div class="demo-strip"><Icon name="CircleAlert" :size="15"/><span>{{vm.mode==='mock'?'演示模式仅支持页面中的示例操作。开放式咨询请连接真实后端。':'本机个人工作区 · 录入的成绩用于自查，修读建议需在学校教务系统另行选课。'}}</span></div>
      <div v-if="vm.notice" class="notice" role="status"><Icon name="Check" :size="16"/><span>{{vm.notice}}</span><button class="icon-button" aria-label="关闭提示" @click="vm.notice='' "><Icon name="X" :size="15"/></button></div>
      <div v-if="activeView==='chat' || activeView==='board'" class="mobile-tabs"><button :class="{selected:activeView==='chat'}" @click="openView('chat')">规划对话</button><button :class="{selected:activeView==='board'}" @click="openView('board')">方案与学分</button></div>
      <main v-if="activeView==='chat' || activeView==='board'" class="workspace" :class="activeView==='board'?'board':'chat-only'" :inert="changingWorkspace" :style="changingWorkspace?{visibility:'hidden'}:undefined">
        <section v-show="activeView==='chat'" class="chat-pane" aria-label="学业规划对话">
          <div class="chat-heading"><div><strong>学业规划对话</strong></div><span>结合培养方案与个人档案回答</span></div>
          <div ref="chatScroll" class="chat-scroll" aria-live="polite" aria-relevant="additions">
            <div v-if="!vm.messages.length" class="welcome">
              <CourseIntake v-if="vm.mode==='api' && vm.selected && !vm.needsDevToken" :key="selectedKey" :curriculum="vm.selected" @saved="personalChanged"/>
              <div class="welcome-mark"><Icon name="Compass" :size="30"/></div>
              <h1>你好，今天想聊聊你的学业吗？</h1>
              <p class="welcome-sub">结合你的培养方案、学习情况和发展目标，为你提供个性化学业建议。</p>
              <p class="active-student" v-if="personal?.major_name || vm.selected"><Icon name="GraduationCap" :size="15"/><span>{{personal?.major_name || '当前培养方案'}} · {{personal?.curriculum?.cohort || vm.selected?.cohort}}级<template v-if="personal?.curriculum?.program_track && personal.curriculum.program_track!=='none'"> · {{personal.curriculum.program_track}}</template></span></p>
              <div class="suggestions">
                <button @click="send('结合我的学习情况，分析适合我的发展方向')"><span class="suggest-icon"><Icon name="Compass" :size="19"/></span><span><strong>探索发展方向</strong><small>结合我的学习情况，分析适合的发展方向</small></span><Icon name="ArrowUp" :size="15" class="suggest-arrow"/></button>
                <button @click="send('根据我的职业目标推荐相关课程')"><span class="suggest-icon"><Icon name="Sparkles" :size="19"/></span><span><strong>个性化课程推荐</strong><small>根据我的职业目标推荐相关课程</small></span><Icon name="ArrowUp" :size="15" class="suggest-arrow"/></button>
                <button @click="send('帮我规划下学期26学分的课程',true)"><span class="suggest-icon"><Icon name="Layers" :size="19"/></span><span><strong>制定学期规划</strong><small>结合目标学分和个人偏好生成修读建议</small></span><Icon name="ArrowUp" :size="15" class="suggest-arrow"/></button>
                <button @click="send('查看我已获得学分和毕业条件缺口')"><span class="suggest-icon"><Icon name="ShieldCheck" :size="19"/></span><span><strong>检查学业进度</strong><small>查看已获得学分和毕业条件缺口</small></span><Icon name="ArrowUp" :size="15" class="suggest-arrow"/></button>
              </div>
              <details class="welcome-more"><summary>设置长期偏好</summary><button class="text-button" @click="send('以后希望每学期学习负担均衡，请记住这个偏好',true)">设置每学期学分偏好</button><button class="text-button" @click="openView('profile')">在学业档案中管理</button></details>
              <div class="welcome-note">建议仅供参考，正式修读要求以学校培养方案为准。</div>
            </div>
            <article v-for="m in vm.messages" :key="m.id" class="message" :class="m.role"><div class="message-avatar"><Icon v-if="m.role==='assistant'" name="Compass" :size="18"/><Icon v-else name="UserRound" :size="17"/></div><div class="message-body"><div class="message-meta">{{m.role==='assistant'?'智辅 PathPilot':'我'}}<span v-if="m.source" class="source-chip">{{answerKind(m)}}</span></div><span v-if="m.status==='clarify' || m.status==='error'" class="badge amber">{{m.status==='clarify'?'需要补充信息':'请求未完成'}}</span><AgentAnswer v-if="m.role==='assistant'" :text="m.text" :cards="m.cards" :planning="m.planning"/><p v-else>{{m.text}}</p><small v-if="m.replaced">已在下方更新清单。</small><ChatCourses v-else-if="m.draft && vm.selected && vm.mode==='api'" :draft="m.draft" :sheet-status="m.sheetStatus" @open="m.openSheet=$event" :curriculum="vm.selected" :busy="vm.pending" @saved="personalChanged"/><button v-else-if="vm.mode==='api' && m.role==='assistant' && m.source==='qwen' && m.status==='ok' && m.cards?.academic_pathway && !m.planning?.is_simulated && !vm.authorization" class="text-button" @click="openPathway(m.text,m.cards?.academic_pathway)">核对并保存完整路线</button>
              <details v-else-if="vm.mode==='api' && m.role==='assistant' && m.source==='qwen' && m.status==='ok' && !m.planning && !vm.authorization" class="request-info">
                <summary>更多操作</summary>
                <button class="text-button" @click="openPathway(m.text)">选取建议加入个人路线</button>
              </details>
              <p v-if="m.plan?.status==='confirmed'" class="field-note">已保存修读建议 · 第 {{m.plan.version}} 版</p><details v-if="m.issues?.length" class="request-info">
              <summary>查看本轮规则和数据缺口</summary>
              <div v-for="issue in m.issues" :key="issue.rule_id" class="evidence-item">
                <strong>{{issue.status==='UNKNOWN'?'待核实':issue.status==='PASS'?'已通过':'有冲突'}} · {{issue.message}}</strong>
                <p v-if="issue.unknown_reason">{{issue.unknown_reason}}</p>
                <small v-if="issue.source_ref">{{issue.source_ref}}</small>
              </div>
            </details><details v-if="m.requestId" class="request-info"><summary>查看请求信息</summary><code>{{m.requestId}}</code>
              <template v-if="m.cards?.recommendationTrace">
                <div>后端 {{m.cards.recommendationTrace.protocol}} · PID {{m.cards.recommendationTrace.pid}}</div>
                <code style="overflow-wrap:anywhere">{{m.cards.recommendationTrace.build}}</code>
                <div v-if="m.cards.metrics">模型调用 {{m.cards.metrics.calls}} 次 · 有用量记录 {{m.cards.metrics.with_tokens}} 次，共 {{m.cards.metrics.tokens}} tokens · 收到响应的模型耗时 {{(m.cards.metrics.model_ms/1000).toFixed(1)}} 秒</div>
                <div>需求 {{m.cards.recommendationTrace.deliverable || '未标明'}} · 推荐初判 {{m.cards.recommendationTrace.decision || '未取得'}} {{m.cards.recommendationTrace.decisionBasis}} {{m.cards.recommendationTrace.decisionError}}</div>
                <div v-if="m.cards.tools.length">{{m.cards.tools.join(' · ')}}</div>
                <div>任务 {{m.cards.recommendationTrace.task}} {{m.cards.recommendationTrace.operation}}</div>
                <div>需要推荐 {{m.cards.recommendationTrace.required?'是':'否'}} · 补调 {{m.cards.recommendationTrace.repaired?'是':'否'}}</div>
                <div>推荐工具 {{m.cards.recommendationTrace.attempted?'已提交':'未提交'}} · 引擎 {{m.cards.recommendationTrace.executed?'已执行':'未执行'}} · {{m.cards.recommendationTrace.status}}</div>
                <div>实际匹配 {{m.cards.recommendationTrace.candidates}} 门 · 返回 {{m.cards.recommendationTrace.returned}} 门
                  <span v-if="m.cards.recommendationTrace.requested"> · 数量上限 {{m.cards.recommendationTrace.requested}}</span>
                </div>
                <template v-if="m.cards.recommendationTrace.matching">
                  <div v-for="stats in [m.cards.recommendationTrace.matching]" :key="m.requestId">
                    <div>用户明确数量 {{m.cards?.recommendationTrace?.userCount ?? '未识别唯一数量'}} · 生效上限 {{m.cards?.recommendationTrace?.requested ?? '未知'}}</div>
                    <div v-if="stats.goalSource==='graduation_progress'">按培养方案细分学分与个人修读记录筛选</div>
                    <div v-else>目标来源 {{stats.goalSource || '未知'}} · {{stats.goal || '未提取独立目标，参考本人对话'}}</div>
                    <template v-if="stats.extraction && stats.goalSource!=='graduation_progress'">
                      <div>传入目标 {{stats.extraction.goalProvided ? stats.goal : '无独立目标字段'}}</div>
                      <div>能力分析 {{stats.extraction.mode}} · 原始分层 {{stats.extraction.before ?? 0}} · 能力提取 {{stats.extraction.call}} · JSON {{stats.extraction.json}} · 结构校验 {{stats.extraction.schema}}</div>
                      <div>阶段 {{stats.extraction.stage}} · {{stats.extraction.error || '无异常'}} · 兼容处理 {{stats.extraction.compat?'是':'否'}}</div>
                      <div>原始 {{stats.extraction.raw}} · 有效 {{stats.extraction.valid}} · 规范化 {{stats.extraction.normalized}} · 分层 {{stats.extraction.layered}} · 进入匹配 {{stats.extraction.entered}}</div>
                    </template>
                    <template v-if="stats.strategy">
                    <div>{{stats.strategy}}</div>
                    <div>目录范围 {{stats.catalog}} 门（专业 {{stats.program}}，同届公共 {{stats.shared}}，公共课具体资格待核实）</div>
                    <div>未纳入：专业证据不足 {{stats.missingEvidence}}，公共范围或来源未确认 {{stats.excludedShared}}</div>
                    <div v-if="stats.snapshot!=null">原清单 {{stats.snapshot}} · 本次移出 {{stats.removed}}</div>
                    <div v-else>实际检索 {{stats.searched}} · 去重召回 {{stats.recalled ?? 0}} · 进入评分 {{stats.scored ?? 0}}</div>
                    <div v-if="stats.layers">直接 {{stats.layers.direct}} · 近义 {{stats.layers.synonym}} · 通用能力 {{stats.layers.capability}} · 学科领域 {{stats.layers.domain}}（跨能力可重叠）</div>
                    <div v-if="stats.excludedPassed!=null">排除：已通过 {{stats.excludedPassed}}，在修 {{stats.excludedCurrent}}，未关联 {{stats.noLink ?? 0}}</div>
                    <div v-if="stats.scored!=null">未进入前八 {{stats.outsideShortlist}} · 数量截断 {{stats.trimmed ?? '未知'}} · 不可用能力项 {{stats.rejectedObjectives}}</div>
                    </template>
                    <div v-for="(o,i) in stats.objectives" :key="i">
                      <strong>{{o.skill}}</strong>（{{o.weight}}，掌握 {{o.mastery}}，缺口 {{o.severity}}）
                      <div>技能 {{o.terms.join('、')}} · 近义 {{o.synonyms.join('、') || '无'}}</div>
                      <div>通用能力 {{o.capabilities.join('、') || '未提供'}} · 学科 {{o.domains.join('、') || '未提供'}}</div>
                    </div>
                    <div v-if="stats.unmatched?.length">未匹配能力 {{stats.unmatched.join('、')}}</div>
                    <div v-if="stats.unmatchedDomains?.length">未匹配领域 {{stats.unmatchedDomains.join('、')}}</div>
                    <div v-for="r in m.cards?.recommend_courses?.recommendations" :key="r.course.code">
                      {{r.course.name}} · {{r.match_basis?.source}} {{r.match_basis?.term}} · {{r.match_basis?.level || '历史关联'}} {{r.match_basis?.factor}}
                    </div>
                  </div>
                </template>
                <div>推荐发布 {{m.cards.recommendationTrace.publication}} {{m.cards.recommendationTrace.reason}}</div>
              </template>
              <div v-else-if="m.source==='qwen' && m.status==='ok' && !m.cards?.memoryChanges">本次响应未附运行版本，无法核实后端是否已更新。</div>
            </details></div></article>
            <div v-if="vm.authorization" class="memory-actions authorization-actions">
              <button class="small-button primary" :disabled="vm.pending" @click="send(vm.authorization)">{{vm.authorizationType==='memory'?'授权记忆操作':'授权正式操作'}}</button>
              <button class="small-button" :disabled="vm.pending" @click="send('取消操作')">取消操作</button>
            </div>
            <div v-if="vm.pending && vm.streamingText" class="markdown-answer" style="white-space:pre-wrap">{{vm.streamingText}}</div>
            <div v-else-if="vm.pending" class="thinking" role="status"><Icon name="LoaderCircle" class="spin"/>{{vm.stage}}</div>
          </div>
          <div class="composer-area"><div v-if="vm.error" class="error-message" role="alert"><Icon name="CircleAlert"/><span>{{vm.error}}</span><button v-if="vm.mode==='api' && !vm.curricula.length" class="text-button" @click="vm.setMode('api')">重试连接</button></div><form v-if="vm.needsDevToken" class="composer" @submit.prevent="connect"><label for="dev-token">开发访问令牌</label><input id="dev-token" v-model="devToken" type="password" autocomplete="off" required/><button class="small-button primary" type="submit">连接业务后端</button></form><form class="composer" @submit.prevent="send()"><label class="sr-only" for="chat-input">输入学业规划问题</label><textarea id="chat-input" ref="inputEl" v-model="input" placeholder="问我选课建议，或直接说“帮我录课，高数过了，线代还在学”…" rows="2" maxlength="4000" @keydown="keydown"></textarea><div class="composer-bottom"><button type="button" class="composer-context" @click="openView('profile')"><Icon name="BookOpen" :size="16"/>学业档案</button><span class="enter-hint">Enter 发送 · Shift+Enter 换行</span><button class="send-button" type="submit" :disabled="vm.pending || vm.loading || !input.trim() || !vm.selected" aria-label="发送消息"><Icon :name="vm.pending?'LoaderCircle':'Send'" :class="{spin:vm.pending}" :size="19"/></button></div></form><p class="composer-caption">智辅提供辅助建议，最终修读要求请以学校正式培养方案为准。</p></div>
        </section>

        <aside v-show="activeView==='board'" class="results-pane" aria-label="规划结果">
          <div class="results-heading"><h2>我的规划看板</h2><span class="results-subtitle">{{vm.scenario?'只读情景':vm.viewedSnapshot?'历史快照':vm.mode==='mock'?'演示工作区':'随对话更新'}}</span></div>
          <p v-if="vm.board && !vm.scenario" class="field-note">
            {{vm.historical?'历史结果':'本轮结果'}} · 第 {{vm.board.turn}} 轮
            · {{coverageLabel[vm.board.response.coverage]}} · {{vm.board.response.planning?.is_simulated?'模拟规划':'服务端规划候选'}}
            <span v-if="vm.historical"> · 当前状态版本 {{vm.currentVersion}}</span>
          </p>
          <p v-if="vm.mode==='mock' && vm.shown && !vm.scenario" class="field-note">{{vm.historical || vm.viewedSnapshot?'历史演示结果':'演示样例'}} · {{vm.selected?.curriculum_id}} · {{vm.selected?.curriculum_version}} · 待核验 · 仅供预览</p>
          <div v-if="vm.scenario" class="scenario-note"><strong>情景推演 · 只读</strong><p>{{coverageLabel[vm.scenario.coverage]}}</p><p>{{vm.scenario.planning?.scenario_diff?.summary}}</p><button class="text-button" @click="vm.scenario=null">结束预览，回到原方案</button></div>
          <section class="result-card plan-card"><div class="card-title"><span class="card-icon teal"><Icon name="Layers"/></span><h3>{{vm.mode==='mock'?'推荐方案':'学期课程修读建议'}}</h3><span v-if="vm.shown?.planning" class="badge neutral">{{vm.mode==='mock'?'演示':planLabel[vm.shown.planning.planning_status]}}</span></div>
            <template v-if="vm.candidate"><div class="plan-tabs"><button v-for="(p,i) in vm.candidates" :key="p.candidate_id" :class="{selected:vm.activeCandidate===i}" @click="vm.activeCandidate=i">{{p.label}}</button><button class="compare-button" :disabled="vm.candidates.length<2" @click="dialog='compare'"><Icon name="GitCompareArrows" :size="15"/>对比</button></div><div class="plan-overview"><strong>{{vm.candidate.total_credits}}<span>学分</span></strong><span>{{vm.candidate.course_codes.length}} 门课程 · {{candidateStatus(vm.candidate)}}</span></div><ul class="course-list"><li v-for="code in vm.candidate.course_codes" :key="code"><span><i></i>{{courseName(code)}}</span><small v-if="courseCredits(code) !== null">{{courseCredits(code)}} 学分</small></li></ul><div class="plan-alert"><Icon name="CircleAlert" :size="14"/>{{vm.candidate.has_unknown?'上课时间或其他规则仍待核实':'请查看方案规则及数据来源'}}</div><p v-if="vm.mode==='api'" class="field-note">确认后保存为个人修读建议。学校正式选课通过教务系统办理。</p><div class="card-footer"><button v-if="vm.canConfirm" class="small-button" :disabled="vm.pending" @click="send('申请确认规划 '+vm.candidate.candidate_id)">申请确认规划</button><small v-else-if="vm.mode==='api'">当前候选不可申请确认</small><button class="text-button" @click="showSources()">查看依据<Icon name="ChevronRight" :size="14"/></button><button v-if="vm.mode==='mock'" class="small-button" :disabled="!!vm.scenario || !!vm.viewedSnapshot" @click="vm.saveSnapshot()"><Icon name="Bookmark" :size="14"/>保存本机快照</button></div></template>
            <div v-else class="empty-state"><Icon name="Layers" :size="25"/><p>{{vm.shown?.planning?.infeasibility?.summary || '暂无修读建议。'}}</p><span v-if="vm.shown?.planning">{{planLabel[vm.shown.planning.planning_status]}}</span><button class="text-button" :disabled="!vm.selected" @click="send('帮我规划下学期26学分的课程',true)">开始规划</button></div>
            <p v-if="vm.shown?.planning?.truncated" class="field-note">仍可能有其他可行组合。</p>
            <details v-if="vm.shown?.planning?.relaxations?.length"><summary>查看条件调整建议</summary><p v-for="r in vm.shown.planning.relaxations" :key="r.suggestion_id">{{r.description}}</p></details>
          </section>
          <section class="result-card"><div class="card-title"><span class="card-icon violet"><Icon name="BarChart3"/></span><h3>学分进度</h3><span class="badge neutral">{{creditRows.length?'模拟数据':diagnosis && !vm.scenario?'个人自查':vm.audit?.simulated?'模拟修读依据':vm.audit?coverageLabel[vm.audit.coverage]:'待审核'}}</span></div><template v-if="creditRows.length"><div class="credit-overview"><div class="credit-ring" :style="{'--progress':`${progress}%`}"><span>{{progress}}<small>%</small></span></div><div><p><strong>{{earned}}</strong><span> / {{total}} 学分</span></p><small>已完成 · 还需 {{total-earned}} 学分</small></div></div><div v-for="r in creditRows" :key="r.name" class="credit-row"><div><span>{{r.name}}</span><small>{{r.earned}} / {{r.required}}</small></div><div class="progress-track" role="progressbar" :aria-label="r.name" :aria-valuenow="r.earned" :aria-valuemax="r.required" aria-valuemin="0"><span :style="{width:`${r.earned/r.required*100}%`}"></span></div></div></template><div v-else-if="diagnosis && !vm.scenario" class="personal-progress">
            <div v-if="boardProgress" class="credit-visual-hero">
              <div class="credit-donut" :style="boardDonutStyle" role="img" :aria-label="`课程学分已完成${boardProgressPercent}%`">
                <div>
                  <strong>{{boardProgress.course_required ? boardProgressPercent + '%' : '—'}}</strong>
                  <span>课程学分</span>
                </div>
              </div>
              <div class="credit-legend-list">
                <p><span class="legend-dot dot-earned"></span>已通过<strong>{{boardProgress.earned}}<small> 学分</small></strong></p>
                <p><span class="legend-dot dot-inprog"></span>正在修读<strong>{{boardProgress.in_progress}}<small> 学分</small></strong></p>
                <p><span class="legend-dot dot-target"></span>课程要求<strong>{{boardProgress.course_required ?? '待核验'}}<small v-if="boardProgress.course_required"> 学分</small></strong></p>
              </div>
            </div>
            <p v-if="boardProgress" class="credit-chart-footnote">只统计确认通过的课程；在修与实践学分不计入环图。各模块超修学分不自动抵扣其他模块。</p>
            <div v-if="boardPrimaryModules.length" class="credit-module-grid">
              <article v-for="(m, idx) in boardPrimaryModules" :key="m.name" class="credit-module-card">
                <div class="credit-module-head">
                  <span class="credit-module-icon" :class="'tone-'+idx"><Icon :name="idx===0?'Compass':idx===1?'BookOpen':'Brain'" :size="16"/></span>
                  <span class="credit-module-title">{{m.name}}</span>
                  <span class="credit-module-chip" :class="{'is-met':m.status==='met'}">{{boardModuleStatusText(m)}}</span>
                </div>
                <div class="credit-module-score">
                  <strong>{{m.earned}}</strong><span> / {{m.required ?? '—'}} 学分</span>
                </div>
                <div class="credit-module-bar" role="progressbar" :aria-label="m.name" :aria-valuenow="m.earned" :aria-valuemax="m.required || 100" aria-valuemin="0">
                  <span :class="'bar-tone-'+idx" :style="{width: modulePercent(m.earned, m.required) + '%'}"></span>
                </div>
                <p class="credit-module-meta">
                  {{m.remaining===null?'请结合培养方案核对':m.remaining?'还需 '+m.remaining+' 学分':'已达数量要求'}}<span v-if="m.in_progress"> · 在修 {{m.in_progress}}</span>
                </p>
                <button v-if="m.name!=='专业课程' && (boardProgress?.modules || []).some(sub=>sub.nested && sub.category===m.name)" type="button" class="text-button credit-module-toggle" @click="expandedBoardModule = expandedBoardModule===m.name ? '' : m.name">
                  {{expandedBoardModule===m.name ? '收起细分' : '查看细分'}}
                  <Icon :name="expandedBoardModule===m.name ? 'ChevronDown' : 'ChevronRight'" :size="13"/>
                </button>
              </article>
            </div>
            <div v-if="expandedBoardModule && boardProgress" class="credit-submodule-box">
              <h4>{{expandedBoardModule}} · 细分模块进度</h4>
              <div v-for="sub in boardProgress.modules.filter(x=>x.nested && x.category===expandedBoardModule)" :key="sub.name" class="credit-sub-row">
                <span class="credit-sub-name">{{sub.name}}</span>
                <div class="credit-module-bar compact"><span :style="{width: modulePercent(sub.earned, sub.required) + '%'}"></span></div>
                <strong>{{sub.earned}} / {{sub.required ?? '—'}}</strong>
              </div>
            </div>
            <MajorCredits v-if="boardProgress" :modules="boardProgress.modules"/>
            <div v-if="!boardProgress">
              <p>个人自查 · 含自报记录</p>
              <strong v-if="diagnosis.record_status==='MISSING'">尚未提供修读记录，暂时无法计算实际学分缺口。</strong>
              <strong v-else>按已录入记录，已通过 {{diagnosis.credits.PASSED}} 学分 · 在修 {{diagnosis.credits.IN_PROGRESS}} 学分</strong>
            </div>
            <p class="credit-next-step">{{nextStep}}</p>
            <button class="text-button" @click="focusRulesCard">查看下方规则检查</button>
          </div><div v-else class="empty-state compact"><p>{{vm.audit?.unknown_reason || '当前接口尚未返回可核验的学分数值。'}}</p><small v-if="vm.auditBoard">{{vm.auditBoard.turn===vm.revision && !vm.pending?'本轮审核':'历史审核'}} · 第 {{vm.auditBoard.turn}} 轮 · 状态版本 {{vm.auditBoard.state_version}} · {{vm.audit && coverageLabel[vm.audit.coverage]}}</small>
          <details v-if="vm.audit?.evidence_refs?.length"><summary>查看审核依据</summary><ul><li v-for="source in vm.audit.evidence_refs" :key="source">{{source}}</li></ul></details></div><button class="text-button credit-link" @click="openView('profile')">查看学业档案<Icon name="ChevronRight" :size="14"/></button></section>
          <details ref="rulesDetailsEl" class="result-card rules-card" open><summary class="card-title rules-summary"><span class="card-icon mint"><Icon name="ShieldCheck"/></span><h3>规则检查</h3><span class="badge neutral">{{boardRules.length}} 项</span><Icon name="ChevronDown" :size="16" class="rules-chevron"/></summary><p v-if="hasEstimatedRules" class="rules-estimate-note">仅按已录入记录估算，实际缺口可能更小或为零</p><div v-if="!boardRules.length" class="empty-state compact"><p>暂无规则检查结果，不能视为已通过。</p></div><button v-for="r in boardRules" :key="r.rule_id" class="rule-row" @click="showSources(r)"><Icon :name="r.status==='PASS'?'Check':r.status==='FAIL'?'X':'CircleAlert'" :class="r.status.toLowerCase()" :size="17"/><span>{{formatRuleMessage(r)}}</span><small :class="r.status.toLowerCase()">{{r.status==='PASS'?'通过':r.status==='FAIL'?'冲突':'待核实'}}</small><Icon name="ChevronRight" :size="14"/></button><p class="field-note">未知条件会单独标出，避免把“未知”当“通过”。</p></details>
          <section class="result-card"><div class="card-title"><span class="card-icon peach"><Icon name="Brain"/></span><h3>我的记忆</h3><span class="badge neutral">{{vm.mode==='mock'?'仅本机演示':'后端返回'}}</span></div><template v-if="vm.mode==='mock'"><div v-for="p in vm.preferences" :key="p.id" class="memory-item"><div><span class="memory-scope">{{memoryLabels[p.scope]}}</span><button class="icon-button" :aria-label="`删除偏好 ${p.content}`" @click="vm.removePreference(p.id)"><Icon name="Trash2" :size="14"/></button></div><p>{{p.content}}</p><div v-if="p.status==='pending'" class="memory-actions"><span>等待你的确认</span><button class="small-button primary" @click="vm.confirmPreference(p.id)">保存到本机</button><button class="text-button" @click="vm.removePreference(p.id)">取消</button></div><small v-else class="pass">已保存在本机演示区</small></div><div v-if="!vm.preferences.length" class="empty-state compact"><p>暂无长期偏好。</p><button class="small-button" :disabled="vm.pending" @click="send('以后希望每学期学习负担均衡，请记住这个偏好',true,true)">试存演示偏好</button></div></template><template v-else>
            <div v-for="p in vm.memories" :key="p.memory_id" class="memory-item" :data-memory-id="p.memory_id">
              <span class="memory-scope">{{memoryLabels[p.category]}} · {{p.status==='confirmed'?'已确认':'待确认'}}</span>
              <p>{{memoryContentLabel(p.content)}}</p>
              <button v-if="p.status==='pending'" class="small-button" :disabled="vm.pending" @click="send('确认记忆 '+p.memory_id)">申请确认</button>
              <button class="small-button" :disabled="vm.pending" @click="send('删除记忆 '+p.memory_id)">申请删除</button>
            </div>
            <template v-if="personal?.memory?.enabled">
              <p class="field-note">自动记忆已开启 · 可在学业档案中管理</p>
              <p v-for="item in personal.memory.items" :key="item.kind">{{hintLabels[item.kind]}} · {{item.value}}</p>
            </template>
            <p v-else-if="!vm.memories.length" class="field-note">当前会话范围内暂无待确认或已确认的长期记忆。</p>
          </template></section>
        </aside>
      </main>
      <main v-else class="workspace-page" :inert="changingWorkspace" :aria-label="viewTitles[activeView]">
        <div class="workspace-page-inner">
          <header class="workspace-page-header">
            <div>
              <span class="eyebrow">PATHPILOT WORKSPACE</span>
              <h2>{{viewTitles[activeView]}}</h2>
            </div>
            <button type="button" class="small-button" @click="openView('chat')"><Icon name="ArrowLeft" :size="15"/>返回规划对话</button>
          </header>
          <section class="workspace-page-card">
            <PersonalWorkspace v-if="vm.mode==='api' && activeView==='profile'"
              :key="activeView+selectedKey" tab="profile" :curriculum="vm.selected" :session-id="vm.getSessionId()"
              :candidate-id="vm.scenario || vm.historical ? undefined : vm.candidate?.candidate_id"
              @changed="personalChanged"
              @continue-draft="codes=>{openView('chat');input='参考已有草稿中的 '+codes.join('、')+'，我希望调整：'}"/>
            <template v-else-if="activeView==='pathway'">
              <PersonalWorkspace :key="selectedKey" tab="pathway" :answer="routeAnswer" :suggestion="suggestedRoute" :curriculum="vm.selected" @changed="personalChanged"/>
              <div class="workspace-page-footer">
                <p class="field-note">结合个人目标和当前方案，生成分阶段学习建议。</p>
                <button type="button" class="small-button primary" @click="openView('chat');input='请结合我的发展目标和当前培养方案，制定长期学习路线。我当前的目标是：'">在会话中规划路线</button>
              </div>
            </template>
            <template v-else-if="activeView==='profile'">
              <p class="dialog-intro">按年级、专业、培养项目和版本选择方案。目录待核验不代表已正式支持。</p>
              <div class="filter-row"><div class="search-field"><Icon name="Search" :size="17"/><input v-model="filter" aria-label="搜索培养方案" placeholder="搜索年级或专业"/></div><select v-model="coverageFilter" aria-label="筛选覆盖状态"><option value="all">全部状态</option><option value="pending">待核验</option><option value="verified">已核验</option></select></div>
              <button v-for="c in offered" :key="keyOf(c)" class="curriculum-option" :class="{chosen:sameCurriculumLocal(c)}" @click="vm.select(c)"><span><strong>{{c.cohort}}级 · {{majorName(c)}}</strong><small>{{c.program_track}} · {{c.curriculum_id}} · {{c.curriculum_version}}</small></span><span class="badge amber">待核验</span></button>
              <p v-if="!offered.length" class="field-note">没有符合筛选条件的目录项；当前目录接口没有提供已核验状态。</p>
              <div class="section-separator"></div>
              <h3>已修课程草稿</h3>
              <p class="field-note">用户自报，仅保存在本浏览器。尚未提交后端，不改变正式学分核算；导出后交数据模块对接。</p>
              <form class="course-form" @submit.prevent="addCourse"><label>课程代码<input v-model="draftCode" placeholder="如 CS101" maxlength="60" required/></label><label>学分<input type="number" v-model.number="draftCredit" step="0.5" min="0.5" max="30" required/></label><label>修读状态<select v-model="draftStatus"><option value="PASSED">已通过</option><option value="IN_PROGRESS">在修</option><option value="FAILED">未通过</option></select></label><button class="small-button primary">添加</button></form>
              <p v-if="draftError" role="alert" class="fail">{{draftError}}</p>
              <div class="draft-table"><div v-for="(c,i) in draftCourses" :key="c.code"><span>{{c.code}}</span><span>{{c.credits}} 学分</span><small>{{c.status}}</small><button class="icon-button" :aria-label="`删除课程 ${c.code}`" @click="draftCourses.splice(i,1);persistDraft()"><Icon name="Trash2" :size="15"/></button></div></div>
              <button class="small-button" :disabled="!draftCourses.length" @click="downloadDraft"><Icon name="Download" :size="15"/>导出自报课程 CSV</button>
            </template>
          </section>
        </div>
      </main>
    </div>
  </div>

  <div v-if="dialog" class="modal-backdrop" @click.self="dialog=null" @keydown.esc="dialog=null" @keydown="focusTrap"><section ref="dialogEl" class="modal" role="dialog" aria-modal="true" aria-labelledby="dialog-title"><header><div><span class="eyebrow">PATHPILOT WORKSPACE</span><h2 id="dialog-title">{{{compare:'方案 A / B 对比',sources:'规则与依据',help:'关于智辅'}[dialog]}}</h2></div><button class="icon-button" aria-label="关闭弹窗" @click="dialog=null"><Icon name="X" :size="22"/></button></header>
    <template v-if="dialog==='compare'"><p class="dialog-intro">{{vm.mode==='mock'?'课程名称与学分均为演示。':'课程与学分取自后端响应。'}}时间未知的方案不能标为无冲突。</p><p v-if="sharedCourses.length">共同课程：{{sharedCourses.map(courseName).join("、")}}</p><div class="comparison-grid"><article v-for="c in compared" :key="c.candidate_id"><span class="badge teal-badge">{{c.label}}</span><h3>{{c.total_credits}} <small>学分</small></h3><p>{{candidateStatus(c)}}</p><ul><li v-for="code in c.course_codes.filter(code => !sharedCourses.includes(code))" :key="code">{{courseName(code)}}</li></ul><small v-for="item in c.unmet_preferences" :key="item">待满足：{{item}}</small></article></div><button class="small-button" :disabled="vm.mode!=='mock'" @click="dialog=null;send('如果下学期延后机器学习基础，会有什么影响？',true)"><Icon name="GitCompareArrows" :size="16"/>体验只读情景推演</button><p v-if="vm.mode!=='mock'" class="field-note">可在对话中提出具体情景，后端求解后会显示只读结果。</p></template>
    <template v-else-if="dialog==='sources'"><p class="dialog-intro">{{sourceRule ? formatRuleMessage(sourceRule) : '以下证据随当前培养方案展示。证据引用本身不代表条件已核实。'}}</p><p v-if="hasEstimatedRules" class="field-note" style="margin-top:-8px;margin-bottom:12px">注：仅按已录入记录估算，实际缺口可能更小或为零。</p><div v-for="r in sourceRule?[sourceRule]:boardRules" :key="r.rule_id" class="evidence-item"><div><strong>{{r.rule_id}}</strong><span class="badge" :class="r.status==='UNKNOWN'?'amber':r.status==='PASS'?'teal-badge':'fail-badge'">{{ruleStatusLabel(r.status)}}</span></div><p>{{formatRuleMessage(r)}}</p><dl><dt>证据类型</dt><dd>{{evidenceLevelLabel(r.evidence_level)}}</dd><dt>来源</dt><dd><a v-if="safeExternalUrl(r.source_ref)" :href="safeExternalUrl(r.source_ref)!" target="_blank" rel="noopener noreferrer">查看原始来源</a><span v-else>{{r.source_ref || '系统规则 / 暂无外部文件引用'}}</span></dd><template v-if="r.course_codes?.length"><dt>涉及课程</dt><dd>{{r.course_codes.map(courseName).join('、')}}</dd></template><template v-if="r.status==='UNKNOWN' || r.unknown_reason"><dt>待核实原因</dt><dd>{{unknownReasonLabel(r)}}</dd></template><template v-if="verifyGuide(r)"><dt>如何核实</dt><dd>{{verifyGuide(r)}}</dd></template><dt>适用方案</dt><dd>{{r.curriculum?.curriculum_id || vm.selected?.curriculum_id}} · {{r.curriculum?.curriculum_version || vm.selected?.curriculum_version}}</dd><template v-if="r.verified_at"><dt>核验时间</dt><dd>{{r.verified_at}}</dd></template></dl></div><p v-if="!boardRules.length" class="field-note">尚无可展示的规则依据。</p></template>
    <template v-else><div class="about-brand"><span class="brand-symbol"><Icon name="Compass" :size="28"/></span><div><h3>智辅 · PathPilot</h3></div></div><p>面向学生的学业规划课程项目，采用对话、可管理记忆与有依据的课程建议。不代表学校官方教务系统，也不代替正式选课。</p><ul class="help-list"><li><strong>本地演示：</strong>固定模拟数据及规则分支，不调用大模型。偏好、课程草稿和方案快照保存在此浏览器。</li><li><strong>连接后端：</strong>通过培养方案、会话及对话接口读取后端状态。消息中的来源标签区分 Mock、Qwen 和系统响应。</li><li><strong>正式操作与会话恢复</strong> 正式确认、培养方案切换及回滚由后端提案和授权。可在对话中提供目标方案或历史版本。当前服务未提供历史版本列表和完整消息记录接口。</li><li><strong>你的数据：</strong>可通过浏览器清除此站点的本地数据；不要录入教务密码。</li></ul></template>
  </section></div>
</template>
