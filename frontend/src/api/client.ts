import type { ChatTurnRequest, ChatTurnResponse, CurriculumKey } from '../types/contracts'

const base = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const TOKEN_KEY = 'pathpilot-dev-token'

export class ApiError extends Error {
  constructor(
    message: string,
    public requestId = '',
    public code = 'NETWORK_ERROR',
    public status = 0,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

type ApiBody = {
  request_id?: string
  message?: string
  detail?: string | { message?: string }
  error?: { code?: string; message?: string }
}

export function setDevelopmentToken(value: string) {
  const token = value.trim()
  if (!token) return
  sessionStorage.setItem(TOKEN_KEY, token)
}

export function clearDevelopmentToken() {
  sessionStorage.removeItem(TOKEN_KEY)
}

export function hasDevelopmentToken() {
  return Boolean(sessionStorage.getItem(TOKEN_KEY))
}

function safeHttpMessage(status: number, body: ApiBody | null) {
  if (status === 401) return '开发身份验证失败。请在「连接设置」中填写本机 PATHPILOT_DEV_TOKEN。'
  if (status === 403) return '当前会话或培养方案不属于此开发身份，后端已拒绝该请求。'
  if (status === 409) return '会话状态版本已变化。请重新发送本轮请求，让前端读取最新版本后再求解。'
  if (status === 422) return '请求未通过后端参数校验。请检查输入内容和当前会话。'
  if (status === 502) return '上游模型服务返回错误（502），可稍后重试。'
  if (status === 504) return '上游模型响应超时（504），可稍后重试。'
  if (status === 503) return '后端服务或隔离开发身份尚未就绪。请检查 Uvicorn、SQLite 初始化和开发环境变量。'
  if (status >= 500) return '后端暂时无法完成请求。请检查服务日志；前端不会切换到模拟数据。'

  const detail = typeof body?.detail === 'string'
    ? body.detail
    : typeof body?.detail?.message === 'string'
      ? body.detail.message
      : ''
  if (typeof body?.error?.message === 'string' && body.error.message) return body.error.message
  if (typeof body?.message === 'string' && body.message) return body.message
  return detail || '请求未成功，请检查后端返回。'
}

async function request(path: string, init: RequestInit = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), path === '/chat/turn' ? 120000 : 20000)

  try {
    const token = sessionStorage.getItem(TOKEN_KEY)
    const headers = new Headers(init.headers || {})
    if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
    if (token) headers.set('Authorization', `Bearer ${token}`)

    const response = await fetch(base + path, { ...init, signal: controller.signal, headers })
    const raw = await response.text()
    let body: any = null

    if (raw) {
      try {
        body = JSON.parse(raw)
      } catch {
        if (!response.ok) throw new ApiError(safeHttpMessage(response.status, null), '', `HTTP_${response.status}`, response.status)
        throw new ApiError('后端返回了无法识别的内容。请检查服务端响应格式。', '', 'INVALID_RESPONSE', response.status)
      }
    }

    if (!response.ok) {
      const detail = body as ApiBody | null
      throw new ApiError(
        safeHttpMessage(response.status, detail),
        detail?.request_id || '',
        detail?.error?.code || `HTTP_${response.status}`,
        response.status,
      )
    }
    return body
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof Error && error.name === 'AbortError') {
      throw new ApiError('请求超时，请检查后端是否仍在运行。', '', 'TIMEOUT')
    }
    throw new ApiError('无法连接后端。请确认 Uvicorn 已启动且 Vite /api 代理可用。', '', 'NETWORK_ERROR')
  } finally {
    clearTimeout(timer)
  }
}

export async function getHealth(): Promise<{ status: string; contract_version?: string; service?: string }> {
  const result = await request('/health')
  if (!result || result.status !== 'ok') throw new ApiError('后端健康检查未通过。', '', 'HEALTH_CHECK_FAILED')
  return result
}

export async function getCurricula(): Promise<CurriculumKey[]> {
  const rows = await request('/curricula')
  if (
    !Array.isArray(rows) ||
    rows.some(c =>
      !c ||
      ![2024, 2025].includes(c.cohort) ||
      ['major_code', 'program_track', 'curriculum_id', 'curriculum_version']
        .some(k => typeof c[k] !== 'string' || !c[k])
    )
  ) {
    throw new ApiError('培养方案目录格式与 RC4 契约不一致。', '', 'CURRICULUM_SCHEMA_INVALID')
  }
  return rows
}

type Session = { session_id: string; state_version: number }

export async function getSession(id?: string): Promise<Session> {
  const result = id
    ? await request('/sessions/' + encodeURIComponent(id))
    : await request('/sessions', { method: 'POST' })

  if (!result || typeof result.session_id !== 'string' || !Number.isInteger(result.state_version)) {
    throw new ApiError('会话接口返回格式不符合约定。', '', 'SESSION_SCHEMA_INVALID')
  }
  return result
}

export async function chatTurn(payload: ChatTurnRequest, version = 0): Promise<ChatTurnResponse> {
  const body = await request('/chat/turn', {
    method: 'POST',
    headers: { 'X-State-Version': String(version) },
    body: JSON.stringify(payload),
  })

  if (
    !body ||
    typeof body.request_id !== 'string' ||
    typeof body.message !== 'string' ||
    !['mock', 'ok', 'clarify', 'error'].includes(body.status) ||
    !['VERIFIED', 'PARTIAL', 'PENDING'].includes(body.coverage) ||
    !('curriculum' in body)
  ) {
    throw new ApiError('回复格式与 RC4 契约不一致。', body?.request_id || '', 'CHAT_SCHEMA_INVALID')
  }
  for (const key of ['plans', 'issues', 'state_delta', 'memory_candidates']) {
    if (!Array.isArray(body[key])) {
      throw new ApiError(`回复列表 ${key} 格式不正确。`, body.request_id, 'CHAT_SCHEMA_INVALID')
    }
  }
  return body
}
