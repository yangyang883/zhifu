<script setup lang="ts">
import { ref } from 'vue'
import Icon from './AppIcon.vue'
import { createDemoAuthUser, type AuthUser } from '../auth'
import { ApiError, studentLogout, studentSignIn } from '../api/client'

const emit = defineEmits<{ login: [user: AuthUser] }>()

const account = ref('')
const name = ref('')
const password = ref('')
const showPassword = ref(false)
const busy = ref(false)
const error = ref('')

const isMockMode = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('mode') === 'mock'

async function submitLogin() {
  if (busy.value) return
  const trimmedAccount = account.value.trim()
  if (!trimmedAccount) {
    error.value = '请输入学号或用户名。'
    return
  }
  if (!password.value) {
    error.value = '请输入登录密码。'
    return
  }
  if (isMockMode) {
    error.value = ''
    emit('login', {
      account: trimmedAccount,
      name: name.value.trim() || trimmedAccount,
      mode: 'account',
      loggedInAt: new Date().toISOString(),
    })
    return
  }
  if (password.value.length < 4) {
    error.value = '登录密码至少需要 4 位。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const res = await studentSignIn({
      username: trimmedAccount,
      password: password.value,
      display_name: name.value.trim() || undefined,
    })
    sessionStorage.removeItem('local-workspace')
    emit('login', {
      account: res.username,
      name: res.display_name || res.username,
      mode: 'account',
      loggedInAt: new Date().toISOString(),
    })
  } catch (e) {
    if (e instanceof ApiError && (e.code === 'NETWORK_ERROR' || e.code === 'API_ENTRYPOINT')) {
      error.value = e.message
    } else if (e instanceof Error) {
      error.value = e.message
    } else {
      error.value = '登录未完成，请稍后重试。'
    }
  } finally {
    busy.value = false
  }
}

async function quickDemoLogin() {
  if (busy.value) return
  error.value = ''
  if (!isMockMode) {
    await studentLogout().catch(() => {})
  }
  emit('login', createDemoAuthUser())
}
</script>

<template>
  <div class="login-shell">
    <main class="login-layout">
      <section class="login-brand-panel" aria-label="系统介绍">
        <div class="login-college">
          <img src="/college-mark.png" alt="人工智能与数据科学学院院徽" />
          <div>
            <strong>人工智能与数据科学学院</strong>
            <small>学生课程项目 · 学业规划助手</small>
          </div>
        </div>

        <div class="login-hero">
          <div class="login-logo-row">
            <span class="brand-symbol"><Icon name="Compass" :size="26" /></span>
            <div>
              <span class="login-eyebrow">PATHPILOT WORKSPACE</span>
              <h1>智辅 · 学业规划工作台</h1>
            </div>
          </div>
          <p class="login-lead">
            基于学校官方培养方案与个人修读档案，为你提供可核验的课程推荐、学期选课组合、学业诊断与长期发展路线。
          </p>
        </div>

        <ul class="login-highlights">
          <li>
            <span class="highlight-icon"><Icon name="ShieldCheck" :size="18" /></span>
            <div>
              <strong>官方方案有据可查</strong>
              <small>覆盖 2024 / 2025 级多专业培养方案，证据与未知项清晰区分</small>
            </div>
          </li>
          <li>
            <span class="highlight-icon"><Icon name="Layers" :size="18" /></span>
            <div>
              <strong>对话规划与看板联动</strong>
              <small>一站式切换规划对话、规划看板、学业档案、诊断中心与发展路线</small>
            </div>
          </li>
          <li>
            <span class="highlight-icon"><Icon name="Brain" :size="18" /></span>
            <div>
              <strong>个人档案与记忆可控</strong>
              <small>长期偏好需经确认，自报记录与自动学业记忆随时可查可改</small>
            </div>
          </li>
        </ul>

        <p class="login-footnote">
          <Icon name="CircleAlert" :size="14" />
          <span>首次使用学号登录将自动建号并按学号持久化保存个人档案与修读记录，请勿录入真实教务密码。</span>
        </p>
      </section>

      <section class="login-card-panel" aria-label="账号登录">
        <div class="login-card">
          <header class="login-card-head">
            <span class="eyebrow">SIGN IN</span>
            <h2>登录进入工作区</h2>
            <p>输入学号或使用体验账号，立即进入智辅学业规划工作台。</p>
          </header>

          <form class="login-page-form" @submit.prevent="submitLogin" novalidate>
            <label class="login-field">
              <span>学号 / 用户名</span>
              <div class="login-input-wrap">
                <Icon name="UserRound" :size="16" />
                <input
                  id="login-account"
                  v-model="account"
                  type="text"
                  maxlength="40"
                  autocomplete="username"
                  placeholder="例如 2024080901"
                  required
                />
              </div>
            </label>

            <label class="login-field">
              <span>显示昵称<em>（选填）</em></span>
              <div class="login-input-wrap">
                <Icon name="Sparkles" :size="16" />
                <input
                  id="login-name"
                  v-model="name"
                  type="text"
                  maxlength="20"
                  placeholder="例如 张同学（留空则显示学号）"
                />
              </div>
            </label>

            <label class="login-field">
              <span>密码</span>
              <div class="login-input-wrap">
                <Icon name="Lock" :size="16" />
                <input
                  id="login-password"
                  v-model="password"
                  :type="showPassword ? 'text' : 'password'"
                  maxlength="64"
                  autocomplete="current-password"
                  placeholder="请输入登录密码（至少 4 位）"
                  required
                />
                <button
                  type="button"
                  class="icon-button password-toggle"
                  :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                  @click="showPassword = !showPassword"
                >
                  <Icon :name="showPassword ? 'EyeOff' : 'Eye'" :size="16" />
                </button>
              </div>
            </label>

            <p v-if="error" class="login-error" role="alert">
              <Icon name="CircleAlert" :size="15" />
              <span>{{ error }}</span>
            </p>

            <button type="submit" class="login-submit-btn" :disabled="busy">
              <Icon name="LogIn" :size="17" />
              <span>{{ busy ? '正在登录…' : '登录并进入工作台' }}</span>
            </button>
          </form>

          <div class="login-divider"><span>或快速体验</span></div>

          <button type="button" class="login-demo-btn" :disabled="busy" @click="quickDemoLogin">
            <Icon name="Compass" :size="17" />
            <span>体验账号一键登录</span>
          </button>

          <p class="login-tip">
            同一学号再次登录将自动恢复你的个人档案与修读记录；随时可在左侧边栏底部退出登录。
          </p>
        </div>
      </section>
    </main>
  </div>
</template>
