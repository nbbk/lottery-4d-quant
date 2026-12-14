<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { rememberCodes, sendRanking } from '@/utils/recentCodes'
import { api, type MetricRow } from '@/services/api'
import { gameName, maskName, modelName, percent } from '@/utils/format'
import { ensembleHelp, modelHelp, researchHelp } from '@/utils/help'
import HelpPopover from '@/components/HelpPopover.vue'
import { compactCodes } from '@/utils/compactCodes'
import { tiersFor } from '@/utils/tiers'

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
    component_lists?: Record<string, string[]>
    scores?: Record<string, Record<string, number>>
    levels: Array<{ k: number; model_mass: number; baseline: number }>
  }>
  audit: null | { job_id: string; k: number; targets: number; start?: string; end?: string; metrics: MetricRow[] }
  ensemble_history?: Record<string, Record<number, Array<{ n: number; hits: Record<string, number> }>>> | null
}

interface ModelRecommendations {
  targets: number
  min_draws?: number
  start?: string
  end?: string
  rankings: Record<string, Record<number, Array<{ model: string; hits: number }>>>
}

const masks = ['HT', 'T123', 'T124', 'T134', 'T234', 'EXACT4']
const filters = reactive({ game: 'qxc', model: 'bayesian_position' })
const summary = ref<Summary | null>(null)
const submitted = ref<typeof filters | null>(null)
const loading = ref(false)
const error = ref('')
const groupMask = ref('HT')
const groupK = ref(9)
const groupSizes = computed(() => tiersFor(groupMask.value))
watch(groupSizes, (sizes) => {
  if (!sizes.includes(groupK.value)) groupK.value = 9
})
const listSource = ref('ensemble')
const components = Object.keys(modelHelp)
const selectedGroup = computed(() => summary.value?.groups.find((group) => group.mask === groupMask.value))
const router = useRouter()
const ranking = computed(() => selectedGroup.value?.component_lists?.[listSource.value]
  ?? selectedGroup.value?.ranking.map(row => row.candidate) ?? [])
function openExclusion() {
  if (!submitted.value || !summary.value || !ranking.value.length) return
  const model = listSource.value === 'ensemble' ? submitted.value.model : listSource.value
  const title = [gameName(submitted.value.game), modelName(model), maskName(groupMask.value),
    '数据截至第 ' + summary.value.last_issue + ' 期'].join(' · ')
  sendRanking(title, ranking.value)
  router.push({ name: 'exclude' })
}
const selectedLevel = computed(() => selectedGroup.value?.levels.find((level) => level.k === groupK.value))
const selectedRows = computed(() => {
  const group = selectedGroup.value
  const source = group?.component_lists?.[listSource.value]
  if (!source || !group?.scores) return group?.ranking.slice(0, groupK.value) ?? []
  const scores = group.scores
  return source.slice(0, groupK.value).map((candidate, i) => ({
    candidate, rank: i + 1,
    probability: components.reduce((sum, model) => sum + scores[candidate][model], 0) / components.length,
  }))
})
const rankPage = ref(1)
const pageSize = 100
watch([selectedRows, groupK, groupMask, listSource], () => { rankPage.value = 1 })
const visibleRows = computed(() => selectedRows.value.slice((rankPage.value - 1) * pageSize, rankPage.value * pageSize))
const historicalWindows = computed(() => summary.value?.ensemble_history?.[groupMask.value]?.[groupK.value] ?? [])
const combinedMass = computed(() => selectedRows.value.reduce((sum, row) => sum + row.probability, 0))
const copyDialog = ref(false)
const copyBuffer = ref('')
const copyField = ref<HTMLTextAreaElement | null>(null)
const modelReport = ref<ModelRecommendations | null>(null)
const recommendationError = ref(false)

