<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { compactCodes } from '@/utils/compactCodes'
import { subtractCodes } from '@/utils/codeExclusion'
import { clearRecentCodes, recentCodes } from '@/utils/recentCodes'
import { standardTiers, exactTiers } from '@/utils/tiers'

const recent = recentCodes()
const source = ref(recent?.source ?? '')
let nextId = 1
const exclusions = ref([{ id: 0, text: recent?.exclusion ?? '' }])
const imported = ref(!!recent)
const skip = ref('0')
const count = computed(() => /^\d*$/.test(skip.value) ? Number(skip.value) : NaN)
const result = computed(() => subtractCodes(source.value, exclusions.value.map(item => item.text), count.value))
watch(source, () => {
  imported.value = false
  skip.value = '0'
})
const compact = ref(false)
const output = ref<HTMLTextAreaElement>()
const message = ref('')
const preview = computed(() => compact.value ? compactCodes(result.value.kept) : result.value.kept.join('\n'))
watch(result, () => { message.value = '' })

function reset() {
  skip.value = '0'
  source.value = ''
  exclusions.value = [{ id: nextId++, text: '' }]
  clearRecentCodes()
  imported.value = false
  compact.value = false
}
function swap() {
  const first = exclusions.value[0]
  const temp = source.value
  source.value = first.text
  first.text = temp
}
async function addList() {
  const id = nextId++
  exclusions.value.push({ id, text: '' })
  await nextTick()
  document.getElementById('exclude-' + id)?.focus()
}
async function copy(merged: boolean) {
  compact.value = merged
  const text = preview.value
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    if (text === preview.value) message.value = '已' + (merged ? '合并' : '') + '复制 ' + result.value.kept.length + ' 组'
  } catch {
    await nextTick()
    if (text !== preview.value) return
    output.value?.focus()
    output.value?.select()
    message.value = '浏览器未开放自动复制，已选中结果。请按 Ctrl+C 或长按复制。'
  }
}
</script>

<template>
  <div class="code-tool">
    <section>
      <div class="bar">
        <h2>从原组码中排除</h2>
        <div class="actions">
          <button v-if="exclusions.length === 1" @click="swap">交换两栏</button>
          <button @click="reset">全部清空</button>
        </div>
      </div>
      <p v-if="imported && recent?.title" class="hint">{{ recent.title }} · 已带入完整前 {{ result.source.codes.size }} 组</p>
      <p v-else-if="imported" class="hint">已带入最近{{ recent?.exclusion ? '两次' : '一次' }}的组码，可直接修改或重新粘贴。</p>
      <p>两栏都可混贴普通码和合并码，支持换行、空格、逗号或反斜杠分隔。合并码先展开，再逐组比对，重复项只算一次。</p>
      <div class="rank-box">
        <div class="actions">
          <strong>排除前几组</strong>
          <button v-for="n in [0, ...(result.source.layout === 'DDDD' ? exactTiers : standardTiers)]" :key="n"
            :aria-pressed="count === n" :disabled="n > result.source.codes.size" @click="skip = String(n)">
            {{ n || '不排除' }}
          </button>
          <label>自定义 <input v-model="skip" inputmode="numeric" aria-label="自定义排除前几组" placeholder="0" /> 组</label>
        </div>
        <p>按原码去重后的顺序取前 N 组，再叠加下方排除名单。更换原码会重置数量。手动按排名排除请粘贴逐组格式，合并码按展开顺序处理。</p>
      </div>
      <div class="columns">
        <div>
          <div class="bar">
            <label for="original-codes">原组码 <span>{{ result.source.codes.size }} 组</span></label>
            <button class="link" @click="source = ''">清空原码</button>
          </div>
          <textarea id="original-codes" v-model="source" rows="8" spellcheck="false"
            placeholder="粘贴要筛选的组码，例如 72 组&#10;0XX4&#10;8XX2&#10;8XX5" />
          <p v-if="result.source.duplicates">原组码已去重 {{ result.source.duplicates }} 项</p>
        </div>
        <div>
          <div v-for="(item, i) in exclusions" :key="item.id" class="list">
            <div class="bar">
              <label :for="'exclude-' + item.id">排除名单 {{ i + 1 }} <span>{{ result.lists[i].codes.size }} 组</span></label>
              <button v-if="exclusions.length > 1" class="link" @click="exclusions.splice(i, 1)">移除此栏</button>
              <button v-else class="link" @click="item.text = ''">清空排除</button>
            </div>
            <textarea :id="'exclude-' + item.id" v-model="item.text" :rows="exclusions.length > 1 ? 4 : 8"
              spellcheck="false" placeholder="粘贴不要的组码，可一次粘贴多份&#10;0123456789XX4&#10;2XX0125678" />
          </div>
          <button class="add" @click="addList">＋ 添加排除名单</button>
        </div>
      </div>
      <details>
        <summary>查看输入示例与排除规则</summary>
        <p>原码 0XX4、8XX2、8XX5，排除 8XX25 后只剩 0XX4。三字和四字合并码也可以粘贴，例如 12[35]X 表示 123X 和 125X。</p>
        <p>同一次计算须使用相同定位。支持小写 x，复制时统一为大写 X。原码和排除名单仅在本页处理。</p>
      </details>
    </section>
    <section>
      <div class="bar">
        <h2 aria-live="polite">排除结果 <b v-if="!result.error && result.source.codes.size">剩余 {{ result.kept.length }} 组</b></h2>
        <div class="actions">
          <button :disabled="!result.kept.length" @click="copy(false)">逐组复制</button>
          <button class="primary" :disabled="!result.kept.length" @click="copy(true)">合并复制剩余组码</button>
        </div>
      </div>
      <p v-if="result.error" role="alert">{{ result.error }}。修正后可复制结果。</p>
      <p v-else-if="!result.source.codes.size">粘贴原组码后，剩余结果会自动显示在这里。</p>
      <template v-else>
        <p class="hint">原码 {{ result.source.codes.size }} 组 · 排名前 {{ count }} 组 · 手动名单 {{ result.excluded.size }} 组 · 实际排除 {{ result.removed.length }} 组 · 未匹配 {{ result.unmatched.length }} 组</p>
        <p v-if="result.duplicates">排除名单中有 {{ result.duplicates }} 个重复项，已忽略。</p>
        <template v-if="result.kept.length">
          <div class="bar">
            <label for="remaining">{{ compact ? '合并格式' : '逐组格式（按原码顺序）' }}</label>
            <button class="link" @click="compact = !compact; message = ''">{{ compact ? '查看逐组' : '预览合并' }}</button>
          </div>
          <textarea id="remaining" ref="output" :value="preview" rows="6" readonly spellcheck="false" />
          <p role="status">{{ message }}</p>
        </template>
        <p v-else>原组码已全部排除，没有剩余组码。</p>
        <details v-if="result.unmatched.length">
          <summary>未在原码中找到 {{ result.unmatched.length }} 组</summary>
          <code>{{ result.unmatched.join('  ') }}</code>
        </details>
        <details v-if="result.removed.length">
          <summary>查看实际排除的 {{ result.removed.length }} 组</summary>
          <code>{{ result.removed.join('  ') }}</code>
        </details>
      </template>
    </section>
  </div>
