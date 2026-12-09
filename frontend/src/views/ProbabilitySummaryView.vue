<script setup lang="ts">
import { computed, nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type MetricRow } from '@/services/api'
import { maskName, modelName, percent } from '@/utils/format'
import { modelHelp, researchHelp } from '@/utils/help'
import HelpPopover from '@/components/HelpPopover.vue'

interface Summary {
  last_issue: string
  last_draw_date: string
  draw_count: number
  conclusion: string
  positions: Array<Record<string, number>>
  fair_position_probability: number
  fair_exact_probability: number
  groups: Array<{
    mask: string
    ranking: Array<{ rank: number; candidate: string; probability: number }>
    levels: Array<{ k: number; model_mass: number; baseline: number }>
  }>
  audit: null | { job_id: string; k: number; targets: number; start?: string; end?: string; metrics: MetricRow[] }
}

const filters = reactive({ game: 'qxc', model: 'bayesian_position' })
const summary = ref<Summary | null>(null)
const submitted = ref<typeof filters | null>(null)
const loading = ref(false)
const error = ref('')
const groupMask = ref('HT')
const groupK = ref(9)
const selectedGroup = computed(() => summary.value?.groups.find((group) => group.mask === groupMask.value))
const selectedLevel = computed(() => selectedGroup.value?.levels.find((level) => level.k === groupK.value))
const selectedRows = computed(() => selectedGroup.value?.ranking.slice(0, groupK.value) ?? [])
const copyDialog = ref(false)
const copyBuffer = ref('')
const copyField = ref<HTMLTextAreaElement | null>(null)

async function copySelected() {
  const candidates = selectedRows.value.map((row) => row.candidate)
  if (!candidates.length) return
  const text = candidates.join('\n')
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`已复制 ${candidates.length} 组码`)
  } catch {
    // Some browsers block clipboard writes or serve the app over plain HTTP.
    copyBuffer.value = text
    copyDialog.value = true
    await nextTick()
    copyField.value?.focus()
    copyField.value?.select()
  }
}

