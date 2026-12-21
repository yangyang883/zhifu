import { computed, ref, watch } from 'vue'
import type { ChatTurnResponse, CurriculumKey, Memory } from '../types/contracts'
import { acceptsResponse, eligibleCandidate, sameCurriculum, type LocalPreference, type Message, type Mode, type Snapshot } from '../domain'
import { curricula as demoCurricula, makeResponse } from '../mocks/chat'
import { ApiError, chatTurn, getCurricula, getSession, readSession, listSessions, type SessionSummary, type SessionState } from '../api/client'

export function createWorkbench() {
  const stage=ref(''), streamingText=ref('')
  const queryMode=new URLSearchParams(window.location.search).get('mode')
  const mode=ref<Mode>(queryMode==='mock'||queryMode==='api'?queryMode:(import.meta.env.VITE_API_MODE==='mock'?'mock':'api'))
  const curricula=ref<CurriculumKey[]>(mode.value==='mock'?[...demoCurricula]:[])
  const selected=ref<CurriculumKey|null>(curricula.value[0] || null)
  const messages=ref<Message[]>([]), response=ref<ChatTurnResponse|null>(selected.value?makeResponse(selected.value,'',0,true):null)
  const scenario=ref<ChatTurnResponse|null>(null), pending=ref(false), loading=ref(false), error=ref(''), notice=ref('')
  const preferences=ref<LocalPreference[]>([]), snapshots=ref<Snapshot[]>([]), activeCandidate=ref(0)
  const needsDevToken=ref(false)
  const viewedSnapshot=ref<string|null>(null)
  let generation=0, turn=0
  let sessionId:string|undefined
  const sessionKey = 'pathpilot-current-session'+(sessionStorage.getItem('local-workspace')||'')
  const savedPlanKey = 'pathpilot-previous-planner-result'+(sessionStorage.getItem('local-workspace')||'')
  const getToken = () => sessionStorage.getItem('pathpilot-dev-token')
  let activeToken = getToken()
  const memories = ref<Memory[]>([])
  const sessions = ref<SessionSummary[]>([])
  const currentSessionId = ref<string>()
  async function refreshSessions() {
    if(mode.value!=='api')return
    const ticket=generation, token=activeToken
    try {
      const rows=await listSessions()
      if(ticket===generation && token===getToken())sessions.value=rows
    } catch {
      if(ticket===generation)notice.value='历史对话列表暂时无法加载，请稍后重试。'
    }
  }
  async function openSession(id:string) {
    if(pending.value || loading.value || !selected.value || !syncIdentity())return
    const curriculum=selected.value, ticket=generation, token=activeToken
    loading.value=true;error.value=''
    try {
      const session=await readSession(id,curriculum)
      if(ticket!==generation || token!==getToken())return
      clear()
      sessionId=id
      applySession(session)
      messages.value=session.messages || []
      sessionStorage.setItem(sessionKey,JSON.stringify({id,curriculum}))
      notice.value='已恢复历史对话，可以继续交流。'
    } catch(e) {
      if(ticket===generation)error.value=e instanceof Error?e.message:'无法读取历史对话'
    } finally {if(ticket===generation)loading.value=false}
  }
  const board = ref<SessionState['result']>(null)
  const auditBoard = ref<SessionState['result']>(null)
  const revision = ref<number>()
  const currentVersion = ref<number>()
  const historical = ref(false)
  const authorization = ref<string>()
  const authorizationType = ref<"memory" | "formal" | "switch">()
  let proposalVersion: number | undefined
  function applySession(session:SessionState, completed?:ChatTurnResponse) {
    currentSessionId.value=session.session_id
    memories.value = session.memories.filter(memory => !memory.curriculum || sameCurriculum(memory.curriculum, session.curriculum))
    revision.value = session.revision
    historical.value = !completed || board.value?.response.request_id !== completed.request_id
    currentVersion.value = session.state_version
    if (session.memory_authorization) {
      authorization.value = '确认 '+session.memory_authorization.token
      authorizationType.value = 'memory'
      proposalVersion = session.state_version
    } else if ('memory_authorization' in session && authorizationType.value==='memory') {
      authorization.value=undefined
      authorizationType.value=undefined
    }
    if (session.result && session.result.response.source!=='mock' && selected.value &&
        acceptsResponse(session.result.response,selected.value,generation,generation)) {
      const saved = session.result
      if (saved.response.audit) auditBoard.value = saved
      if (saved.response.planning && !saved.response.planning.scenario_diff) {
        if (board.value?.response.request_id !== saved.response.request_id) activeCandidate.value = 0
        board.value = saved
        response.value = saved.response
        try { sessionStorage.setItem(savedPlanKey,JSON.stringify(saved)) } catch { /* server result remains available */ }
        historical.value = saved.turn !== session.revision || saved.state_version !== session.state_version ||
          (!!completed && completed.request_id !== saved.response.request_id)
      } else if (saved.response.audit && !board.value) {
        // RC4 returns a single latest board. An audit can replace the server's last planner snapshot.
        try {
          const previous = JSON.parse(sessionStorage.getItem(savedPlanKey) || 'null') as SessionState['result']
          if (previous?.response.planning && previous.response.source!=='mock' && previous.turn < saved.turn &&
              previous.response.session_id === session.session_id && saved.response.student_id &&
              previous.response.student_id === saved.response.student_id &&
              acceptsResponse(previous.response,session.curriculum,generation,generation)) {
            board.value = previous
            response.value = previous.response
            historical.value = true
          }
        } catch { /* the audit is still available */ }
      }
    }
  }
  const uid=()=>crypto.randomUUID()
  try {
    const stored=JSON.parse(localStorage.getItem('pathpilot-ui-v1') || '{}')
    if(Array.isArray(stored.preferences))preferences.value=stored.preferences.filter((x:LocalPreference)=>typeof x.id==='string' && typeof x.content==='string' && ['long_term','current_plan'].includes(x.scope) && ['pending','confirmed'].includes(x.status))
    if(Array.isArray(stored.snapshots))snapshots.value=stored.snapshots.filter((x:Snapshot)=>x.curriculum && x.response && typeof x.id==='string').slice(0,20)
  } catch {notice.value='本机存储无法读取，已使用新的工作区。'}
  watch([preferences,snapshots],()=>{try{localStorage.setItem('pathpilot-ui-v1',JSON.stringify({preferences:preferences.value,snapshots:snapshots.value}))}catch{notice.value='浏览器存储不可用，本次修改未保存到本机。'}},{deep:true})
  const shown=computed(()=>scenario.value || response.value)
  const candidates=computed(()=>shown.value?.planning?.plan_candidates || [])
  const candidate=computed(()=>candidates.value[activeCandidate.value] || candidates.value[0])
  const audit = computed(() => scenario.value?.audit ?? auditBoard.value?.response.audit ?? shown.value?.audit)
  const canConfirm = computed(() => mode.value === 'api' && !pending.value && !authorization.value &&
    !historical.value && !scenario.value && board.value?.response.source !== 'mock' &&
    board.value?.state_version === currentVersion.value && shown.value?.planning?.planning_status === 'OK' &&
    !shown.value.planning.is_simulated && candidate.value && eligibleCandidate(candidate.value))
  const rules=computed(()=>{
    const all=[...(shown.value?.issues || []),...(audit.value?.rule_issues || []),...(shown.value?.planning?.errors || []),...(candidate.value?.hard_issues || [])]
    return [...new Map(all.map(r=>[r.rule_id,r])).values()]
  })
  function clear() {
    currentSessionId.value=undefined
    board.value=null;auditBoard.value=null;revision.value=undefined;memories.value=[];currentVersion.value=undefined;historical.value=false;authorization.value=undefined;authorizationType.value=undefined;proposalVersion=undefined
    generation++;sessionId=undefined;pending.value=false;loading.value=false;messages.value=[];response.value=null;scenario.value=null;activeCandidate.value=0;error.value='';viewedSnapshot.value=null}
  function select(c:CurriculumKey|null) {
    clear();selected.value=c
    sessionStorage.removeItem(sessionKey)
    sessionStorage.removeItem(savedPlanKey)
    preferences.value=preferences.value.filter(p=>p.scope==='long_term')
    notice.value=mode.value==='mock'?'已选择演示培养方案。':''
    if(mode.value==='api')void refreshSessions()
  }
  async function setMode(value:Mode) {
    activeToken = getToken()
    sessionStorage.setItem('pathpilot-mode',value)
    clear();sessions.value=[];needsDevToken.value=false;mode.value=value;selected.value=null;curricula.value=[];notice.value='';loading.value=true
    const ticket=generation, token=activeToken
    try {
      const list=value==='mock'?[...demoCurricula]:await getCurricula()
      if(ticket!==generation || token!==getToken())return
      curricula.value=list
      if(value==='mock') {
        selected.value=list[0] || null
        response.value=selected.value?makeResponse(selected.value,'',0,true):null
        return
      }
      await refreshSessions()
      if(ticket!==generation || token!==getToken())return
      const previous = JSON.parse(sessionStorage.getItem(sessionKey) || 'null') ||
        (list.length===1 && sessions.value[0] ? {id:sessions.value[0].session_id,curriculum:list[0]} : null)
      const choice = list.find(c=>sameCurriculum(c,previous?.curriculum))
      selected.value = list.length===1 ? list[0]! : null
      if (!choice || typeof previous.id !== 'string') return
      const session = await readSession(previous.id,choice)
      if(ticket!==generation || token!==getToken())return
      selected.value = choice
      sessionId = session.session_id
      applySession(session)
      messages.value=session.messages || []
      notice.value='已恢复服务器会话、可用看板和记忆。'
    }
    catch(e){if(ticket===generation){
      needsDevToken.value=e instanceof ApiError && e.code==='DEV_AUTH_REQUIRED'
      error.value=e instanceof Error?e.message:'无法载入培养方案'
    }}finally{if(ticket===generation)loading.value=false}
  }
  async function connectWithToken(value:string) {
    sessionStorage.setItem('pathpilot-dev-token',value.trim())
    await setMode('api')
  }
  function syncIdentity() {
    if (mode.value !== 'api' || activeToken === getToken()) return true
    clear()
    sessionStorage.removeItem(sessionKey)
    sessionStorage.removeItem(savedPlanKey)
    void setMode('api')
    return false
  }
  async function send(text:string, preview=false) {
    if (!syncIdentity()) return
    const value=text.trim();if(!value || pending.value || loading.value)return
    if(!selected.value){error.value='请先选择年级、专业及培养方案。';return}
    const curriculum={...selected.value}, ticket=generation, local=mode.value==='mock'
    const confirmation = value===authorization.value ? proposalVersion : undefined
    const planRequest = /^申请确认规划 [A-Za-z0-9:_-]{1,180}$/.test(value)
    const wasCurrent = canConfirm.value
    stage.value='正在连接学业顾问';streamingText.value=''
    pending.value=true;error.value='';notice.value='';scenario.value=null;viewedSnapshot.value=null
    const authorizedSwitch=authorizationType.value==='switch' && value===authorization.value
    authorization.value=undefined
    authorizationType.value=undefined
    const isAuthorization = /^确认 [a-f0-9]{32}$/.test(value)
    const token = activeToken
    messages.value.push({id:uid(),role:'user',text:isAuthorization?'授权本次操作':value})
    try {
      let result:ChatTurnResponse & {cards?:import("../domain").TurnCards;sheetStatus?:import("../api/client").PersonalStatus;courseDraft?:import("../api/client").CourseDraftRow[]}
      if(local) {
        await new Promise(resolve=>setTimeout(resolve,450))
        const memoryPreview=preview && /请记住/.test(value)
        result=makeResponse(curriculum,value,++turn,preview && !memoryPreview)
        if(memoryPreview) {
          if(ticket===generation)preferences.value.push({id:uid(),content:value,scope:'long_term',status:'pending'})
          result.message='已提取一条待确认偏好，请在“我的记忆”卡片中选择保存或取消。它只保存在本机演示区，不会写入正式后端。'
        }
      } else {
        const session=sessionId ? await readSession(sessionId,curriculum) : await getSession()
        if(ticket!==generation)return
        if (!syncIdentity()) return
        if (isAuthorization && session.state_version !== confirmation) throw new ApiError('授权条件已变化，请重新申请。')
        if (planRequest && (!wasCurrent || session.state_version !== board.value?.state_version ||
          !('revision' in session) || session.revision !== board.value?.turn ||
          value !== '申请确认规划 '+candidate.value?.candidate_id)) throw new ApiError('候选已过期或尚未满足正式条件。')
        proposalVersion = session.state_version
        sessionId=session.session_id
        sessionStorage.setItem(sessionKey,JSON.stringify({id:sessionId,curriculum}))
        result=await chatTurn({message:value,curriculum,session_id:sessionId},session.state_version,authorizedSwitch,(label,text)=>{
          if(ticket!==generation || token!==getToken())return
          stage.value=label
          streamingText.value=text
        },!!messages.value.at(-2)?.openSheet)
      }
      if(ticket!==generation || (!local && !syncIdentity()))return
      if(authorizedSwitch && result.status==='ok' && result.source==='system' && result.curriculum && result.session_id &&
        result.session_id!==sessionId) {
        const next=await readSession(result.session_id,result.curriculum)
        if(ticket!==generation || token !== getToken())return
        select(next.curriculum)
        curricula.value=[next.curriculum]
        sessionId=next.session_id
        sessionStorage.setItem(sessionKey,JSON.stringify({id:sessionId,curriculum:next.curriculum}))
        applySession(next)
        messages.value.push({id:uid(),role:'assistant',text:result.message,source:result.source,requestId:result.request_id})
        return
      }
      streamingText.value=''
      if(!acceptsResponse(result,curriculum,ticket,generation))throw new ApiError('返回结果与当前培养方案不一致，已阻止显示。',result.request_id,'CURRICULUM_MISMATCH')
      const action = result.intent?.business_action?.action
      const proposal = result.message.match(/^请回复「(确认 [a-f0-9]{32})」授权本次(正式|记忆)操作。$/)
      const memoryAction=action==='CONFIRM_MEMORY' || action==='DELETE_MEMORY'
      const formalAction=action==='CONFIRM_PLAN' || action==='ROLLBACK_PLAN' || action==='SWITCH_CURRICULUM'
      authorization.value = !local && result.status==='ok' && proposal && (memoryAction || formalAction || result.source==='system') ? proposal[1] : undefined
      authorizationType.value = authorization.value
        ? (memoryAction ? 'memory' : action==='SWITCH_CURRICULUM' ? 'switch' : 'formal') : undefined
      const prior=messages.value.at(-2)
      if(result.sheetStatus && prior?.openSheet)prior.sheetStatus=result.sheetStatus
      if(result.courseDraft?.length && prior?.draft?.length && prior.draft.every(old=>
        result.courseDraft?.some(row=>row.course===old.course))){
        prior.replaced=true
      }
      messages.value.push({id:uid(),role:'assistant',cards:authorization.value?undefined:result.cards,draft:authorization.value?undefined:result.courseDraft,text:authorization.value?(memoryAction?'请授权本次记忆操作。':'请授权本次正式操作。'):result.clarification || result.message,status:result.status,plan:result.source==='system' && result.status==='ok' ? result.plan : null,issues:result.issues,planning:authorization.value?null:result.planning,requestId:result.request_id,source:result.source})
      if(result.status!=='error' && result.planning?.scenario_diff) scenario.value=result
      if(local) {
        if(result.planning && !scenario.value) {
          response.value=result
          activeCandidate.value=0
          historical.value=false
        } else if(!result.planning && response.value) historical.value=true
      } else if(sessionId) {
        const session = await readSession(sessionId,curriculum)
        if(ticket!==generation || token !== getToken())return
        applySession(session,result)
        await refreshSessions()
        if (authorization.value && session.state_version !== proposalVersion) authorization.value=undefined
        if(result.status==='error' || result.status==='clarify') historical.value=true
      }
    } catch(e) {
      if(ticket===generation){
        historical.value=true
        authorization.value=undefined
        needsDevToken.value=e instanceof ApiError && e.code==='DEV_AUTH_REQUIRED'
      }
      if(ticket===generation)error.value=e instanceof ApiError?`${e.message}${e.requestId?`（请求 ${e.requestId}）`:''}`:e instanceof Error?e.message:'请求失败'
    } finally {if(ticket===generation)pending.value=false}
  }
  function confirmPreference(id:string) {if(mode.value!=='mock')return;preferences.value=preferences.value.map(p=>p.id===id?{...p,status:'confirmed'}:p);notice.value='演示偏好已保存在此浏览器，未提交到后端。'}
  function removePreference(id:string) {preferences.value=preferences.value.filter(p=>p.id!==id);notice.value='已从本机演示记忆中删除，不会再展示这条偏好。'}
  function saveSnapshot() {
    if(mode.value!=='mock' || !response.value || !selected.value || scenario.value || viewedSnapshot.value)return
    snapshots.value.unshift({id:uid(),title:`${selected.value.cohort}级 · ${candidate.value?.label || '当前方案'}`,createdAt:new Date().toISOString(),curriculum:{...selected.value},response:JSON.parse(JSON.stringify(response.value)),mode:mode.value})
    snapshots.value=snapshots.value.slice(0,20);notice.value='已保存本机查看快照；这不是正式方案确认。'
  }
  function openSnapshot(s:Snapshot) {
    if(mode.value!=='mock' || s.mode!==mode.value || !sameCurriculum(s.curriculum,selected.value)){notice.value='该快照属于其他模式或培养方案。请先切换到匹配的方案，再查看。';return}
    clear();response.value=JSON.parse(JSON.stringify(s.response));viewedSnapshot.value=s.id;notice.value='正在只读查看历史快照，未修改后端活跃方案。'
  }
  async function newChat() {
    if(pending.value || loading.value)return
    clear()
    sessionStorage.removeItem(sessionKey)
    sessionStorage.removeItem(savedPlanKey)
    if (mode.value==='api' && selected.value && syncIdentity()) {
      const curriculum = selected.value
      const ticket = generation
      loading.value = true
      try {
        const reference = await getSession()
        const session = await readSession(reference.session_id,curriculum)
        if (ticket!==generation || !syncIdentity()) return
        sessionId = session.session_id
        sessionStorage.setItem(sessionKey,JSON.stringify({id:sessionId,curriculum}))
        applySession(session)
        notice.value='已开始新会话，已读取当前学生的记忆。'
      } catch(e) {
        if (ticket===generation) error.value=e instanceof Error ? e.message : '无法创建会话'
      } finally {
        if (ticket===generation) loading.value=false
      }
      return
    }
    notice.value='已开始新会话。确认过的本机演示偏好仍可在记忆卡中查看。'}
  async function refreshWorkspaceState() {
    const id=sessionId, curriculum=selected.value, ticket=generation
    if (!id || !curriculum || !syncIdentity()) return
    try {
      const session=await readSession(id,curriculum)
      if(ticket===generation && syncIdentity()) applySession(session)
    } catch(e) {
      if(ticket===generation) error.value=e instanceof Error ? e.message : '会话刷新失败'
    }
  }
  const getSessionId=()=>sessionId
  return {sessions,currentSessionId,openSession,refreshSessions,stage,streamingText,refreshWorkspaceState,getSessionId,needsDevToken,connectWithToken,syncIdentity,board,audit,auditBoard,revision,canConfirm,currentVersion,historical,memories,authorization,authorizationType,mode,curricula,selected,messages,response,scenario,pending,loading,error,notice,preferences,snapshots,activeCandidate,viewedSnapshot,shown,candidates,candidate,rules,select,setMode,send,confirmPreference,removePreference,saveSnapshot,openSnapshot,newChat}
}
