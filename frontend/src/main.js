/**
 * SmartSOP 前端应用入口
 * Vue 3 + Pinia + Composition API
 */
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { CONFIG } from './config'
import './assets/main.css'

const app = createApp(App)
app.use(createPinia())

// 应用系统标题
document.title = CONFIG.system.title

app.mount('#app')
