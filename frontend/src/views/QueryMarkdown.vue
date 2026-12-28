<script setup>
import { computed, defineComponent, h } from 'vue'

const props = defineProps({ text: { type: String, default: '' } })
const Inline = defineComponent({
  props: { text: { type: String, required: true } },
  setup(props) {
    // 将 Markdown 片段转换为文本节点，从不插入 HTML。
    return () => h('span', props.text.split(/(\*\*[^*]+\*\*|__[^_]+__)/g).map(part =>
      /^(\*\*|__)/.test(part) && /(\*\*|__)$/.test(part)
        ? h('strong', part.slice(2, -2)) : part))
  },
})
const cells = line => line.trim().replace(/^\||\|$/g, '').split('|').map(cell => cell.trim())
const blocks = computed(() => {
  const lines = props.text.replace(/\r\n/g, '\n').split('\n')
  const result = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i].trim()
    if (!line) { i++; continue }
    const header = line.match(/^(#{1,6})\s+(.+)/)
    if (header) {
      result.push({ type: 'heading', level: Math.min(6, header[1].length + 2), text: header[2] })
      i++
    } else if (line.includes('|') && i + 1 < lines.length &&
        cells(lines[i + 1]).every(cell => /^:?-{3,}:?$/.test(cell))) {
      const block = { type: 'table', header: cells(line), rows: [] }
      i += 2
      while (i < lines.length && lines[i].includes('|')) {
        block.rows.push(cells(lines[i++]))
      }
      result.push(block)
    } else if (/^([-*+]\s+|\d+\.\s+)/.test(line)) {
      const ordered = /^\d+\.\s+/.test(line)
      const pattern = ordered ? /^\d+\.\s+/ : /^[-*+]\s+/
      const items = []
      while (i < lines.length && pattern.test(lines[i].trim())) {
        items.push(lines[i++].trim().replace(pattern, ''))
      }
      result.push({ type: ordered ? 'ol' : 'ul', items })
    } else {
      result.push({ type: 'paragraph', text: line })
      i++
    }
  }
  return result
})
</script>

<template>
  <div class="query-markdown">
    <template v-for="(block, index) in blocks" :key="index">
      <component :is="'h' + block.level" v-if="block.type === 'heading'"><Inline :text="block.text" /></component>
      <component :is="block.type" v-else-if="block.type === 'ul' || block.type === 'ol'">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex"><Inline :text="item" /></li>
      </component>
      <div v-else-if="block.type === 'table'" class="markdown-table">
        <table>
          <thead><tr><th v-for="(cell, cellIndex) in block.header" :key="cellIndex"><Inline :text="cell" /></th></tr></thead>
          <tbody><tr v-for="(row, rowIndex) in block.rows" :key="rowIndex">
            <td v-for="(cell, cellIndex) in row" :key="cellIndex"><Inline :text="cell" /></td>
          </tr></tbody>
        </table>
      </div>
      <p v-else><Inline :text="block.text" /></p>
    </template>
  </div>
</template>

<style scoped>
.query-markdown { line-height: 1.75; overflow-wrap: anywhere; }
.query-markdown p { margin: 0 0 9px; }
.query-markdown h3, .query-markdown h4, .query-markdown h5, .query-markdown h6 { font-size: 1em; margin: 10px 0 6px; color: #15375d; }
.query-markdown ul, .query-markdown ol { padding-left: 24px; margin: 6px 0 12px; }
.query-markdown .markdown-table { overflow-x: auto; margin: 8px 0; }
.query-markdown table { border-collapse: collapse; font-size: 13px; }
.query-markdown th, .query-markdown td { border: 1px solid #e1e9f3; padding: 6px 10px; text-align: left; }
.query-markdown th { background: #f5f8fc; }
</style>
