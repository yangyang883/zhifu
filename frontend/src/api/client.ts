import { sameCurriculum } from '../domain'
import type { ChatTurnRequest, ChatTurnResponse, CurriculumKey, Memory, CreditAuditResult, PlanCandidatePayload } from '../types/contracts'
const base=(import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/,'')
export class ApiError extends Error { constructor(message:string,public requestId='',public code='NETWORK_ERROR') {super(message)} }
type Progress = (stage:string, text:string)=>void

async function readTurnStream(response:Response, progress:Progress) {
  if (!response.body) throw new ApiError('没有收到回复内容。')
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer='', stage='', text=''
  try {
    while(true){
      const {value,done}=await reader.read()
      if(done)break
      buffer+=value
      const lines=buffer.split('\n')
      buffer=lines.pop() || ''
      for(const line of lines){
        const event=JSON.parse(line)
        if(event.failure) throw new ApiError(event.failure.message,event.failure.request_id,event.failure.error?.code)
        if(event.result)return {...event.result,cards:event.cards?.request===event.result.request_id?event.cards:undefined,courseDraft:event.course_draft,sheetStatus:event.sheet_status}
        if(event.stage)stage=event.stage
        if(event.text)text+=event.text
        progress(stage,text)
        if(event.text && !document.hidden && !window.matchMedia('(prefers-reduced-motion: reduce)').matches){
          await new Promise<void>(resolve=>{
            const timer=window.setTimeout(resolve,60)
            requestAnimationFrame(()=>{window.clearTimeout(timer);resolve()})
          })
        }
      }
    }
    throw new ApiError('回复中断，请刷新会话核对操作状态。')
  } finally {reader.releaseLock()}
}

async function request(path:string,init:RequestInit={},progress?:Progress) {
  const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),120000)
  try {
    const token=sessionStorage.getItem('pathpilot-dev-token')
    const workspace=sessionStorage.getItem("local-workspace")
    const auth=token ? {Authorization:'Bearer '+token} : undefined
    const r=await fetch(base+path,{...init,signal:controller.signal,headers:{'Content-Type':'application/json','X-PathPilot-Request':'student-app',...(workspace?{'X-Local-Workspace':workspace}:{}),...auth,...init.headers}})
    if(progress && r.ok && r.headers.get('content-type')?.startsWith('application/x-ndjson')){
      return await readTurnStream(r,progress)
    }
    const body=await r.json().catch(()=>null)
    if (r.status===401) throw new ApiError('请输入后端启动时设置的开发访问令牌。','','DEV_AUTH_REQUIRED')
    if (r.status===404) throw new ApiError('后端没有此接口。请确认 8000 端口启动的是 backend.app.business_http:app。','','API_ENTRYPOINT')
    if (!body && (r.status===502 || r.status===504)) {
      throw new ApiError(r.status===504 ? '网关等待后端超时。可刷新查看会话状态。' : '网关暂时无法连接业务后端。', '', `HTTP_${r.status}`)
    }
    if (!body) throw new ApiError('无法读取业务后端响应。请检查 Uvicorn 是否运行，以及 /api 代理地址。','','NETWORK_ERROR')
    if (!r.ok) throw new ApiError(typeof body.message==='string'?body.message:typeof body.detail==='string'?body.detail:'请求未成功，请稍后重试。',body.request_id || '',body.error?.code || `HTTP_${r.status}`)
    return body
  } catch(e) {if(e instanceof ApiError)throw e;throw new ApiError(e instanceof Error && e.name==='AbortError'?'请求超时，请稍后重试。':'无法连接后端，请检查服务是否已启动。')} finally {clearTimeout(timer)}
}
export type LocalOption={
  workspace:string;name:string;key:CurriculumKey
  major_name?:string;track_name?:string|null;version?:string
  coverage?:'VERIFIED'|'PARTIAL'|'PENDING';official_verified?:boolean
}
export function localOptions():Promise<LocalOption[]>{return request('/local-workspaces')}

// 只读方案目录：与 /curricula（当前学生绑定）分离， browsing 不改变作用域。
export type CatalogDirectoryEntry={
  key:CurriculumKey;cohort:number;name:string|null;track_name:string|null;version:string
  enlisted:boolean;staged:boolean;activated:boolean;official_verified:boolean
  coverage:'VERIFIED'|'PARTIAL'|'PENDING';full_coverage:boolean;source_file:string|null
}
export function catalogDirectory():Promise<CatalogDirectoryEntry[]>{return request('/catalog/directory')}

