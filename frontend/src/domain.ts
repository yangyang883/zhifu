import type { CurriculumKey, ChatTurnResponse, PlanCandidatePayload } from './types/contracts'

export type Mode = 'mock' | 'api'
export type Message = { id: string; role: 'user' | 'assistant'; text: string; requestId?: string; source?: string }
export type LocalPreference = { id: string; content: string; scope: 'long_term' | 'current_plan'; status: 'pending' | 'confirmed' }
export type Snapshot = {
  id: string
  title: string
  createdAt: string
  curriculum: CurriculumKey
  response: ChatTurnResponse
  mode: Mode
  stateVersion?: number | null
}
export const keyOf = (c: CurriculumKey | null | undefined) => c ? JSON.stringify([c.cohort,c.major_code,c.program_track,c.curriculum_id,c.curriculum_version]) : ''
export function sameCurriculum(a: CurriculumKey | null | undefined,b: CurriculumKey | null | undefined) { return !!a && !!b && keyOf(a) === keyOf(b) }
export function acceptsResponse(response: ChatTurnResponse, selected: CurriculumKey, requestGeneration: number, currentGeneration: number) {
  if (requestGeneration !== currentGeneration) return false
  if (response.status === 'clarify' || response.status === 'error') return response.curriculum === null
  if (!sameCurriculum(response.curriculum, selected)) return false
  return [response.audit?.curriculum,response.planning?.curriculum,response.profile?.curriculum,response.plan?.curriculum,
    ...(response.memory_candidates || []).map(m=>m.curriculum),...(response.issues || []).map(i=>i.curriculum),
    ...(response.audit?.rule_issues || []).map(i=>i.curriculum),...(response.planning?.plan_candidates || []).flatMap(c=>(c.hard_issues || []).map(i=>i.curriculum))]
    .every(c=>!c || sameCurriculum(c,selected))
}
export function candidateStatus(c: PlanCandidatePayload) {
  if (!c.valid || c.hard_issues?.some(i=>i.status==='FAIL')) return '不可用'
  if (c.has_unknown || c.hard_issues?.some(i=>i.status==='UNKNOWN')) return '待核实'
  if (c.is_simulated) return '演示候选'
  return '规则检查通过'
}

/** A candidate is current only when both versions are known and identical. */
export function isCandidateCurrent(responseStateVersion: number | null | undefined, currentStateVersion: number | null | undefined) {
  return Number.isInteger(responseStateVersion) &&
    Number.isInteger(currentStateVersion) &&
    responseStateVersion === currentStateVersion
}

/**
 * This is a display/action guard, not a formal confirmation implementation.
 * A candidate with UNKNOWN, FAIL, simulated provenance, or a stale state version
 * must not be treated as a currently usable candidate.
 */
export function candidateCanBeUsedForCurrentState(
  candidate: PlanCandidatePayload,
  planningIsSimulated: boolean,
  responseStateVersion: number | null | undefined,
  currentStateVersion: number | null | undefined,
) {
  return isCandidateCurrent(responseStateVersion, currentStateVersion) &&
    candidate.valid === true &&
    candidate.has_unknown !== true &&
    candidate.is_simulated !== true &&
    planningIsSimulated !== true &&
    !(candidate.hard_issues || []).some(issue => issue.status !== 'PASS')
}

export const coverageLabel = { VERIFIED:'已核验', PARTIAL:'部分核验', PENDING:'待核验' }
export const planLabel = { OK:'候选已生成', INSUFFICIENT_CANDIDATES:'候选不足', UNSAT:'当前条件无解', UNKNOWN:'数据不足，待核实', INVALID:'输入条件无效' }
export function safeExternalUrl(value?: string | null) {
  try { const u=new URL(value || ''); return ['https:','http:'].includes(u.protocol) ? u.href : null } catch { return null }
}
