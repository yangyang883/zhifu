import type { ChatTurnRequest, ChatTurnResponse, CurriculumKey } from '../types/contracts'
const base=(import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/,'')
export class ApiError extends Error { constructor(message:string,public requestId='',public code='NETWORK_ERROR') {super(message)} }
async function request(path:string,init:RequestInit={}) {
  const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),20000)
  try {
    const token=sessionStorage.getItem('pathpilot-dev-token')
    const auth=token ? {Authorization:'Bearer '+token} : undefined
    const r=await fetch(base+path,{...init,signal:controller.signal,headers:{'Content-Type':'application/json',...auth,...init.headers}})
    const body=await r.json().catch(()=>{throw new ApiError('服务返回了无法读取的内容。')})
    if (!r.ok) throw new ApiError(typeof body.message==='string'?body.message:'请求未成功，请稍后重试。',body.request_id || '',body.error?.code || `HTTP_${r.status}`)
    return body
  } catch(e) {if(e instanceof ApiError)throw e;throw new ApiError(e instanceof Error && e.name==='AbortError'?'请求超时，请稍后重试。':'无法连接后端，请检查服务是否已启动。')} finally {clearTimeout(timer)}
}
export async function getCurricula():Promise<CurriculumKey[]> {
  const rows=await request('/curricula')
  if (!Array.isArray(rows) || rows.some(c=>!c || ![2024,2025].includes(c.cohort) || ['major_code','program_track','curriculum_id','curriculum_version'].some(k=>typeof c[k]!=='string' || !c[k]))) throw new ApiError('培养方案目录格式与 RC4 契约不一致。')
  return rows
}
type Session = {session_id:string; state_version:number}

export async function getSession(id?:string):Promise<Session> {
  return id ? request('/sessions/'+encodeURIComponent(id)) : request('/sessions',{method:'POST'})
}

export async function chatTurn(payload:ChatTurnRequest, version=0):Promise<ChatTurnResponse> {
  const b=await request('/chat/turn',{method:'POST',headers:{'X-State-Version':String(version)},body:JSON.stringify(payload)})
  if (!b || typeof b.request_id!=='string' || typeof b.message!=='string' || !['mock','ok','clarify','error'].includes(b.status) || !['VERIFIED','PARTIAL','PENDING'].includes(b.coverage) || !('curriculum' in b)) throw new ApiError('回复格式与 RC4 契约不一致。')
  for(const k of ['plans','issues','state_delta','memory_candidates']) if(!Array.isArray(b[k]))throw new ApiError(`回复列表 ${k} 格式不正确。`)
  return b
}
