import { computed, ref, watch } from 'vue'
import type { ChatTurnResponse, CurriculumKey } from '../types/contracts'
import { acceptsResponse, mergeTurnResponse, sameCurriculum, type LocalPreference, type Message, type Mode, type Snapshot } from '../domain'
import { curricula as demoCurricula, makeResponse } from '../mocks/chat'
import { ApiError, chatTurn, getCurricula, getSession } from '../api/client'

export function createWorkbench() {
  // Real API is the default. Mock data is available only after an explicit mode selection.
  const mode = ref<Mode>(import.meta.env.VITE_API_MODE === 'mock' ? 'mock' : 'api')
  const curricula = ref<CurriculumKey[]>(mode.value === 'mock' ? [...demoCurricula] : [])
  const selected = ref<CurriculumKey | null>(curricula.value[0] || null)
  const messages = ref<Message[]>([])
  const response = ref<ChatTurnResponse | null>(selected.value ? makeResponse(selected.value, '', 0) : null)
  const scenario = ref<ChatTurnResponse | null>(null)
  const latestTurn = ref<ChatTurnResponse | null>(null)
  const responseStale = ref(false)
  const pending = ref(false), loading = ref(false), error = ref(''), notice = ref('')
  const preferences = ref<LocalPreference[]>([]), snapshots = ref<Snapshot[]>([])
  const activeCandidate = ref(0)
  const viewedSnapshot = ref<string | null>(null)
  const sessionId = ref<string | null>(null)
  const sessionVersion = ref<number | null>(null)
  let generation = 0, turn = 0

  const uid = () => crypto.randomUUID()
  try {
    const stored = JSON.parse(localStorage.getItem('pathpilot-ui-v1') || '{}')
    if (Array.isArray(stored.preferences)) preferences.value = stored.preferences.filter((x: LocalPreference) =>
      typeof x.id === 'string' && typeof x.content === 'string' &&
      ['long_term', 'current_plan'].includes(x.scope) &&
      ['pending', 'confirmed'].includes(x.status))
    if (Array.isArray(stored.snapshots)) snapshots.value = stored.snapshots.filter((x: Snapshot) =>
      x.curriculum && x.response && typeof x.id === 'string').slice(0, 20)
  } catch {
    notice.value = '本机存储无法读取，已使用新的工作区。'
  }

  watch([preferences, snapshots], () => {
    try {
      localStorage.setItem('pathpilot-ui-v1', JSON.stringify({
        preferences: preferences.value,
        snapshots: snapshots.value,
      }))
    } catch {
      notice.value = '浏览器存储不可用，本次修改未保存到本机。'
    }
  }, { deep: true })

  const shown = computed(() => scenario.value || response.value || latestTurn.value)
  const candidates = computed(() => shown.value?.planning?.plan_candidates || [])
  const candidate = computed(() => candidates.value[activeCandidate.value] || candidates.value[0])
  const rules = computed(() => {
    const all = [
      ...(shown.value?.issues || []),
      ...(shown.value?.audit?.rule_issues || []),
      ...(shown.value?.planning?.errors || []),
      ...(candidate.value?.hard_issues || []),
    ]
    return [...new Map(all.map(rule => [rule.rule_id, rule])).values()]
  })

  function clear() {
    generation++
    sessionId.value = null
    sessionVersion.value = null
    pending.value = false
    loading.value = false
    messages.value = []
    response.value = null
    scenario.value = null
    latestTurn.value = null
    responseStale.value = false
    activeCandidate.value = 0
    error.value = ''
    viewedSnapshot.value = null
  }

  function select(curriculum: CurriculumKey | null) {
    clear()
    selected.value = curriculum
    preferences.value = preferences.value.filter(p => p.scope === 'long_term')
    notice.value = '已切换培养方案。旧学分、候选方案和临时条件已清空；长期偏好保留供你确认使用。'
  }

  async function setMode(value: Mode) {
    clear()
    mode.value = value
    selected.value = null
    curricula.value = []
    notice.value = ''
    loading.value = true
    const ticket = generation
    try {
      const list = value === 'mock' ? [...demoCurricula] : await getCurricula()
      if (ticket !== generation) return
      curricula.value = list
      if (value === 'mock') selected.value = list[0] || null
      if (value === 'api' && list.length === 0) {
        notice.value = '后端已响应，但当前开发身份没有可用培养方案目录。没有填充演示目录。'
      }
    } catch (e) {
      if (ticket === generation) {
        error.value = e instanceof Error ? e.message : '无法载入培养方案'
      }
    } finally {
      if (ticket === generation) loading.value = false
    }
  }

  async function send(text: string) {
    const value = text.trim()
    if (!value || pending.value) return
    if (!selected.value) {
      error.value = '请先从后端返回的培养方案目录中选择一项。'
      return
    }

    const curriculum = { ...selected.value }
    const ticket = generation
    const local = mode.value === 'mock'
    pending.value = true
    error.value = ''
    notice.value = ''
    scenario.value = null
    latestTurn.value = null
    viewedSnapshot.value = null
    messages.value.push({ id: uid(), role: 'user', text: value })

    try {
      let result: ChatTurnResponse
      if (local) {
        await new Promise(resolve => setTimeout(resolve, 350))
        result = makeResponse(curriculum, value, ++turn)
        if (/记住|以后|长期|偏好/.test(value) && !/如果|假设/.test(value)) {
          if (ticket === generation) preferences.value.push({
            id: uid(), content: value, scope: 'long_term', status: 'pending',
          })
          result.message = '已提取一条待确认偏好，请在“我的记忆”卡片中选择保存或取消。它只保存在本机演示区，不会写入正式后端。'
        }
      } else {
        // Create the server-side session once; subsequent turns read its latest state version.
        const session = await getSession(sessionId.value || undefined)
        if (ticket !== generation) return
        sessionId.value = session.session_id
        sessionVersion.value = session.state_version
        result = await chatTurn({
          message: value,
          curriculum,
          session_id: sessionId.value,
        }, session.state_version)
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
        source: result.source || result.intent?.source || 'system',
      })

      if (result.status === 'error' || result.status === 'clarify') {
        const retained = mergeTurnResponse(response.value, result)
        response.value = retained.response
        latestTurn.value = retained.latestTurn
        responseStale.value = retained.stale
        scenario.value = null
        if (result.status === 'error') {
          const reason = result.error?.message || result.message || '后端拒绝了本次请求。'
          error.value = `${reason}${result.request_id ? `（请求 ${result.request_id}）` : ''}`
        }
        return
      }

      latestTurn.value = result
      responseStale.value = false
      if (result.planning?.scenario_diff) scenario.value = result
      else {
        response.value = result
        scenario.value = null
      }
      activeCandidate.value = 0
    } catch (e) {
      if (ticket === generation) {
        latestTurn.value = null
        responseStale.value = Boolean(response.value)
        error.value = e instanceof ApiError
          ? `${e.message}${e.requestId ? `（请求 ${e.requestId}）` : ''}`
          : e instanceof Error ? e.message : '请求失败'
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
    })
    snapshots.value = snapshots.value.slice(0, 20)
    notice.value = '已保存本机查看快照；这不是正式方案确认，也不写入服务端历史。'
  }

  function openSnapshot(snapshot: Snapshot) {
    if (snapshot.mode !== mode.value || !sameCurriculum(snapshot.curriculum, selected.value)) {
      notice.value = '该快照属于其他模式或培养方案。请先切换到匹配的方案，再查看。'
      return
    }
    clear()
    response.value = JSON.parse(JSON.stringify(snapshot.response))
    latestTurn.value = response.value
    responseStale.value = false
    viewedSnapshot.value = snapshot.id
    notice.value = '正在只读查看本机历史快照，未修改后端活跃方案。'
  }

  function newChat() {
    clear()
    notice.value = '已开始新会话。真实模式将在下一次发送时创建新的服务端会话。'
  }

  return {
    mode, curricula, selected, messages, response, scenario, latestTurn, responseStale, pending, loading, error, notice,
    preferences, snapshots, activeCandidate, viewedSnapshot, shown, candidates, candidate, rules,
    sessionId, sessionVersion, select, setMode, send, confirmPreference, removePreference,
    saveSnapshot, openSnapshot, newChat,
  }
}
