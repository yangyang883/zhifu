import { describe, expect, it } from 'vitest'
import { acceptsResponse, candidateStatus, eligibleCandidate, safeExternalUrl, sameCurriculum, splitAnswer } from '../src/domain'
import type { PlanCandidatePayload } from '../src/types/contracts'
import { curricula, makeResponse } from '../src/mocks/chat'
describe('curriculum and result isolation',()=>{
 const c=curricula[0]!
 it('checks all five curriculum fields',()=>{for(const k of ['major_code','program_track','curriculum_id','curriculum_version'])expect(sameCurriculum(c,{...c,[k]:'different'})).toBe(false);expect(sameCurriculum(c,curricula[1])).toBe(false)})
 it('rejects stale turns',()=>expect(acceptsResponse(makeResponse(c,'',1,true),c,1,2)).toBe(false))
 it('accepts matching fixtures and rejects nested mismatch',()=>{const r=makeResponse(c,'',1,true);expect(acceptsResponse(r,c,1,1)).toBe(true);r.planning!.curriculum=curricula[1]!;expect(acceptsResponse(r,c,1,1)).toBe(false)})
 it('does not treat unknown as passed',()=>expect(candidateStatus(makeResponse(c,'',1,true).planning!.plan_candidates![0]!)).toBe('待核实'))
 it('marks simulations separately',()=>expect(makeResponse(c,'假设延后机器学习',1,true).planning!.scenario_diff).toBeTruthy())
 it('blocks executable source links',()=>{expect(safeExternalUrl('javascript:alert(1)')).toBeNull();expect(safeExternalUrl('https://example.org')).toBe('https://example.org/')})
})

describe('open workspace safeguards', () => {
  it('keeps course facts and PDF locations from the server appendix', () => {
    const response = splitAnswer('## 建议\n\n看看 [[1]] 对应的课。\n\n相关课程\n数据库（DB101） · 3 学分\n\n官方来源\n[1] 培养方案.pdf · 第 12 页')
    expect(response.body).toBe('## 建议\n\n看看 [[1]] 对应的课。')
    expect(response.courses).toEqual([{title: '数据库（DB101）', details: '3 学分'}])
    expect(response.sources).toEqual(['[1] 培养方案.pdf · 第 12 页'])
  })

  it('renders incomplete evidence as prose instead of inventing official sources', () => {
    const text = '课程信息有限。\n\n官方来源\n未知页码'
    expect(splitAnswer(text)).toEqual({body: text, courses: [], sources: [], planCourses: [], tools: [], calculation: ''})
  })

  it('keeps calculation details and verified course labels outside the answer', () => {
    const result = splitAnswer('建议先修数据库。\n\n### 规划求解说明\n规则 ID：hard-course-exists\n\n候选对象 123\n<!-- /planning-details -->\n\n规划课程\n数据库（DB101） · 3 学分\n\n工具调用\nplan_semester: ok')
    expect(result.body).toBe('建议先修数据库。')
    expect(result.calculation).toContain('候选对象 123')
    expect(result.planCourses).toEqual([{title: '数据库（DB101）', details: '3 学分'}])
    expect(result.tools).toEqual(['plan_semester: ok'])
  })

  it('requires all formal hard checks and rejects UNKNOWN and simulations', () => {
    const candidate = {
      valid: true, has_unknown: false, is_simulated: false,
      hard_issues: ['COURSE_EXISTS','ALREADY_COMPLETED','PREREQUISITE_MET','TIME_CONFLICT']
        .map(code => ({code, status: 'PASS'})),
    } as PlanCandidatePayload
    expect(eligibleCandidate(candidate)).toBe(true)
    expect(eligibleCandidate({...candidate, has_unknown:true})).toBe(false)
    expect(eligibleCandidate({...candidate, is_simulated:true})).toBe(false)
    expect(eligibleCandidate({...candidate, hard_issues:candidate.hard_issues?.slice(1)})).toBe(false)
  })
})
