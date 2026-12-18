<script setup lang="ts">
import { ref } from 'vue'
import LoginPage from './components/LoginPage.vue'
import Workbench from './views/Workbench.vue'
import { clearAuthUser, loadAuthUser, saveAuthUser, type AuthUser } from './auth'
import './style.css'

const user = ref<AuthUser | null>(loadAuthUser())

function handleLogin(nextUser: AuthUser) {
  saveAuthUser(nextUser)
  user.value = nextUser
}

function handleLogout() {
  clearAuthUser()
  user.value = null
}
</script>

<template>
  <Workbench v-if="user" :user="user" @logout="handleLogout" />
  <LoginPage v-else @login="handleLogin" />
</template>
