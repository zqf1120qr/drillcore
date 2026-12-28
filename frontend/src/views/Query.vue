<script setup>
import { ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { ElDropdown, ElDropdownMenu, ElDropdownItem, ElMessageBox } from 'element-plus'
import { api } from '../api'
import QueryMarkdown from './QueryMarkdown.vue'
import Chart from '../components/Chart.vue'

const route = useRoute()
const router = useRouter()
const sessionId = ref(null)
const sessions = ref([])
const turns = ref([])
const input = ref('')
const busy = ref(false)
const error = ref('')
const lastFailed = ref('')
const showHistory = ref(false)
const conversation = ref(null)
const minerals = ref([])
const images = ref({})
const expandedResults = ref({})

function viewKey(id) { return 'drillcore-query-view:' + id }
function saveView() {
  if (!sessionId.value) return
  sessionStorage.setItem(viewKey(sessionId.value), JSON.stringify({
    scroll: conversation.value?.scrollTop ?? 0, draft: input.value, history: showHistory.value,
    expanded: expandedResults.value,
  }))
}
function savedView(id) {
  try { return JSON.parse(sessionStorage.getItem(viewKey(id)) || 'null') } catch { return null }
}
async function restoreView(id) {
  const view = savedView(id)
  if (!view) return scrollToEnd()
  input.value = view.draft || ''
  showHistory.value = !!view.history
  expandedResults.value = view.expanded || {}
  await nextTick()
  await new Promise(resolve => requestAnimationFrame(resolve))
  if (conversation.value) conversation.value.scrollTop = view.scroll || 0
}
function detailLink(record) {
  return { path: '/boreholes/' + record.borehole_id, query: {
    analysis: record.record_id, from: 'query', session: sessionId.value,
  } }
}
onBeforeRouteLeave(saveView)
onMounted(() => window.addEventListener('pagehide', saveView))
onUnmounted(() => window.removeEventListener('pagehide', saveView))

function referenceUrl(reference) {
  const url = reference.metadata?.source_uri
  return typeof url === 'string' && /^https?:\/\//i.test(url) ? url : null
}

async function request(path, method = 'GET', data) {
  const response = await fetch('/api/query' + path, {
    method,
    ...(data ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) } : {}),
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : '查询服务暂不可用')
  return body
}

async function loadSessions() {
  sessions.value = await request('/sessions')
}

async function scrollToEnd() {
  await nextTick()
  if (conversation.value) conversation.value.scrollTop = conversation.value.scrollHeight
}

function newQuery(updateRoute = true) {
  saveView()
  sessionId.value = null
  turns.value = []
  input.value = ''
  error.value = ''
  lastFailed.value = ''
  if (updateRoute) router.replace({ name: 'query' })
}