async function calculate() {
  loading.value = true
  error.value = ''
  summary.value = null
  submitted.value = null
  const params = { ...filters }
  try {
    const { data } = await api.get<Summary>('/research/probability-summary', { params })
    summary.value = data
    submitted.value = params
  } catch (reason: any) {
    error.value = typeof reason?.response?.data?.detail === 'string' ? reason.response.data.detail : '计算失败，请稍后重试。'
  } finally { loading.value = false }
}
async function download(type: 'data' | 'groups') {
  if (!submitted.value) return
  try {
    const { data } = await api.get<Blob>(`/research/probability-${type}.csv`, {
      params: submitted.value, responseType: 'blob',
    })
    const url = URL.createObjectURL(data)
    const a = document.createElement('a')
    a.href = url
    a.download = `${submitted.value.game}-${submitted.value.model}-probability-${type}.csv`
    a.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch { error.value = '无法下载概率表，请稍后重试。' }
}
</script>

<template>
  <div class="stack-xl">
    <section class="surface-panel">
      <h2>下一期概率估计</h2>
      <p>使用数据库中已开奖的数据，计算其后一期前四位的模型估计。</p>
      <el-form label-position="top" class="two-column" @submit.prevent="calculate">
        <el-form-item label="彩种"><el-select v-model="filters.game">
          <el-option label="7 星彩" value="qxc" /><el-option label="排列 5" value="p5" />
        </el-select></el-form-item>
        <el-form-item>
          <template #label>模型 <HelpPopover :title="modelName(filters.model)" :text="modelHelp[filters.model] ?? ''" /></template>
          <el-select v-model="filters.model">
            <el-option v-for="(text, name) in modelHelp" :key="name" :label="modelName(name)" :value="name">
              {{ modelName(name) }}<HelpPopover :title="modelName(name)" :text="text" />
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <el-button type="primary" :loading="loading" @click="calculate">计算概率</el-button>
      <el-alert v-if="error" :title="error" type="warning" show-icon :closable="false" />
    </section>
    <template v-if="summary">
      <section class="surface-panel">
        <h2>研究结论</h2>
        <p>数据截至 {{ summary.last_draw_date }}（第 {{ summary.last_issue }} 期），库中共有 {{ summary.draw_count }} 期。</p>
        <el-alert :title="summary.conclusion" type="info" show-icon :closable="false" />
        <p>若开奖独立且均匀，每个位置的每个数字为 {{ percent(summary.fair_position_probability, 0) }}，每个完整四位组合为 {{ percent(summary.fair_exact_probability, 2) }}。</p>
        <template v-if="summary.audit">
          <p>同模型样本外回测 {{ summary.audit.targets }} 期
            <template v-if="summary.audit.start && summary.audit.end"> · {{ summary.audit.start }} 至 {{ summary.audit.end }}</template>
            · Top {{ summary.audit.k }} <HelpPopover title="怎样看 Top-K" :text="researchHelp.topK" />
          </p>
          <el-table :data="summary.audit.metrics" stripe>
            <el-table-column label="候选空间"><template #default="s">{{ maskName(s.row.mask) }}</template></el-table-column>
            <el-table-column label="历史覆盖"><template #default="s">{{ s.row.hits }}/{{ s.row.n }} · {{ percent(s.row.hit_rate, 2) }}</template></el-table-column>
            <el-table-column label="随机基准"><template #default="s">{{ percent(s.row.baseline_probability, 2) }}</template></el-table-column>
            <el-table-column label="95% 区间"><template #default="s">{{ percent(s.row.wilson_low, 2) }} ～ {{ percent(s.row.wilson_high, 2) }}</template></el-table-column>
            <el-table-column label="多重校正"><template #default="s">{{ s.row.significant_after_bonferroni ? '待独立复验' : '未显示显著优势' }}</template></el-table-column>
          </el-table>
        </template>
      </section>
      <section class="surface-panel">
        <div class="section-heading">
          <h2>下一期 Top-K 组码 <HelpPopover title="组码怎么读" text="X 表示该位不限。各档从同一张概率榜截取，Top 3 包含 Top 1。若概率相同，组码按固定顺序显示，先后不代表优势。" /></h2>
          <div class="group-actions">
            <el-button type="primary" :disabled="!selectedRows.length" @click="copySelected">复制当前 {{ groupK }} 组码</el-button>
            <el-button @click="download('groups')">下载全部档位 CSV</el-button>
          </div>
        </div>
        <div class="two-column">
          <el-select v-model="groupMask" aria-label="候选空间">
            <el-option v-for="group in summary.groups" :key="group.mask" :label="maskName(group.mask)" :value="group.mask" />
          </el-select>
          <el-select v-model="groupK" aria-label="候选组数">
            <el-option v-for="level in selectedGroup?.levels" :key="level.k" :label="`Top ${level.k}`" :value="level.k" />
          </el-select>
        </div>
        <p v-if="selectedLevel">这 {{ selectedLevel.k }} 组的模型概率合计 {{ percent(selectedLevel.model_mass, 3) }}，同覆盖量随机基准 {{ percent(selectedLevel.baseline, 3) }}。</p>
        <el-table :data="selectedRows" stripe>
          <el-table-column prop="rank" label="排名" />
          <el-table-column label="组码"><template #default="s"><span class="number-code">{{ s.row.candidate }}</span></template></el-table-column>
          <el-table-column label="单组模型概率"><template #default="s">{{ percent(s.row.probability, 5) }}</template></el-table-column>
        </el-table>
      </section>
      <section class="surface-panel">
        <div class="section-heading"><h2>前四位数字概率</h2><el-button @click="download('data')">下载 10,000 组概率 CSV</el-button></div>
        <el-table :data="summary.positions" stripe>
          <el-table-column prop="digit" label="数字" />
          <el-table-column v-for="i in 4" :key="i" :label="`第 ${i} 位`">
            <template #default="s">{{ percent(s.row[`p${i}`], 3) }}</template>
          </el-table-column>
        </el-table>
      </section>
    </template>
    <el-dialog v-model="copyDialog" title="复制组码" width="min(420px, 92vw)" @opened="copyField?.select()">
      <p>浏览器未允许自动复制。请选择下方组码并复制。</p>
      <textarea ref="copyField" :value="copyBuffer" readonly rows="8" class="copy-field" aria-label="待复制的组码" />
    </el-dialog>
  </div>
</template>

<style scoped>
.group-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
.group-actions .el-button + .el-button { margin-left: 0; }
.copy-field { width: 100%; resize: vertical; font-family: monospace; }
</style>
