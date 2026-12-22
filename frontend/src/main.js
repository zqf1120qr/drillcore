import { createApp } from 'vue'
import {
  ElAlert, ElButton, ElEmpty, ElInput, ElSelect, ElOption, ElTable, ElTableColumn,
  ElPagination, ElTag, ElTabs, ElTabPane, ElCheckbox, ElIcon, ElLoading, ElConfigProvider,
  ElTooltip,
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import './style.css'

const app = createApp(App)
for (const component of [
  ElAlert, ElButton, ElEmpty, ElInput, ElSelect, ElOption, ElTable, ElTableColumn,
  ElPagination, ElTag, ElTabs, ElTabPane, ElCheckbox, ElIcon, ElConfigProvider,
  ElTooltip,
]) {
  app.component(component.name, component)
}
app.use(ElLoading).use(router).mount('#app')