export async function getCurricula():Promise<CurriculumKey[]> {
  const rows=await request('/curricula')
  if (!Array.isArray(rows) || rows.some(c=>!c || ![2024,2025].includes(c.cohort) || ['major_code','program_track','curriculum_id','curriculum_version'].some(k=>typeof c[k]!=='string' || !c[k]))) throw new ApiError('培养方案目录格式与 RC4 契约不一致。')
  return rows
}
type Session = { session_id:string; state_version:number }
export type SessionSummary = {session_id:string;title:string;updated_at:string;message_count:number}
export function listSessions():Promise<SessionSummary[]> { return request('/sessions') }
export type SessionState = Session & {
  messages?: import('../domain').Message[]
  curriculum: CurriculumKey
  revision: number
  result: { turn:number; state_version:number; response:ChatTurnResponse } | null
  memories: Memory[]
  memory_authorization?: {action:'CONFIRM_MEMORY'|'DELETE_MEMORY';target_id:string;token:string} | null
}

export async function getSession(id?:string):Promise<Session> {
  const body = id ? await request('/sessions/'+encodeURIComponent(id)) : await request('/sessions',{method:'POST'})
  if (!body || typeof body.session_id !== 'string' || !body.session_id ||
      (id && body.session_id !== id) || !Number.isSafeInteger(body.state_version) || body.state_version < 0) {
    throw new ApiError('会话格式与后端契约不一致。')
  }
  return body
}

export async function readSession(id:string, curriculum:CurriculumKey):Promise<SessionState> {
  const session = await getSession(id) as SessionState
  if (!sameCurriculum(session.curriculum,curriculum) || !Array.isArray(session.memories) ||
      (session.memory_authorization && (!['CONFIRM_MEMORY','DELETE_MEMORY'].includes(session.memory_authorization.action) ||
        !/^[a-f0-9]{32}$/.test(session.memory_authorization.token) ||
        !session.memories.some(memory=>memory.memory_id===session.memory_authorization?.target_id))) ||
      !Number.isSafeInteger(session.revision) || session.revision < 0 ||
      (session.result && (!Number.isSafeInteger(session.result.turn) ||
        !Number.isSafeInteger(session.result.state_version) || session.result.response?.session_id !== id))) {
    throw new ApiError('会话状态与当前培养方案不匹配。')
  }
  return session
}

export async function chatTurn(payload:ChatTurnRequest, version=0, switchAuthorized=false, progress?:Progress, openSheet=false):Promise<ChatTurnResponse> {
  const b=await request('/chat/turn',{method:'POST',headers:{...(openSheet?{'X-Open-Course-Sheet':'1'}:{}),'X-State-Version':String(version),Accept:progress?'application/x-ndjson':'application/json'},body:JSON.stringify(payload)},progress)
  if (!b || typeof b.request_id!=='string' || typeof b.message!=='string' || !['mock','ok','clarify','error'].includes(b.status) || !['VERIFIED','PARTIAL','PENDING'].includes(b.coverage) || !('curriculum' in b)) throw new ApiError('回复格式与 RC4 契约不一致。')
  if (b.source==='mock' || b.status==='mock') throw new ApiError(
    '后端正在使用演示模式。请将 PATHPILOT_AI_MODE 设为 qwen 并重启后端。',b.request_id,'BACKEND_MOCK')
  for(const k of ['plans','issues','state_delta','memory_candidates']) if(!Array.isArray(b[k]))throw new ApiError(`回复列表 ${k} 格式不正确。`)
  if (!['clarify','error'].includes(b.status) && ((b.session_id !== payload.session_id && !switchAuthorized) || !b.source)) {
    throw new ApiError('回复来源或会话不匹配。',b.request_id)
  }
  return b
}