async function openSession(id, updateRoute = true) {
  if (busy.value) return
  if (sessionId.value === id && updateRoute) return
  if (sessionId.value && sessionId.value !== id) saveView()
  error.value = ''
  busy.value = true
  try {
    const history = await request('/sessions/' + id)
    sessionId.value = id
    turns.value = history.turns
    input.value = ''
    lastFailed.value = ''
    if (updateRoute) await router.replace({ name: 'query', query: { session: id } })
    await restoreView(id)
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

async function removeSession(id) {
  if (busy.value) return
  try { await ElMessageBox.confirm('删除此会话及其历史消息？', '删除历史查询', { type: 'warning' }) }
  catch { return }
  if (busy.value) return
  busy.value = true
  try {
    await request('/sessions/' + id, 'DELETE')
    if (sessionId.value === id) newQuery()
    sessionStorage.removeItem(viewKey(id))
    await loadSessions()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

async function renameSession(session) {
  if (busy.value) return
  let title
  try {
    const result = await ElMessageBox.prompt('请输入新的会话名称', '重命名', {
      inputValue: session.title,
      inputValidator: value => !!value?.trim() && value.trim().length <= 80 || '名称须包含 1–80 个字符',
    })
    title = result.value.trim()
  } catch { return }
  if (busy.value) return
  busy.value = true
  try {
    await request('/sessions/' + session.session_id, 'PATCH', { title })
    await loadSessions()
  } catch (err) { error.value = err.message }
  finally { busy.value = false }
}

function visibleRows(turn) {
  const rows = turn.response.results || []
  const limit = turn.response.display_limit
  return limit == null || expandedResults.value[turn.turn_id] ? rows : rows.slice(0, limit)
}

function comparisonOption(chart) {
  return {
    tooltip: { trigger: 'axis' },
    legend: { type: 'scroll' },
    grid: { top: 48, bottom: 45, left: 55, right: 20 },
    xAxis: { type: 'category', data: chart.labels },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
    series: chart.series.map(item => ({ name: item.name, type: 'bar', data: item.values })),
  }
}

async function send(text = input.value) {
  text = text.trim()
  if (!text || busy.value) return
  input.value = ''
  error.value = ''
  lastFailed.value = ''
  busy.value = true
  turns.value.push({ user_input: text, response: null })
  await scrollToEnd()
  try {
    const lastTable = turns.value.findLast(turn => turn.response?.results?.length)
    const response = await request('/execute', 'POST', {
      session_id: sessionId.value, text, visible_count: lastTable ? visibleRows(lastTable).length : null,
    })
    sessionId.value = response.session_id
    turns.value[turns.value.length - 1].turn_id = response.turn_id
    turns.value[turns.value.length - 1].response = response
    if (route.name === 'query' && route.query.session !== response.session_id) {
      await router.replace({ name: 'query', query: { session: response.session_id } })
    }
    await loadSessions().catch(err => { error.value = '历史会话刷新失败：' + err.message })
  } catch (err) {
    error.value = err.message
    lastFailed.value = text
    if (!input.value) input.value = text
    if (!turns.value.at(-1)?.response) turns.value.pop()
  } finally {
    busy.value = false
    await scrollToEnd()
  }
}

async function undoTurn() {
  if (busy.value || !sessionId.value || !turns.value.length) return
  const latest = turns.value.at(-1)
  const expected = latest.turn_id || latest.response?.turn_id
  if (!expected) return
  busy.value = true
  error.value = ''
  try {
    if (input.value.trim()) {
      try {
        await ElMessageBox.confirm('撤销本轮后将把原问题填入输入框，当前草稿会被替换。是否继续？', '撤销本轮')
      } catch { return }
    }
    const result = await request('/sessions/' + sessionId.value + '/undo', 'POST', { expected_turn_id: expected })
    turns.value = result.turns
    input.value = result.removed_input
    lastFailed.value = ''
    await loadSessions().catch(() => {})
    await scrollToEnd()
    saveView()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

function mineralText(row) {
  const stats = row.record.attributes.minerals
  return [...stats].filter(s => s.pixel_count > 0).sort((a, b) => b.area_pct - a.area_pct)
    .slice(0, 3).map(s => s.mineral_name + ' ' + Number(s.area_pct).toFixed(2) + '%').join('；') || '无检出统计'
}

function mineralValue(row, id) {
  const value = row.mineral_values?.[id]
  return value == null ? '未知' : Number(value).toFixed(2) + '%'
}
function metricValue(row, column) {
  const metric = row.analysis_metrics?.find(item => item.operator === column.id)
  if (metric?.value == null) return '未知'
  return column.unit === '%' ? (100 * metric.value).toFixed(2) + '%' : metric.value + ' ' + column.unit
}

async function expandRow(row, expanded) {
  if (!expanded.includes(row) || images.value[row.record.record_id]) return
  try {
    const files = await api.files(row.record.record_id)
    const image = files.find(file => file.file_type === 'RGB')
    if (image) images.value[row.record.record_id] = api.fileUrl(image.file_id)
  } catch {
    // 图像不可用时仍可展示数据库中的矿物统计。
  }
}

onMounted(async () => {
  if (typeof route.query.session === 'string') await openSession(route.query.session, false)
  await Promise.all([loadSessions(), api.minerals().then(items => { minerals.value = items })])
    .catch(err => { error.value = err.message })
})
watch(() => route.query.session, id => {
  if (route.name !== 'query' || id === sessionId.value) return
  if (typeof id === 'string') openSession(id, false)
  else if (sessionId.value) newQuery(false)
})
</script>

<template>
  <div class="query-layout surface" :class="{ 'with-history': showHistory }">
    <aside v-if="showHistory" class="query-history">
      <h2>历史查询</h2>
      <p v-if="!sessions.length" class="muted">暂无会话</p>
      <div v-for="session in sessions" :key="session.session_id" class="history-item">
        <button :disabled="busy" :class="{ selected: sessionId === session.session_id }"
          @click="openSession(session.session_id)">{{ session.title }}</button>
        <el-dropdown trigger="click" :disabled="busy">
          <el-button link aria-label="会话操作">···</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item @click="renameSession(session)">重命名</el-dropdown-item>
              <el-dropdown-item @click="removeSession(session.session_id)">删除</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </aside>
    <section class="query-main">
      <header class="query-heading">
        <el-button text @click="showHistory = !showHistory" :aria-expanded="showHistory">☰ 历史查询</el-button>
        <h1>智能查询</h1>
        <el-button type="primary" plain :disabled="busy" @click="newQuery">＋ 新建查询</el-button>
      </header>
      <div ref="conversation" class="conversation" aria-live="polite">
        <div v-if="!turns.length" class="query-welcome">
          <h2>想查询什么？</h2>
          <div class="query-examples">
            <el-button v-if="minerals.length" round @click="send('查找' + minerals[0].mineral_name + '丰富的岩心')">
              查找{{ minerals[0].mineral_name }}丰富的岩心
            </el-button>
            <el-button round @click="send('查看浅层岩心')">查看浅层岩心</el-button>
            <el-button round @click="send('查找矿物种类较多的岩心')">矿物种类较多的岩心</el-button>
          </div>
        </div>
        <article v-for="(turn, index) in turns" :key="index" class="query-turn">
          <div class="user-message">{{ turn.user_input }}</div>
          <div v-if="turn.response" class="assistant-message">
            <QueryMarkdown :text="turn.response.answer" />
            <p v-for="basis in turn.response.ranking_basis" :key="basis" class="muted">{{ basis }}</p>
            <details v-if="turn.response.chart?.labels.length" class="knowledge-reference">
              <summary>矿物面积占比对比图</summary>
              <p v-if="turn.response.chart.pairs?.length === 1">
                Bray-Curtis 组成差异度
                {{ turn.response.chart.pairs[0].difference_pct == null ? turn.response.chart.pairs[0].reason
                  : turn.response.chart.pairs[0].difference_pct.toFixed(2) + '%' }}
              </p>
              <Chart :option="comparisonOption(turn.response.chart)" label="主判矿物面积占比对比" />
            </details>
            <div v-if="turn.response.related_records?.length && !turn.response.results?.length" class="query-options">
              <RouterLink v-for="record in turn.response.related_records" :key="record.global_id"
                :to="detailLink(record)" @click="saveView">{{ record.borehole_name }} · {{ record.attributes.box_code }} 箱详情 ↗</RouterLink>
            </div>
            <p v-if="turn.response.analysis_basis" class="muted">分析依据：{{ turn.response.analysis_basis }}</p>
            <details v-for="reference in turn.response.references" :key="reference.entity_type + reference.entity_id + reference.content"
              class="knowledge-reference">
              <summary>{{ reference.reference_role === 'related' ? '相关参考' : '知识来源' }} · {{ reference.metadata.title || reference.content.split('。')[0] }}</summary>
              <p>{{ reference.content }}</p>
              <small class="muted">来源：
                <a v-if="referenceUrl(reference)" :href="referenceUrl(reference)" target="_blank" rel="noopener noreferrer">{{ referenceUrl(reference) }} ↗</a>
                <template v-else>{{ reference.metadata.source || reference.source_id }}</template>
                {{ reference.metadata.version ? ' · 版本 ' + reference.metadata.version : '' }}</small>
            </details>
            <p v-if="turn.response.results?.length && turn.response.matched_count != null" class="muted result-count">
              共匹配 {{ turn.response.matched_count }} 条，当前显示 {{ visibleRows(turn).length }} 条
              <template v-if="turn.response.matched_count > turn.response.results.length">（本次返回 {{ turn.response.results.length }} 条）</template>
            </p>
            <el-table v-if="turn.response.results?.length" :data="visibleRows(turn)"
              row-key="record.global_id" @expand-change="expandRow" size="small">
              <el-table-column type="expand">
                <template #default="{ row }">
                  <div class="query-detail">
                    <img v-if="images[row.record.record_id]" :src="images[row.record.record_id]" alt="矿物叠加岩心图像" loading="lazy">
                    <div>
                      <div v-for="stat in [...row.record.attributes.minerals].sort((a,b) => b.area_pct-a.area_pct).slice(0, 6)"
                        :key="stat.mineral_id" class="mineral-bar">
                        <span>{{ stat.mineral_name }}</span><div><i :style="{ width: stat.area_pct + '%' }"></i></div>
                        <span>{{ Number(stat.area_pct).toFixed(2) }}%</span>
                      </div>
                      <small class="muted">主判矿物面积占比 · {{ row.record.attributes.source_scope }}</small>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column type="index" width="48" label="序号" />
              <el-table-column label="钻孔 / 箱号" min-width="145">
                <template #default="{ row }">{{ row.record.borehole_name }} · {{ row.record.attributes.box_code }} 箱</template>
              </el-table-column>
              <el-table-column label="扫描深度 (m)" min-width="100">
                <template #default="{ row }">{{ row.record.depth.join('–') }}</template>
              </el-table-column>
              <el-table-column v-for="column in turn.response.mineral_columns || []" :key="column.id"
                :label="column.name + '面积占比'" min-width="125">
                <template #default="{ row }">{{ mineralValue(row, column.id) }}</template>
              </el-table-column>
              <el-table-column v-if="turn.response.show_mineral_count" label="检出矿物种数" min-width="112">
                <template #default="{ row }">{{ row.record.attributes.minerals.length
                    ? row.record.attributes.minerals.filter(s => s.pixel_count > 0).length : '未知' }}</template>
              </el-table-column>
              <el-table-column v-if="turn.response.show_composition" label="组成相似度" min-width="115">
                <template #default="{ row }">
                  {{ row.matches.find(m => m.op === 'composition_similar')?.score == null ? '未知'
                    : (100 * row.matches.find(m => m.op === 'composition_similar').score).toFixed(1) + '%' }}
                </template>
              </el-table-column>
              <el-table-column v-for="column in turn.response.analysis_columns || []" :key="column.id"
                :label="column.label" min-width="150">
                <template #default="{ row }">
                  <strong>{{ metricValue(row, column) }}</strong>
                  <div class="muted">{{ row.analysis_metrics?.find(item => item.operator === column.id)?.detail }}</div>
                </template>
              </el-table-column>
              <el-table-column v-if="!turn.response.mineral_columns?.length && !turn.response.show_mineral_count && !turn.response.show_composition && !turn.response.analysis_columns?.length"
                label="主要检出矿物" min-width="195">
                <template #default="{ row }">{{ mineralText(row) }}</template>
              </el-table-column>
              <el-table-column label="详情" width="68">
                <template #default="{ row }"><RouterLink :to="detailLink(row.record)" @click="saveView">查看 ↗</RouterLink></template>
              </el-table-column>
            </el-table>
            <el-button v-if="turn.response.display_limit != null && turn.response.results?.length > turn.response.display_limit"
              text type="primary" @click="expandedResults[turn.turn_id] = !expandedResults[turn.turn_id]">
              {{ expandedResults[turn.turn_id] ? '收起结果' : '展开本次全部 ' + turn.response.results.length + ' 条结果' }}
            </el-button>
            <div v-if="turn.response.clarification?.options?.length" class="query-options">
              <el-button v-for="option in turn.response.clarification.options" :key="option" :disabled="busy"
                round @click="send(option)">{{ option }}</el-button>
            </div>
            <div v-if="turn.response.suggested_questions?.length" class="query-options">
              <span class="muted">你可能还想了解</span>
              <el-button v-for="question in turn.response.suggested_questions" :key="question" :disabled="busy"
                round @click="send(question)">{{ question }} ↗</el-button>
            </div>
            <div v-if="index === turns.length - 1" class="turn-actions">
              <el-button text size="small" :disabled="busy" @click="undoTurn">↶ 撤销本轮</el-button>
            </div>
          </div>
          <div v-else class="assistant-message muted">正在理解并处理查询，请稍候…</div>
        </article>
      </div>
      <form class="query-composer" @submit.prevent="send()">
        <el-alert v-if="error" :title="error" type="error" :closable="false">
          <el-button v-if="lastFailed" text :disabled="busy" @click="send(lastFailed)">重试</el-button>
        </el-alert>
        <div class="query-input">
          <el-input v-model="input" size="large" :disabled="busy" placeholder="输入查询需求…" aria-label="查询需求" />
          <el-button type="primary" native-type="submit" size="large" :loading="busy" :disabled="!input.trim()">发送 ↑</el-button>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.query-layout { display: flex; min-height: 70vh; height: calc(100dvh - 108px); max-width: 1250px; margin: auto; overflow: hidden; border-radius: 12px; box-shadow: 0 8px 28px #16345a0b; }
.query-main { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.query-heading { display: flex; align-items: center; gap: 12px; padding: 14px 20px; border-bottom: 1px solid var(--line); }
.query-heading h1 { font-size: 18px; flex: 1; color: #102b52; }
.query-history { width: 245px; padding: 18px 12px; flex: none; background: #f5f8fc; border-right: 1px solid var(--line); overflow: auto; }
.query-history h2 { font-size: 15px; margin-bottom: 15px; }
.history-item { display: flex; gap: 4px; margin: 4px 0; align-items: center; }
.history-item > button:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: left; flex: 1; border: 0; background: transparent; padding: 10px 8px; border-radius: 5px; color: var(--ink); cursor: pointer; }
.history-item > button.selected, .history-item > button:first-child:hover { background: #e2eefc; }
.conversation { overflow-y: auto; flex: 1; padding: 26px clamp(14px, 4vw, 52px); scroll-behavior: auto; }
.query-welcome { text-align: center; margin-top: min(15vh, 120px); }
.query-welcome h2 { font-size: 28px; margin-bottom: 28px; font-weight: 650; color: #15375d; }
.query-examples, .query-options { display: flex; flex-wrap: wrap; gap: 9px; justify-content: center; }
.query-examples :deep(.el-button), .query-options :deep(.el-button) { margin: 0; height: auto; min-height: 32px; white-space: normal; }
.query-turn { margin-bottom: 24px; display: flex; flex-direction: column; gap: 14px; }
.user-message { align-self: flex-end; border-radius: 12px 12px 2px 12px; max-width: 85%; background: #e4effd; padding: 11px 16px; overflow-wrap: anywhere; line-height: 1.5; }
.assistant-message { max-width: 100%; padding: 14px 17px 16px; background: #fff; border: 1px solid #e1e9f3; border-radius: 6px 14px 14px; }
.assistant-message p { margin: 0 0 12px; line-height: 1.8; white-space: pre-wrap; }
.query-options { justify-content: flex-start; align-items: center; margin-top: 15px; }
.query-options > span { flex-basis: 100%; font-size: 13px; }
.turn-actions { display: flex; justify-content: flex-start; margin-top: 10px; }
.knowledge-reference { border-bottom: 1px solid var(--line); padding: 10px 0; }
.knowledge-reference p { margin-bottom: 5px; }
.knowledge-reference :deep(.bar-chart) { height: 280px; margin: 8px 0; }
.knowledge-reference summary { cursor: pointer; color: #496781; font-size: 13px; padding: 2px 0 5px; }
.knowledge-reference a { overflow-wrap: anywhere; }
.query-composer { padding: 14px clamp(14px, 3vw, 40px) 22px; border-top: 1px solid var(--line); }
.query-input { display: flex; gap: 10px; margin-top: 6px; }
.query-detail { display: flex; gap: 20px; flex-wrap: wrap; padding: 15px; }
.query-detail > img { max-width: 240px; max-height: 150px; object-fit: contain; }
.query-detail > div { flex: 1; min-width: 190px; }
.mineral-bar { display: grid; grid-template-columns: 95px minmax(70px, 1fr) 63px; gap: 5px; align-items: center; margin-bottom: 5px; }
.mineral-bar > div { background: #e6eef8; height: 7px; border-radius: 3px; overflow: hidden; }
.mineral-bar i { display: block; height: 100%; background: #4286ca; }
@media (max-width: 760px) { .query-layout.with-history .query-history { width: 145px; } .query-heading { padding: 8px; gap: 4px; } .query-heading h1 { font-size: 15px; } }
</style>
