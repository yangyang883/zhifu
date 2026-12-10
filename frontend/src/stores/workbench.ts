import { computed, ref, watch } from 'vue'
import type { ChatTurnResponse, CurriculumKey } from '../types/contracts'
import {
  acceptsResponse,
  candidateCanBeUsedForCurrentState,
  candidateStatus,
  isCandidateCurrent,
  sameCurriculum,
  type LocalPreference,
  type Message,
  type Mode,
  type Snapshot,
} from '../domain'
import { curricula as demoCurricula, makeResponse } from '../mocks/chat'
import { ApiError, chatTurn, getCurricula, getSession } from '../api/client'

const API_WORKSPACE_KEY = 'pathpilot-api-workspace-v2'

type PersistedApiWorkspace = {
  version: 1
  curriculum: CurriculumKey | null
  sessionId?: string
  messages: Message[]
  response: ChatTurnResponse | null
  currentStateVersion: number | null
  responseStateVersion: number | null
}

function isCurriculumKey(value: unknown): value is CurriculumKey {
  if (!value || typeof value !== 'object') return false
  const c = value as Partial<CurriculumKey>
  return (c.cohort === 2024 || c.cohort === 2025) &&
    typeof c.major_code === 'string' &&
    typeof c.program_track === 'string' &&
    typeof c.curriculum_id === 'string' &&
    typeof c.curriculum_version === 'string'
}

function isMessage(value: unknown): value is Message {
  if (!value || typeof value !== 'object') return false
  const m = value as Record<string, unknown>
  return typeof m.id === 'string' &&
    (m.role === 'user' || m.role === 'assistant') &&
    typeof m.text === 'string'
}

function readVersion(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : null
}

function readApiWorkspace(): PersistedApiWorkspace | null {
  try {
    const saved = localStorage.getItem(API_WORKSPACE_KEY)
    const value = JSON.parse(saved ?? localStorage.getItem('pathpilot-api-workspace-v1') ?? 'null') as Record<string, unknown> | null
    if (!value || value.version !== 1 || !Array.isArray(value.messages)) return null
    const rawResponse = value.response as Record<string, unknown> | null
    const response = rawResponse && typeof rawResponse.request_id === 'string'
      ? rawResponse as unknown as ChatTurnResponse
      : null
    return {
      version: 1,
      curriculum: isCurriculumKey(value.curriculum) ? value.curriculum : null,
      sessionId: typeof value.sessionId === 'string' ? value.sessionId : undefined,
      messages: value.messages.filter(isMessage).slice(-80),
      response,
      currentStateVersion: readVersion(value.currentStateVersion),
      responseStateVersion: saved ? readVersion(value.responseStateVersion) : null,
    }
  } catch {
    return null
  }
}

