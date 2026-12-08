import { describe, expect, it } from 'vitest'
import { acceptsResponse, candidateStatus, mergeTurnResponse, safeExternalUrl, sameCurriculum } from '../src/domain'
import { curricula, makeResponse } from '../src/mocks/chat'
describe('curriculum and result isolation',()=>{
 const c=curricula[0]!
 it('checks all five curriculum fields',()=>{for(const k of ['major_code','program_track','curriculum_id','curriculum_version'])expect(sameCurriculum(c,{...c,[k]:'different'})).toBe(false);expect(sameCurriculum(c,curricula[1])).toBe(false)})
 it('rejects stale turns',()=>expect(acceptsResponse(makeResponse(c,'',1),c,1,2)).toBe(false))
 it('accepts matching fixtures and rejects nested mismatch',()=>{const r=makeResponse(c,'',1);expect(acceptsResponse(r,c,1,1)).toBe(true);r.planning!.curriculum=curricula[1]!;expect(acceptsResponse(r,c,1,1)).toBe(false)})
 it('does not treat unknown as passed',()=>expect(candidateStatus(makeResponse(c,'',1).planning!.plan_candidates![0]!)).toBe('待核实'))
 it('keeps the last successful result when the next turn needs clarification',()=>{
  const previous=makeResponse(c,'请规划下学期',1)
  const clarify={...previous,status:'clarify' as const,curriculum:null,planning:null,audit:null,intent:null,message:'请补充你希望执行的操作。',clarification:'请补充你希望执行的操作。'}
  const merged=mergeTurnResponse(previous,clarify)
  expect(merged.response).toBe(previous)
  expect(merged.latestTurn).toBe(clarify)
  expect(merged.stale).toBe(true)
 })
 it('replaces the old result after a new successful planning turn',()=>{
  const previous=makeResponse(c,'请规划下学期',1)
  const next=makeResponse(c,'改为16学分',2)
  const merged=mergeTurnResponse(previous,next)
  expect(merged.response).toBe(next)
  expect(merged.stale).toBe(false)
 })
 it('does not invent a previous result when the first turn needs clarification',()=>{
  const clarify={...makeResponse(c,'',1),status:'clarify' as const,curriculum:null,planning:null,audit:null,intent:null}
  const merged=mergeTurnResponse(null,clarify)
  expect(merged.response).toBeNull()
  expect(merged.stale).toBe(false)
 })
 it('marks simulations separately',()=>expect(makeResponse(c,'假设延后机器学习',1).planning!.scenario_diff).toBeTruthy())
 it('blocks executable source links',()=>{expect(safeExternalUrl('javascript:alert(1)')).toBeNull();expect(safeExternalUrl('https://example.org')).toBe('https://example.org/')})
})
