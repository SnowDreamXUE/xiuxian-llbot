import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElButton, ElDropdown, ElDropdownItem, ElDropdownMenu, ElInput,
  ElInputNumber, ElOption, ElSelect, ElSwitch,
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import { router } from './router'
import './styles.css'

const app = createApp(App)
for (const component of [
  ElButton, ElDropdown, ElDropdownItem, ElDropdownMenu, ElInput,
  ElInputNumber, ElOption, ElSelect, ElSwitch,
]) {
  app.component(component.name!, component)
}

app.use(createPinia()).use(router).mount('#app')