const recommendation = computed(() => {
  const report = modelReport.value
  const models = report?.rankings[groupMask.value]?.[groupK.value]
  if (!report?.targets || !models?.length) return null
  const best = models[0].hits
  const next = models.find(({ hits }) => hits < best)?.hits
  const namesAt = (hits: number) => models
    .filter((model) => model.hits === hits)
    .map((model) => modelName(model.model))
    .join('、')
  return {
    primary: best ? `${namesAt(best)}（${percent(best / report.targets, 1)}）` : '',
    secondary: next ? `${namesAt(next)}（${percent(next / report.targets, 1)}）` : '',
  }
})

watch(() => filters.game, async (game, _previous, onCleanup) => {
  const request = new AbortController()
  onCleanup(() => request.abort())
  modelReport.value = null
  recommendationError.value = false
  try {
    const { data } = await api.get<ModelRecommendations>('/research/model-recommendations', {
      params: { game }, signal: request.signal,
    })
    if (!request.signal.aborted) modelReport.value = data
  } catch {
    if (!request.signal.aborted) recommendationError.value = true
  }
}, { immediate: true })

async function copySelected(compact = false) {
  const candidates = selectedRows.value.map((row) => row.candidate)
  if (!candidates.length) return
  rememberCodes([submitted.value?.game, summary.value?.last_issue, groupMask.value].join('/'), candidates)
  const text = compact ? compactCodes(candidates) : candidates.join('\n')
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`已${compact ? '合并' : ''}复制 ${candidates.length} 组码`)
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
    listSource.value = 'ensemble'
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
          <template #label>模型 <HelpPopover :title="modelName(filters.model)" :text="modelHelp[filters.model] ?? ensembleHelp" /></template>
          <el-select v-model="filters.model">
            <el-option :label="modelName('ensemble')" value="ensemble" />
            <el-option v-for="(text, name) in modelHelp" :key="name" :label="modelName(name)" :value="name">
              {{ modelName(name) }}<HelpPopover :title="modelName(name)" :text="text" />
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="定位方式">
          <el-select v-model="groupMask" aria-label="候选空间">
            <el-option v-for="mask in masks" :key="mask" :label="maskName(mask)" :value="mask" />
          </el-select>
        </el-form-item>
        <el-form-item label="候选组数">
          <el-select v-model="groupK" aria-label="候选组数">
            <el-option v-for="k in groupSizes" :key="k" :label="`Top ${k}`" :value="k" />
          </el-select>
        </el-form-item>
      </el-form>
      <div class="recommendation" role="status">
        <strong>{{ gameName(filters.game) }} · {{ maskName(groupMask) }} · {{ groupK }} 组模型建议</strong>
        <template v-if="recommendation">
          <p v-if="recommendation.primary">
            <b>优先</b> {{ recommendation.primary }}
            <template v-if="recommendation.secondary"> · <b>其次</b> {{ recommendation.secondary }}</template>
          </p>
          <p v-else>四种模型在这档回测中均为 0 次命中。</p>
          <p>{{ modelReport?.start }} 至 {{ modelReport?.end }} · 最近 {{ modelReport?.targets }} 期 · 默认参数逐期实测</p>
        </template>
        <p v-else-if="recommendationError">模型建议加载失败，请刷新页面重试。</p>
        <p v-else-if="modelReport">至少需要 {{ modelReport.min_draws }} 期历史数据，请先同步或导入开奖数据。</p>
        <p v-else>正在计算各模型的历史命中率…</p>
      </div>
      <el-button type="primary" :loading="loading" @click="calculate">计算概率</el-button>
      <el-alert v-if="error" :title="error" type="warning" show-icon :closable="false" />
    </section>
    <template v-if="summary">
      <section class="surface-panel">
        <h2>研究结论 · {{ gameName(submitted?.game ?? '') }} · {{ modelName(submitted?.model ?? '') }}</h2>
        <p>数据截至 {{ summary.last_draw_date }}（第 {{ summary.last_issue }} 期），库中共有 {{ summary.draw_count }} 期。</p>
        <el-alert :title="summary.conclusion" type="info" show-icon :closable="false" />
        <p v-if="submitted?.model === 'ensemble'">
          <RouterLink :to="{ path: '/backtests', query: { game: submitted.game, model: 'ensemble' } }">用本彩种和综合四种模型做滚动回测</RouterLink>
        </p>
        <p>若开奖独立且均匀，每个位置的每个数字为 {{ percent(summary.fair_position_probability, 0) }}，每个完整四位组合为 {{ percent(summary.fair_exact_probability, 2) }}。</p>
        <template v-if="summary.audit">
          <p>最近一次成功的同模型样本外回测 {{ summary.audit.targets }} 期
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
            <el-button type="primary" :disabled="!selectedRows.length" @click="copySelected()">复制当前 {{ groupK }} 组码</el-button>
            <el-button :disabled="!selectedRows.length" @click="copySelected(true)">合并复制</el-button>
            <el-button type="primary" plain :disabled="!ranking.length" @click="openExclusion">按排名排除（前 {{ ranking.length }} 组）</el-button>
            <el-button @click="download('groups')">{{ summary.ensemble_history ? '下载综合榜全部档位 CSV' : '下载全部档位 CSV' }}</el-button>
          </div>
        </div>
        <el-select v-if="summary.ensemble_history" v-model="listSource" aria-label="查看候选榜" style="max-width: 240px">
          <el-option v-for="m in ['ensemble', ...components]" :key="m" :label="modelName(m)" :value="m" />
        </el-select>
        <p v-if="selectedLevel">{{ maskName(groupMask) }} · 这 {{ selectedLevel.k }} 组的{{ summary.ensemble_history ? '综合估计' : '模型' }}概率合计 {{ percent(combinedMass, 3) }}，同覆盖量随机基准 {{ percent(selectedLevel.baseline, 3) }}。</p>
        <div v-if="selectedRows.length > pageSize" class="group-actions">
          <el-pagination v-model:current-page="rankPage" :page-size="pageSize" :total="selectedRows.length" layout="prev, pager, next" :pager-count="5" />
          <span>每页 100 组，复制包含所选全部 {{ selectedRows.length }} 组。</span>
        </div>
        <el-table :data="visibleRows" stripe max-height="560">
          <el-table-column prop="rank" label="排名" />
          <el-table-column label="组码"><template #default="s"><span class="number-code">{{ s.row.candidate }}</span></template></el-table-column>
          <el-table-column :label="summary.ensemble_history ? '综合估计概率' : '单组模型概率'"><template #default="s">{{ percent(s.row.probability, 5) }}</template></el-table-column>
          <template v-if="selectedGroup?.scores">
            <el-table-column v-for="m in components" :key="m" :label="modelName(m)">
              <template #default="s">{{ percent(selectedGroup!.scores![s.row.candidate][m], 5) }}</template>
            </el-table-column>
          </template>
        </el-table>
        <template v-if="summary.ensemble_history">
          <h3>各榜前 {{ groupK }} 组的历史实测命中率</h3>
          <el-table v-if="historicalWindows.length" :data="historicalWindows" stripe>
            <el-table-column label="观察窗口"><template #default="s">最近 {{ s.row.n }} 期</template></el-table-column>
            <el-table-column v-for="m in ['ensemble', ...components]" :key="m" :label="modelName(m)">
              <template #default="s">{{ s.row.hits[m] }}/{{ s.row.n }} · {{ percent(s.row.hits[m] / s.row.n, 1) }}</template>
            </el-table-column>
          </el-table>
          <p v-else>前 100 期用于训练，积累至少 5 个后续评估期后显示实测值。</p>
        </template>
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
.recommendation { margin-bottom: 16px; padding: 12px 16px; border: 1px solid #dce7ff; border-radius: 10px; background: #eef4ff; font-size: 14px; }
.recommendation p { margin: 4px 0 0; color: #52617a; line-height: 1.6; }
.copy-field { width: 100%; resize: vertical; font-family: monospace; }
</style>
