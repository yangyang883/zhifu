<script setup lang="ts">
import { ref } from 'vue'
import LoginPage from './components/LoginPage.vue'
import Workbench from './views/Workbench.vue'
import { clearAuthUser, loadAuthUser, saveAuthUser, type AuthUser } from './auth'
import { studentLogout } from './api/client'
import './style.css'

const user = ref<AuthUser | null>(loadAuthUser())

function handleLogin(nextUser: AuthUser) {
  saveAuthUser(nextUser)
  user.value = nextUser
}

function handleLogout() {
  const isMock = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('mode') === 'mock'
  if (!isMock) {
    void studentLogout().catch(() => {})
  }
  clearAuthUser()
  user.value = null
}
</script>

<template>
  <Workbench v-if="user" :user="user" @logout="handleLogout" />
  <LoginPage v-else @login="handleLogin" />
</template>
