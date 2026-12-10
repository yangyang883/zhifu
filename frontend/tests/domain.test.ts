import { describe, expect, it } from 'vitest'
import {
  acceptsResponse,
  candidateCanBeUsedForCurrentState,
  candidateStatus,
  isCandidateCurrent,
  safeExternalUrl,
  sameCurriculum,
} from '../src/domain'
import { curricula, makeResponse } from '../src/mocks/chat'

describe('curriculum and result isolation', () => {
  const c = curricula[0]!

  it('checks all five curriculum fields', () => {
    for (const k of ['major_code', 'program_track', 'curriculum_id', 'curriculum_version']) {
      expect(sameCurriculum(c, { ...c, [k]: 'different' })).toBe(false)
    }
    expect(sameCurriculum(c, curricula[1])).toBe(false)
  })

  it('rejects stale turns', () => {
    expect(acceptsResponse(makeResponse(c, '', 1), c, 1, 2)).toBe(false)
  })

  it('accepts matching fixtures and rejects nested mismatch', () => {
    const r = makeResponse(c, '', 1)
    expect(acceptsResponse(r, c, 1, 1)).toBe(true)
    r.planning!.curriculum = curricula[1]!
    expect(acceptsResponse(r, c, 1, 1)).toBe(false)
  })

  it('does not treat unknown as passed', () => {
    expect(candidateStatus(makeResponse(c, '', 1).planning!.plan_candidates![0]!)).toBe('待核实')
  })

  it('marks simulations separately', () => {
    expect(makeResponse(c, '假设延后机器学习', 1).planning!.scenario_diff).toBeTruthy()
  })

  it('blocks executable source links', () => {
    expect(safeExternalUrl('javascript:alert(1)')).toBeNull()
    expect(safeExternalUrl('https://example.org')).toBe('https://example.org/')
  })

  it('considers a candidate current only when both known versions match', () => {
    expect(isCandidateCurrent(4, 4)).toBe(true)
    expect(isCandidateCurrent(3, 4)).toBe(false)
    expect(isCandidateCurrent(null, 4)).toBe(false)
    expect(isCandidateCurrent(4, null)).toBe(false)
  })

  it('allows use only for a current, verified, non-simulated candidate', () => {
    const fixture = makeResponse(c, '', 1).planning!.plan_candidates![0]!
    const clean = { ...fixture, valid: true, has_unknown: false, hard_issues: [], is_simulated: false }
    expect(candidateCanBeUsedForCurrentState(clean, false, 2, 2)).toBe(true)
    expect(candidateCanBeUsedForCurrentState(clean, false, 1, 2)).toBe(false)
    expect(candidateCanBeUsedForCurrentState({ ...clean, has_unknown: true }, false, 2, 2)).toBe(false)
    expect(candidateCanBeUsedForCurrentState({ ...clean, is_simulated: true }, false, 2, 2)).toBe(false)
    expect(candidateCanBeUsedForCurrentState(clean, true, 2, 2)).toBe(false)
    expect(candidateCanBeUsedForCurrentState({ ...clean, valid: false }, false, 2, 2)).toBe(false)
  })
})