</template>

<style scoped>
.code-tool { display: grid; gap: 18px; font-size: 14px; color: #182133; }
section { min-width: 0; background: white; border: 1px solid #e0e6ef; border-radius: 14px; padding: 20px; }
.bar, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.bar { justify-content: space-between; }
.columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
h2 { font-size: 17px; margin: 0; }
label { font-weight: 600; }
span, b { margin-left: 6px; color: #245ac6; }
p, details { font-size: 13px; color: #53627a; margin: 10px 0; line-height: 1.6; }
.hint { background: #eff5ff; color: #254e9b; border-radius: 8px; padding: 10px 14px; }
textarea, code { box-sizing: border-box; width: 100%; display: block; font: 15px/1.45 Consolas, monospace; color: #172b48; }
textarea { resize: vertical; border: 1px solid #cdd7e6; border-radius: 9px; padding: 10px 12px; }
textarea:focus { outline: 2px solid #4878e7; outline-offset: 1px; }
textarea[readonly] { background: #f8faff; }
button { font: inherit; cursor: pointer; border-radius: 8px; border: 1px solid #ced9e9; background: white; color: #294166; padding: 7px 12px; }
button:disabled { opacity: .45; cursor: not-allowed; }
button:not(:disabled):hover { border-color: #5185e8; }
.rank-box { background: #f5f8fc; padding: 14px; border-radius: 10px; margin-bottom: 8px; }
.rank-box p { margin-bottom: 0; }
.rank-box input { width: 68px; font: inherit; text-align: center; padding: 7px; border: 1px solid #ced9e9; border-radius: 7px; }
button[aria-pressed="true"], .primary { color: white; background: #2d5fdf; border-color: #2d5fdf; }
.link { color: #265cca; border: none; padding-right: 0; font-size: 13px; }
.add { width: 100%; border-style: dashed; color: #245ac6; margin-top: 10px; }
[role=alert] { color: #bf293e; overflow-wrap: anywhere; }
[role=status] { color: #08754d; }
summary { cursor: pointer; color: #265cca; }
code { overflow-wrap: anywhere; white-space: pre-wrap; margin-top: 6px; }
@media (max-width: 760px) {
  section { padding: 14px; }
  .columns { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  textarea { max-height: 140px; font-size: 16px; }
  button { font-size: 13px; }
}
</style>
