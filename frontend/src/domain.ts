import type { CurriculumKey, ChatTurnResponse, PlanCandidatePayload } from './types/contracts'
export type Mode = 'mock' | 'api'
type CatalogCourse={code:string;name:string;credits:number|null;category?:string;reference?:string}
export type RouteSuggestion={goal:string;current_stage:string;gaps:string[];limitations:string;advisory_risks:string[];stages:{
  title:string;semester?:string;objective:string;courses:CatalogCourse[];skills:string[];practice:string;
  deferred:{course:CatalogCourse;needed:string[]}[]
}[]}
export type CreditProgressModule={name:string;category:string;required:number|null;earned:number;in_progress:number;remaining:number|null;status:string;nested?:boolean;mapped_courses?:number;course_codes?:string[]}
export type CreditProgressReport={
  completeness?:string
  course_required:number|null
  earned:number
  in_progress:number
  remaining:number|null
  practice_required:number|null
  graduation_required:number|null
  summary?:string
  notes?:string[]
  modules:CreditProgressModule[]
}
export type TurnCards={
  metrics?:{calls:number;measured:number;tokens:number;with_tokens:number;model_ms:number}
  recommendationTrace?:{
    build:string;protocol:string;pid:number;task:string;decision?:string;decisionBasis?:string;decisionError?:string;operation?:string;required:boolean
    repaired:boolean;attempted:boolean;executed:boolean;status:string;requested?:number|null
    candidates:number;returned:number;publication:string;reason:string;userCount?:number|null
    deliverable?:string|null
    matching?:{
      goalSource?:string
      extraction?:{mode?:string;before?:number;call:string;json:string;schema:string;stage:string;error?:string;raw:number;valid:number
        normalized:number;layered:number;entered:number;compat:boolean;goalProvided?:boolean}
      goal?:string|null;strategy:string;program:number;shared:number;catalog:number;eligible:number
      missingEvidence:number;excludedShared:number;searched:number;recalled?:number;scored?:number
      snapshot?:number;removed?:number;outsideShortlist?:number;trimmed?:number|null
      noLink?:number;excludedPassed?:number;excludedCurrent?:number;rejectedObjectives?:number
      layers?:{direct:number;synonym:number;capability:number;domain:number}
      unmatched?:string[];unmatchedDomains?:string[]
      objectives?:{skill:string;terms:string[];capabilities:string[];domains:string[];synonyms:string[]
        weight:string;mastery:string;severity:string;gap:string;foundation:string}[]
    }
  }
  memoryChanges?:string[]
  basis?:{candidates?:{id:string;goal_hits:string[];gap_hits?:string[];unknown:number;unmet:string[];distance:number|null}[];target?:number;source:string;bounds:{min_credits?:number;max_credits?:number};personal_gaps:string[]}
  goal_courses?:string[]
  answer:string;tools:string[];sources:{id:number;file:string;page:number}[]
  planCourses?:CatalogCourse[]
  saved_pathway?:{goal:string;version:number;stages:{text:string;completed:boolean}[]}
  academic_pathway?:RouteSuggestion
  recommend_courses?:{previous_request?:string|null;operation?:string;sequence_conflict?:boolean;
    coverage_info?:{status?:string;imported?:number;verified?:number;cohort_shared?:number;cohort_electives?:number;coverage?:string};
    recommendations:{course:CatalogCourse;priority?:number;previous_priority?:number|null;skill?:string|null;
    career_score?:number|null;score?:number|null;match_basis?:{source?:string;term?:string;weight?:string;level?:string;factor?:number;applicability?:string;credit_reason?:string};
    gap?:'build'|'extend'|'explore'|null;foundation?:'ready'|'prepare'|'unknown';reason:string;caution?:string;prerequisite_status:string}[];limitations:string}
  credit_audit?:{
    record_status?:string
    rule_issues:{rule_id:string;status:string;message:string;course_codes?:string[];unknown_reason?:string|null}[]
    progress?:CreditProgressReport|null
  }
  academic_risk?:{record_status?:string;summary?:{checked_rules:number;satisfied:number;shortfall:number;insufficient_evidence:number};rules:{rule_id:string;assessment:string;message:string}[];limitations:string}
}
export type Message = {cards?:TurnCards; openSheet?:boolean;sheetStatus?:import("./api/client").PersonalStatus;replaced?:boolean; draft?:import("./api/client").CourseDraftRow[]; id: string; role: 'user' | 'assistant'; text: string; requestId?: string; source?: string; status?: ChatTurnResponse["status"]; plan?: ChatTurnResponse["plan"]; issues?: ChatTurnResponse["issues"]; planning?: ChatTurnResponse["planning"] }
export type LocalPreference = { id: string; content: string; scope: 'long_term' | 'current_plan'; status: 'pending' | 'confirmed' }
export type Snapshot = { id: string; title: string; createdAt: string; curriculum: CurriculumKey; response: ChatTurnResponse; mode: Mode }
export const keyOf = (c: CurriculumKey | null | undefined) => c ? JSON.stringify([c.cohort,c.major_code,c.program_track,c.curriculum_id,c.curriculum_version]) : ''
export function sameCurriculum(a: CurriculumKey | null | undefined,b: CurriculumKey | null | undefined) { return !!a && !!b && keyOf(a) === keyOf(b) }
export function acceptsResponse(response: ChatTurnResponse, selected: CurriculumKey, requestGeneration: number, currentGeneration: number) {
  if (requestGeneration !== currentGeneration) return false
  if (response.status === 'clarify' || response.status === 'error') return response.curriculum === null
  if (!sameCurriculum(response.curriculum, selected)) return false
  const planning = response.planning
  if (planning) {
    if (planning.request_id !== response.request_id || planning.student_id !== response.student_id ||
        typeof planning.is_simulated !== 'boolean' || !Object.hasOwn(planLabel, planning.planning_status)) return false
    const candidates = planning.plan_candidates ?? []
    if (!Array.isArray(candidates) || candidates.some(candidate =>
      !candidate?.candidate_id || !Number.isFinite(candidate.total_credits) ||
      typeof candidate.valid !== 'boolean' || typeof candidate.has_unknown !== 'boolean' ||
      typeof candidate.is_simulated !== 'boolean' || !Array.isArray(candidate.course_codes) ||
      !Array.isArray(candidate.hard_issues) || candidate.hard_issues.some(issue => !issue))) return false
  }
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
export const coverageLabel = { VERIFIED:'已核验', PARTIAL:'部分核验', PENDING:'待核验' }
export const planLabel = { OK:'候选已生成', INSUFFICIENT_CANDIDATES:'候选不足', UNSAT:'当前条件无解', UNKNOWN:'数据不足，待核实', INVALID:'输入条件无效' }
export function memoryContentLabel(content:string) {
  try {
    const memory = JSON.parse(content)
    const credits = memory?.params?.value
    if (memory?.key === 'target_credits' && typeof credits === 'number' && credits > 0 && credits <= 40) {
      return `每学期希望修读约 ${credits} 学分`
    }
  } catch { /* Older entries can be plain text. */ }
  return content
}
export function safeExternalUrl(value?: string | null) {
  try { const u=new URL(value || ''); return ['https:','http:'].includes(u.protocol) ? u.href : null } catch { return null }
}

export function splitAnswer(text: string) {
  const sections = text.replace(/\r\n/g, '\n').trimEnd().split(/\r?\n\r?\n/)
  const sources = sections.at(-1)?.match(/^官方来源\r?\n([\s\S]+)$/)?.[1].split(/\r?\n/) ?? []
  if (sources.length && sources.every(line => /^\[\d+\] .+ · 第 \d+ 页$/.test(line))) sections.pop()
  else sources.length = 0

  function take(label: string) {
    const last = sections.at(-1)
    const prefix = label + '\n'
    if (!last?.startsWith(prefix)) return []
    sections.pop()
    return last.slice(prefix.length).split(/\r?\n/)
  }
  function courseRows(label: string) {
    return take(label).flatMap(line => {
      const match = line.match(/^(.+)（([A-Za-z0-9_-]+)）(?: · (.+))?$/)
      return match ? [{title: match[1] + '（' + match[2] + '）', details: match[3] || ''}] : []
    })
  }
  const tools = take('工具调用')
  const planCourses = courseRows('规划课程')
  const courses = courseRows('相关课程')
  const remaining = sections.join('\n\n')
  const details = remaining.match(/(?:^|\n\n)### 规划求解说明\r?\n([\s\S]*?)(?:\r?\n<!-- \/planning-details -->|$)/)
  const body = details ? remaining.replace(details[0], '').trim() : remaining
  return {body, sources, courses, planCourses, tools, calculation: details?.[1] || ''}
}

export function eligibleCandidate(candidate: PlanCandidatePayload) {
  const checks = candidate.hard_issues ?? []
  return candidate.valid && !candidate.is_simulated && !candidate.has_unknown &&
    checks.every(issue => issue.status === 'PASS') &&
    ['COURSE_EXISTS', 'ALREADY_COMPLETED', 'PREREQUISITE_MET', 'TIME_CONFLICT']
      .every(code => checks.some(issue => issue.code === code))
}