export function createWorkbench() {
  const restored = readApiWorkspace()
  const mode = ref<Mode>(restored || import.meta.env.VITE_API_MODE !== 'mock' ? 'api' : 'mock')
  const curricula = ref<CurriculumKey[]>(mode.value === 'mock' ? [...demoCurricula] : [])
  const selected = ref<CurriculumKey | null>(restored?.curriculum || curricula.value[0] || null)
  const messages = ref<Message[]>(restored?.messages || [])
  const response = ref<ChatTurnResponse | null>(
    restored ? restored.response : selected.value ? makeResponse(selected.value, '', 0) : null,
  )
  const scenario = ref<ChatTurnResponse | null>(null)
  const pending = ref(false), loading = ref(false), error = ref(''), notice = ref('')
  const preferences = ref<LocalPreference[]>([]), snapshots = ref<Snapshot[]>([]), activeCandidate = ref(0)
  const viewedSnapshot = ref<string | null>(null)
  const currentStateVersion = ref<number | null>(restored?.currentStateVersion ?? null)
  const responseStateVersion = ref<number | null>(restored?.responseStateVersion ?? null)
  const sessionValid = ref(false)
  let generation = 0, turn = 0
  let sessionId: string | undefined = restored?.sessionId
  const uid = () => crypto.randomUUID()

  try {
    const stored = JSON.parse(localStorage.getItem('pathpilot-ui-v1') || '{}')
    if (Array.isArray(stored.preferences)) preferences.value = stored.preferences.filter((x: LocalPreference) =>
      typeof x.id === 'string' && typeof x.content === 'string' &&
      ['long_term', 'current_plan'].includes(x.scope) && ['pending', 'confirmed'].includes(x.status))
    if (Array.isArray(stored.snapshots)) snapshots.value = stored.snapshots.filter((x: Snapshot) =>
      x.curriculum && x.response && typeof x.id === 'string').slice(0, 20)
  } catch {
    notice.value = '本机存储无法读取，已使用新的工作区。'
  }

  watch([preferences, snapshots], () => {
    try {
      localStorage.setItem('pathpilot-ui-v1', JSON.stringify({ preferences: preferences.value, snapshots: snapshots.value }))
    } catch {
      notice.value = '浏览器存储不可用，本次修改未保存到本机。'
    }
  }, { deep: true })

  function persistApiWorkspace() {
    if (mode.value !== 'api') return
    try {
      const payload: PersistedApiWorkspace = {
        version: 1,
        curriculum: selected.value ? { ...selected.value } : null,
        sessionId,
        messages: messages.value.slice(-80),
        response: response.value,
        currentStateVersion: currentStateVersion.value,
        responseStateVersion: responseStateVersion.value,
      }
      localStorage.setItem(API_WORKSPACE_KEY, JSON.stringify(payload))
    } catch {
      notice.value = '本机会话缓存不可用；刷新后可能无法恢复对话。'
    }
  }

  watch(
    [mode, selected, messages, response, currentStateVersion, responseStateVersion],
    persistApiWorkspace,
    { deep: true },
  )

  const shown = computed(() => scenario.value || response.value)
  const candidates = computed(() => shown.value?.planning?.plan_candidates || [])
  const candidate = computed(() => candidates.value[activeCandidate.value] || candidates.value[0])
  const candidateIsCurrent = computed(() => {
    if (!candidate.value) return false
    if (mode.value === 'mock') return true
    if (scenario.value || viewedSnapshot.value) return false
    return sessionValid.value && !pending.value && isCandidateCurrent(responseStateVersion.value, currentStateVersion.value)
  })
  const candidateCanBeUsed = computed(() => !!candidate.value &&
    mode.value === 'api' &&
    candidateIsCurrent.value &&
    candidateCanBeUsedForCurrentState(
      candidate.value,
      shown.value?.planning?.is_simulated === true,
      responseStateVersion.value,
      currentStateVersion.value,
    ))
  const candidateStatusLabel = computed(() => {
    if (!candidate.value) return ''
    if (viewedSnapshot.value) return `历史快照 · 只读（${candidateStatus(candidate.value)}）`
    if (scenario.value) return `只读情景 · ${candidateStatus(candidate.value)}`
    if (mode.value === 'api' && !candidateIsCurrent.value) return '上一轮候选 · 状态版本已变化或未核实'
    if (mode.value === 'api' && (shown.value?.planning?.is_simulated || candidate.value.is_simulated)) return '演示候选 · 仅供查看'
    return candidateStatus(candidate.value)
  })
  const candidateFreshnessMessage = computed(() =>
    `候选生成时状态版本：${responseStateVersion.value ?? '未知'}；当前会话状态版本：${currentStateVersion.value ?? '未知'}。版本未匹配或无法核实时，该候选仅供查看，不代表当前有效候选。`)
  const rules = computed(() => {
    const all = [
      ...(shown.value?.issues || []),
      ...(shown.value?.audit?.rule_issues || []),
      ...(shown.value?.planning?.errors || []),
      ...(candidate.value?.hard_issues || []),
    ]
    return [...new Map(all.map(r => [r.rule_id, r])).values()]
  })

  function clear() {
    generation++
    sessionId = undefined
    currentStateVersion.value = null
    responseStateVersion.value = null
    sessionValid.value = false
    pending.value = false
    loading.value = false
    messages.value = []
    response.value = null
    scenario.value = null
    activeCandidate.value = 0
    error.value = ''
    viewedSnapshot.value = null
    try {
      localStorage.removeItem(API_WORKSPACE_KEY)
      localStorage.removeItem('pathpilot-api-workspace-v1')
    } catch { /* optional cache */ }
  }

  function select(c: CurriculumKey | null) {
    clear()
    selected.value = c
    preferences.value = preferences.value.filter(p => p.scope === 'long_term')
    notice.value = '已切换培养方案。旧学分、候选方案和临时条件已清空；长期偏好保留供你确认使用。'
  }

  async function initializeApiWorkspace() {
    if (mode.value !== 'api') return
    const ticket = generation
    // A cached version is never proof of the current server state. Keep the
    // candidate view-only until the live session endpoint has been checked.
    currentStateVersion.value = null
    sessionValid.value = false
    loading.value = true
    error.value = ''
    try {
      const list = await getCurricula()
      if (ticket !== generation) return
      curricula.value = list

      if (selected.value) {
        const matching = list.find(c => sameCurriculum(c, selected.value))
        if (matching) {
          selected.value = matching
        } else {
          selected.value = null
          sessionId = undefined
          currentStateVersion.value = null
          responseStateVersion.value = null
          sessionValid.value = false
          messages.value = []
          response.value = null
          scenario.value = null
          notice.value = '已保存会话关联的培养方案不在当前后端目录中，旧结果已停止显示。请重新选择培养方案。'
        }
      }

      if (sessionId) {
        try {
          const session = await getSession(sessionId)
          if (ticket !== generation) return
          currentStateVersion.value = session.state_version
          sessionValid.value = true
        } catch (e) {
          if (ticket !== generation) return
          currentStateVersion.value = null
          sessionValid.value = false
          error.value = e instanceof Error ? e.message : '无法恢复后端会话状态'
        }
      } else {
        currentStateVersion.value = null
        sessionValid.value = false
      }
    } catch (e) {
      if (ticket === generation) error.value = e instanceof Error ? e.message : '无法载入培养方案目录'
    } finally {
      if (ticket === generation) loading.value = false
      persistApiWorkspace()
    }
  }

  async function setMode(value: Mode) {
    // onMounted calls setMode('api'); do not clear a restored API session.
    if (value === 'api' && mode.value === 'api') {
      await initializeApiWorkspace()
      return
    }
    clear()
    mode.value = value
    selected.value = null
    curricula.value = []
    notice.value = ''
    if (value === 'mock') {
      curricula.value = [...demoCurricula]
      selected.value = curricula.value[0] || null
      if (selected.value) response.value = makeResponse(selected.value, '', 0)
    } else {
      await initializeApiWorkspace()
    }
  }

  async function refreshSessionVersion(ticket: number) {
    if (!sessionId) {
      currentStateVersion.value = null
      sessionValid.value = false
      return null
    }
    const session = await getSession(sessionId)
    if (ticket !== generation) return null
    currentStateVersion.value = session.state_version
    sessionValid.value = true
    persistApiWorkspace()
    return session.state_version
  }

  async function send(text: string) {
    const value = text.trim()
    if (!value || pending.value) return
    if (!selected.value) {
      error.value = '请先选择年级、专业及培养方案。'
      return
    }

    const curriculum = { ...selected.value }
    const ticket = generation
    const local = mode.value === 'mock'
    pending.value = true
    error.value = ''
    notice.value = ''
    scenario.value = null
    viewedSnapshot.value = null
    messages.value.push({ id: uid(), role: 'user', text: value })

    try {
      let result: ChatTurnResponse
      let submittedVersion: number | null = null
      if (local) {
        await new Promise(resolve => setTimeout(resolve, 450))
        result = makeResponse(curriculum, value, ++turn)
        if (/记住|以后|长期|偏好/.test(value) && !/如果|假设/.test(value)) {
          if (ticket === generation) preferences.value.push({ id: uid(), content: value, scope: 'long_term', status: 'pending' })
          result.message = '已提取一条待确认偏好，请在“我的记忆”卡片中选择保存或取消。它只保存在本机演示区，不会写入正式后端。'
        }
      } else {
        const session = await getSession(sessionId)
        if (ticket !== generation) return
        sessionId = session.session_id
        currentStateVersion.value = session.state_version
        sessionValid.value = true
        persistApiWorkspace()
        submittedVersion = session.state_version
        result = await chatTurn({ message: value, curriculum, session_id: sessionId }, session.state_version)
      }

      if (ticket !== generation) return
      if (!acceptsResponse(result, curriculum, ticket, generation)) {
        throw new ApiError('返回结果与当前培养方案不一致，已阻止显示。', result.request_id, 'CURRICULUM_MISMATCH')
      }

      messages.value.push({
        id: uid(),
        role: 'assistant',
        text: result.clarification || result.message,
        requestId: result.request_id,
        source: result.source || 'mock',
      })

      // Clarification and application-level errors do not replace the last successful plan.
      if (result.status === 'error' || result.status === 'clarify') {
        if (!local && sessionId) {
          try {
            await refreshSessionVersion(ticket)
          } catch {
            if (ticket !== generation) return
            currentStateVersion.value = null
            sessionValid.value = false
          }
        }
        persistApiWorkspace()
        return
      }

      if (!local) {
        try {
          await refreshSessionVersion(ticket)
        } catch {
          if (ticket !== generation) return
          currentStateVersion.value = null
          sessionValid.value = false
          notice.value = '本轮回复已收到，但无法核验会话最新状态版本；候选仅供查看。'
        }
      }

      if (ticket !== generation) return
      if (result.planning?.scenario_diff) {
        scenario.value = result
      } else {
        const previousPlan = !local && !result.planning ? response.value?.planning : null
        response.value = previousPlan ? { ...result, planning: previousPlan } : result
        if (!previousPlan) {
          // D07 increments the version once per turn with applied deltas.
          const deltas = result.state_delta ?? []
          responseStateVersion.value = submittedVersion !== null &&
            deltas.every(delta => delta.operation !== 'CLARIFY' && delta.expected_version === submittedVersion)
            ? submittedVersion + Number(deltas.length > 0) : null
        }
      }
      activeCandidate.value = 0
      persistApiWorkspace()
    } catch (e) {
      if (ticket === generation) {
        error.value = e instanceof ApiError
          ? `${e.message}${e.requestId ? `（请求 ${e.requestId}）` : ''}`
          : e instanceof Error ? e.message : '请求失败'
        // A 409/502/504 never falls back to Mock. Re-read the session to determine
        // whether the previously displayed candidate has become stale.
        if (!local && sessionId) {
          try {
            await refreshSessionVersion(ticket)
          } catch {
            if (ticket !== generation) return
            currentStateVersion.value = null
            sessionValid.value = false
          }
        }
        persistApiWorkspace()
      }
    } finally {
      if (ticket === generation) pending.value = false
    }
  }

  function confirmPreference(id: string) {
    if (mode.value !== 'mock') return
    preferences.value = preferences.value.map(p => p.id === id ? { ...p, status: 'confirmed' } : p)
    notice.value = '演示偏好已保存在此浏览器，未提交到后端。'
  }

  function removePreference(id: string) {
    preferences.value = preferences.value.filter(p => p.id !== id)
    notice.value = '已从本机演示记忆中删除，不会再展示这条偏好。'
  }

  function saveSnapshot() {
    if (!response.value || !selected.value || scenario.value || viewedSnapshot.value) return
    snapshots.value.unshift({
      id: uid(),
      title: `${selected.value.cohort}级 · ${candidate.value?.label || '当前方案'}`,
      createdAt: new Date().toISOString(),
      curriculum: { ...selected.value },
      response: JSON.parse(JSON.stringify(response.value)),
      mode: mode.value,
      stateVersion: responseStateVersion.value,
    })
    snapshots.value = snapshots.value.slice(0, 20)
    notice.value = '已保存本机查看快照；这不是正式方案确认。'
  }

  function openSnapshot(s: Snapshot) {
    if (s.mode !== mode.value || !sameCurriculum(s.curriculum, selected.value)) {
      notice.value = '该快照属于其他模式或培养方案。请先切换到匹配的方案，再查看。'
      return
    }
    clear()
    response.value = JSON.parse(JSON.stringify(s.response))
    responseStateVersion.value = s.stateVersion ?? null
    viewedSnapshot.value = s.id
    notice.value = '正在只读查看历史快照，未修改后端活跃方案。'
  }

  function newChat() {
    clear()
    notice.value = '已开始新会话。确认过的本机演示偏好仍可在记忆卡中查看。'
  }

  return {
    mode, curricula, selected, messages, response, scenario, pending, loading, error, notice,
    preferences, snapshots, activeCandidate, viewedSnapshot, shown, candidates, candidate, rules,
    currentStateVersion, responseStateVersion, sessionValid,
    candidateIsCurrent, candidateCanBeUsed, candidateStatusLabel, candidateFreshnessMessage,
    select, setMode, send, confirmPreference, removePreference, saveSnapshot, openSnapshot, newChat,
  }
}
