import { createApp } from 'vue'
import Workbench from './views/Workbench.vue'
import StudentApp from './views/StudentApp.vue'

const params = new URLSearchParams(window.location.search)
createApp(params.get('legacy') === '1' || params.get('mode') === 'mock' ? Workbench : StudentApp).mount('#app')
