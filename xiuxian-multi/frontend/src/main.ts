import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElButton, ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm,
  ElFormItem, ElInput, ElInputNumber, ElOption, ElSelect, ElSwitch,
  ElTable, ElTableColumn,
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import { router } from './router'
import './styles.css'

const app = createApp(App)
for (const component of [
  ElButton, ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm,
  ElFormItem, ElInput, ElInputNumber, ElOption, ElSelect, ElSwitch,
  ElTable, ElTableColumn,
]) {
  app.component(component.name!, component)
}

app.use(createPinia()).use(router).mount('#app')
