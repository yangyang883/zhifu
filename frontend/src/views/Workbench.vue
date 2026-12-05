<script setup>
import { onMounted, ref, watch } from 'vue'

const curricula = ref([])
const selected = ref(null)
const message = ref('')
const reply = ref(null)
const error = ref('')
const pending = ref(false)

watch(selected, () => { reply.value = null })

onMounted(async () => {
  try {
    const response = await fetch('/api/curricula')
    if (!response.ok) throw new Error()
    curricula.value = await response.json()
  } catch {
    error.value = '无法加载培养方案，请检查后端是否已启动。'
  }
})

async function send() {
  pending.value = true
  error.value = ''
  try {
    const response = await fetch('/api/chat/turn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: message.value.trim(), curriculum: selected.value }),
    })
    const body = await response.json()
    if (!response.ok) {
      error.value = typeof body?.message === 'string' && body?.request_id
        ? body.message
        : '发送失败，请重试。'
      return
    }
    reply.value = body
  } catch {
    error.value = '发送失败，请重试。'
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <main>
    <h1>PathPilot</h1>
    <label>培养方案
      <select v-model="selected" :disabled="pending">
        <option :value="null">请选择</option>
        <option v-for="item in curricula" :key="JSON.stringify([item.cohort, item.major_code, item.program_track, item.curriculum_id, item.curriculum_version])" :value="item">
          {{ item.cohort }} · {{ item.major_code }} · {{ item.program_track }} · {{ item.curriculum_version }}
        </option>
      </select>
    </label>
    <p>数据覆盖状态：PENDING（演示）</p>
    <div class="workspace">
      <section aria-label="对话">
        <form @submit.prevent="send">
          <label for="message">学习规划问题</label>
          <textarea id="message" v-model="message" required></textarea>
          <button :disabled="pending || !message.trim()">发送</button>
        </form>
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-if="reply" role="status">{{ reply.message }}</p>
      </section>
      <aside aria-label="规划详情">
        <section v-for="title in ['方案', '学分', '规则', '记忆']" :key="title">
          <h2>{{ title }}</h2><p>暂无数据</p>
        </section>
      </aside>
    </div>
  </main>
</template>

<style>
body { margin: 0; background: #f5f7fa; color: #162139; font: 1rem system-ui, sans-serif; }
main { max-width: 60rem; margin: auto; padding: 2rem 1rem; }
.workspace { display: grid; grid-template-columns: 2fr 1fr; gap: 1rem; }
section { padding: 1rem; background: white; border: 1px solid #d9e1ed; border-radius: .5rem; }
aside { display: grid; gap: .5rem; }
h2 { margin: 0; font-size: 1rem; }
textarea { box-sizing: border-box; display: block; width: 100%; min-height: 6rem; margin: .5rem 0; }
@media (max-width: 42rem) { .workspace { grid-template-columns: 1fr; } }
</style>