export type CourseDraftRow={course:string;code:string;options:string[];status:PersonalStatus|'UNKNOWN';grade:number|null}
export function saveCourseBatch(curriculum:CurriculumKey,state_version:number,records:{code:string;status:PersonalStatus;grade?:number}[]):Promise<PersonalWorkspace>{
  return request('/personal-workspace/records',{method:'POST',body:JSON.stringify({curriculum,state_version,records})})
}
export type PersonalStatus = 'PASSED'|'FAILED'|'IN_PROGRESS'
export type PersonalDraft = {draft_id:string;version:number;title:string;candidate:PlanCandidatePayload}
export async function verifyWorkspace(option:LocalOption){
  const result:PersonalWorkspace=await request('/personal-workspace',{headers:{'X-Local-Workspace':option.workspace}})
  if(!sameCurriculum(result.curriculum,option.key) || !result.catalog.activated)
    throw new ApiError('所选档案与当前目录不一致，请刷新后重试。')
}
export type PersonalWorkspace = {
  major_name?:string
  workspaces?:LocalOption[]
  curriculum:CurriculumKey
  state_version:number
  memory?:{enabled:boolean;revision:number;items:{kind:string;value:string}[]}|null
  profile:{goal?:string;strengths?:string;difficulties?:string;study_note?:string}
  course_options?:{code:string;name:string;credits?:number|null;category?:string;group?:string;attribute?:string}[]
  records:{code:string;name:string|null;credits:number|null;status:PersonalStatus;grade?:number|null;source_type:'VERIFIED'|'USER_DECLARED'}[]
  confirmed_preferences:{memory_id:string;content:string}[]
  catalog:{activated:boolean;coverage:string;file:string|null}
  diagnosis:{record_status?:'MISSING'|'PARTIAL'|'DECLARED_COMPLETE'|'NO_PASSES'|'VERIFIED_COMPLETE';credits:{PASSED:number;IN_PROGRESS:number};audit:CreditAuditResult|null;progress?:import('../domain').CreditProgressReport|null;mandatory_known:boolean;mandatory_missing:string[];unknown_credits:string[];limitations:string}
  pathways:{version:number;goal:string;stages:{text:string;completed:boolean}[]}[]
  drafts:PersonalDraft[]
  official:{plan_id:string;version:number;status:string}[]
}

export async function getPersonalWorkspace():Promise<PersonalWorkspace> {
  return request('/personal-workspace')
}
export async function editPersonalWorkspace(path:string, method:'PUT'|'POST'|'DELETE',
  body:Record<string,unknown>):Promise<PersonalWorkspace> {
  return request('/personal-workspace'+path,{method,body:JSON.stringify(body)})
}

export type CourseIntake = {
  curriculum:CurriculumKey; state_version:number; needed:boolean
  courses:{code:string;name:string;category?:string;group?:string}[]
}
export function readCourseIntake():Promise<CourseIntake>{
  return request('/personal-workspace/intake')
}
export function finishCourseIntake(data:CourseIntake, codes:string[]):Promise<{count:number;state_version:number}>{
  return request('/personal-workspace/intake',{method:'POST',body:JSON.stringify({
    curriculum:data.curriculum,state_version:data.state_version,passed_codes:codes
  })})
}

export type StudentAccountPayload = {
  id: string
  username: string
  display_name: string
  curriculum_id: string
  is_new?: boolean
}

export function studentSignIn(payload: { username: string; password: string; display_name?: string; curriculum_id?: string }): Promise<StudentAccountPayload> {
  return request('/student/signin', { method: 'POST', body: JSON.stringify(payload) })
}

export function studentLogout(): Promise<{ ok: boolean }> {
  return request('/student/logout', { method: 'POST', body: '{}' })
}

export function selectStudentCurriculum(curriculum_id: string): Promise<StudentAccountPayload> {
  return request('/student/curriculum', { method: 'PUT', body: JSON.stringify({ curriculum_id }) })
}

export type OcrDraftRow = {
  name: string
  recognized_code: string
  code: string
  status: PersonalStatus | 'UNKNOWN'
  grade: number | null
  options: string[]
  matched: boolean
  selected: boolean
  warning: string
}

export type OcrRecognizeResponse = {
  curriculum: CurriculumKey
  state_version: number
  document_type: 'timetable' | 'transcript' | 'unknown'
  rows: OcrDraftRow[]
  notice: string
}

export async function recognizeTimetable(file: File): Promise<OcrRecognizeResponse> {
  const token = sessionStorage.getItem('pathpilot-dev-token')
  const workspace = sessionStorage.getItem('local-workspace')
  const headers: Record<string, string> = {
    'X-PathPilot-Request': 'student-app',
    'Content-Type': file.type || 'application/octet-stream',
  }
  if (workspace) headers['X-Local-Workspace'] = workspace
  if (token) headers['Authorization'] = 'Bearer ' + token
  const res = await fetch(base + '/student/recognize', {
    method: 'POST',
    headers,
    body: await file.arrayBuffer(),
  })
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    throw new ApiError(
      typeof body?.detail === 'string' ? body.detail : typeof body?.message === 'string' ? body.message : '图片识别未成功，请重试或手动录入。',
      body?.request_id || '',
      `HTTP_${res.status}`,
    )
  }
  return body
}
