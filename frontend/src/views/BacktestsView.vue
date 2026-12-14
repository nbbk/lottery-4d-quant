<script setup lang="ts">
import HelpPopover from '@/components/HelpPopover.vue'
import { ensembleHelp, modelHelp, researchHelp } from '@/utils/help'
import { useRoute } from 'vue-router'
import { exactTiers } from '@/utils/tiers'
import { VideoPlay } from '@element-plus/icons-vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type BacktestJob, type BacktestResult, type BacktestResultList, type MetricRow } from '@/services/api'
import { dateTime, gameName, maskName, modelName, percent } from '@/utils/format'
import StatusTag from '@/components/StatusTag.vue'
import LiftChart from '@/components/LiftChart.vue'
import BacktestImageDialog from '@/components/BacktestImageDialog.vue'

function downloadSummary(job: BacktestJob) {
  if (!job.summary) return
  const file = new Blob([JSON.stringify({
    ...job.summary,
    game: job.game,
    model_name: job.model_name,
    parameters: job.parameters,
    k_values: job.k_values,
    min_train_size: job.min_train_size,
  }, null, 2)], { type: 'application/json' })
  download(file, `backtest-${job.id}.json`)
}

function download(file: Blob, filename: string) {
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const form = reactive({ game: 'p5', model_name: 'bayesian_position', min_train_size: 500, max_targets: 100 as number | undefined, alpha: 1, window: 0, half_life: 120, pair_alpha: 2, pair_weight: 0.2 })
const route = useRoute()
const backtestHelp: Record<string, string> = { ensemble: ensembleHelp, ...modelHelp }
const isEnsemble = computed(() => form.model_name === 'ensemble')
const fixedParameters = computed(() => isEnsemble.value || form.model_name === 'uniform')
watch(isEnsemble, (enabled) => {
  if (enabled && (!form.min_train_size || form.min_train_size < 100)) form.min_train_size = 100
})
if (route.query.model === 'ensemble') {
  form.model_name = 'ensemble'
  form.game = route.query.game === 'qxc' ? 'qxc' : 'p5'
  form.min_train_size = 100
}
const jobs = ref<BacktestJob[]>([])
const jobsLimit = 50
const jobsHasMore = ref(false)
const creating = ref(false)
const rerunning = ref(false)
const detail = ref<BacktestJob | null>(null)
const detailOpen = ref(false)
const selectedMask = ref('HT')
const results = ref<BacktestResult[]>([])
const resultsTotal = ref(0)
const resultsLoading = ref(false)
const resultsMask = ref('HT')
const resultsK = ref(1)
const resultTiers = computed(() => detail.value?.summary?.k_by_mask?.[resultsMask.value] ?? detail.value?.k_values ?? [])
watch(resultTiers, (tiers) => {
  if (tiers.length && !tiers.includes(resultsK.value)) resultsK.value = tiers.includes(9) ? 9 : tiers[0]
}, { flush: 'sync' })
const exporting = ref(false)
const imageOpen = ref(false)
watch(detailOpen, (open) => { if (!open) imageOpen.value = false })

async function downloadExcel(job: BacktestJob) {
  if (exporting.value) return
  const params = { summary_mask: selectedMask.value, mask: resultsMask.value, k: resultsK.value }
  exporting.value = true
  try {
    const { data } = await api.get<Blob>(`/backtests/${job.id}/export.xlsx`, {
      params, responseType: 'blob', timeout: 120000,
    })
    const name = ['回测', gameName(job.game), modelName(job.model_name), params.summary_mask,
      params.mask, `Top${params.k}`, job.id.slice(0, 8)].join('-')
    download(data, `${name}.xlsx`)
  } catch (error) {
    const body = (error as { response?: { data?: Blob } }).response?.data
    const info = body instanceof Blob ? await body.text().then(JSON.parse).catch(() => null) : null
    ElMessage.error(typeof info?.detail === 'string' ? info.detail : 'Excel 导出失败，请检查登录状态和网络后重试。')
  } finally {
    exporting.value = false
  }
}
const resultsHasMore = computed(() => results.value.length < resultsTotal.value)
const resultsJob = computed(() => detailOpen.value && detail.value?.status === 'succeeded' ? detail.value.id : null)
let resultRequest: AbortController | undefined
let timer: number | undefined
const chartRows = computed<MetricRow[]>(() => detail.value?.summary?.metrics.filter((r) => r.mask === selectedMask.value) ?? [])
const parameters = computed(() => {
  if (fixedParameters.value) return {}
  if (form.model_name === 'bayesian_position') return { alpha: form.alpha, window: form.window }
  if (form.model_name === 'decay_position') return { alpha: form.alpha, window: form.window, half_life: form.half_life }
  return { alpha: form.alpha, window: form.window, half_life: form.half_life, pair_alpha: form.pair_alpha, pair_weight: form.pair_weight }
})
async function load() {
  const { data } = await api.get<BacktestJob[]>('/backtests', { params: { limit: jobsLimit, offset: 0 } })
  jobs.value = data
  jobsHasMore.value = data.length === jobsLimit
  if (detail.value) detail.value = jobs.value.find((j) => j.id === detail.value?.id) ?? detail.value
}
async function loadMoreJobs() {
  const { data } = await api.get<BacktestJob[]>('/backtests', { params: { limit: jobsLimit, offset: jobs.value.length } })
  jobs.value = [...jobs.value, ...data]
  jobsHasMore.value = data.length === jobsLimit
}
async function rerun(job: BacktestJob) {
  rerunning.value = true
  try {
    await api.post(`/backtests/${job.id}/run-now`)
    ElMessage.success('回测任务已重新执行')
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '重跑失败，请稍后刷新查看状态') }
  finally { rerunning.value = false; await load() }
}
async function removeJob(job: BacktestJob) {
  if (!window.confirm('删除该回测任务及其结果？历史开奖数据会保留。')) return
  try {
    await api.delete(`/backtests/${job.id}`)
    if (detail.value?.id === job.id) detailOpen.value = false
    await load()
    ElMessage.success('回测任务已删除')
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '删除失败') }
}
async function loadResults(reset = false) {
  if (reset) {
    resultRequest?.abort()
    results.value = []
    resultsTotal.value = 0
    resultsLoading.value = false
  }
  const jobId = resultsJob.value
  if (!jobId || resultsLoading.value) return
  const request = new AbortController()
  resultRequest = request
  resultsLoading.value = true
  try {
    const { data } = await api.get<BacktestResultList>(`/backtests/${jobId}/results`, {
      signal: request.signal,
      params: { limit: 50, offset: results.value.length, mask: resultsMask.value, k: resultsK.value, newest: true },
    })
    if (request.signal.aborted) return
    resultsTotal.value = data.total
    results.value = [...results.value, ...data.items]
  } catch {
    if (!request.signal.aborted) ElMessage.error('无法读取回测明细，请重试。')
  } finally {
    if (resultRequest === request) resultsLoading.value = false
  }
}
watch([resultsJob, resultsMask, resultsK], () => { void loadResults(true) })
async function create() {
  creating.value = true
  try {
    await api.post('/backtests', { game: form.game, model_name: form.model_name, parameters: parameters.value, min_train_size: form.min_train_size, max_targets: form.max_targets ?? null, k_values: exactTiers })
    ElMessage.success('回测任务已进入队列')
    await load()
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '创建失败') }
  finally { creating.value = false }
}
function openDetail(job: BacktestJob) {
  detail.value = job
  selectedMask.value = 'HT'
  results.value = []
  resultsTotal.value = 0
  resultsMask.value = 'HT'
  resultsK.value = job.k_values[0] ?? 1
  detailOpen.value = true
}
onMounted(async () => { await load(); timer = window.setInterval(load, 3000) })
onBeforeUnmount(() => timer && window.clearInterval(timer))
</script>

<template>
  <div class="stack-xl">
    <section class="surface-panel">
      <div class="section-heading"><div><h2>创建滚动样本外回测</h2><p>每个目标期只使用它之前的历史数据；Worker不会偷看当期结果</p></div></div>
      <el-form label-position="top" class="backtest-form">
        <el-form-item label="彩种"><el-select v-model="form.game"><el-option label="排列5" value="p5" /><el-option label="7星彩" value="qxc" /></el-select></el-form-item>
        <el-form-item>
          <template #label>模型 <HelpPopover :title="modelName(form.model_name)" :text="backtestHelp[form.model_name] ?? ''" /></template>
          <el-select v-model="form.model_name">
            <el-option v-for="(text, name) in backtestHelp" :key="name" :label="modelName(name)" :value="name">
              <span>{{ modelName(name) }}</span><HelpPopover :title="modelName(name)" :text="text" />
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item><template #label>最小训练期数 <HelpPopover title="最小训练期数" :text="researchHelp.training" /></template><el-input-number v-model="form.min_train_size" :min="isEnsemble ? 100 : 30" :step="50" controls-position="right" /></el-form-item>
        <el-form-item label="最多评估期数"><el-input-number v-model="form.max_targets" :min="10" :step="100" controls-position="right" /><small>先用 100 期试跑，留空使用系统上限</small></el-form-item>
        <el-form-item v-if="!fixedParameters" label="平滑 α"><el-input-number v-model="form.alpha" :min="0.01" :step="0.25" controls-position="right" /></el-form-item>
        <el-form-item v-if="!fixedParameters"><template #label>训练窗口 <HelpPopover title="训练窗口" :text="researchHelp.window" /></template><el-input-number v-model="form.window" :min="0" :step="30" controls-position="right" /><small>0表示全部历史</small></el-form-item>
        <el-form-item v-if="['decay_position','pairwise_bayesian'].includes(form.model_name)"><template #label>半衰期 <HelpPopover title="半衰期" :text="researchHelp.halfLife" /></template><el-input-number v-model="form.half_life" :min="1" :step="30" controls-position="right" /></el-form-item>
        <el-form-item v-if="form.model_name === 'pairwise_bayesian'"><template #label>联合权重 <HelpPopover title="联合权重" :text="researchHelp.pairWeight" /></template><el-input-number v-model="form.pair_weight" :min="0" :max="1" :step="0.05" controls-position="right" /></el-form-item>
        <el-form-item class="form-action"><el-button type="primary" :loading="creating" :icon="VideoPlay" @click="create">开始回测</el-button></el-form-item>
      </el-form>
      <el-alert v-if="isEnsemble" title="与「下一期概率」使用相同算法" :description="ensembleHelp" type="info" :closable="false" show-icon />
    </section>

    <section class="surface-panel">
      <div class="section-heading"><div><h2>任务记录</h2><p>所有定位支持 1、3、6、9、18、36、72 组。三字定位另有 128、256、512 组，四字定位另有 128、256、512、1024 组。</p></div></div>
      <el-table :data="jobs" stripe @row-click="openDetail">
        <el-table-column label="彩种" width="90"><template #default="s">{{ gameName(s.row.game) }}</template></el-table-column>
        <el-table-column label="模型" min-width="170"><template #default="s">{{ modelName(s.row.model_name) }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="s"><StatusTag :status="s.row.status" /></template></el-table-column>
        <el-table-column label="进度" min-width="180"><template #default="s"><el-progress v-if="s.row.progress_total" :percentage="Math.round(s.row.progress_current / s.row.progress_total * 100)" :stroke-width="7" /><span v-else>等待Worker</span></template></el-table-column>
        <el-table-column label="结论" min-width="300" show-overflow-tooltip><template #default="s">{{ s.row.summary?.conclusion ?? s.row.error_message ?? '—' }}</template></el-table-column>
        <el-table-column label="创建时间" min-width="170"><template #default="s">{{ dateTime(s.row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="150"><template #default="s">
          <el-button v-if="s.row.status === 'failed'" size="small" :loading="rerunning" @click.stop="rerun(s.row)">重跑</el-button>
          <el-button v-if="['failed', 'succeeded'].includes(s.row.status)" size="small" type="danger" plain @click.stop="removeJob(s.row)">删除</el-button>
        </template></el-table-column>
      </el-table>
      <div v-if="jobsHasMore" class="pagination-row"><el-button @click="loadMoreJobs">加载更多</el-button></div>
    </section>
  </div>

  <el-drawer v-model="detailOpen" title="回测审计结果" size="78%">
    <template v-if="detail">
      <div class="detail-summary">
        <div><span>彩种</span><strong>{{ gameName(detail.game) }}</strong></div><div><span>模型</span><strong>{{ modelName(detail.model_name) }}</strong></div><div><span>状态</span><StatusTag :status="detail.status" /></div><div><span>评估期数</span><strong>{{ detail.summary?.evaluated_targets ?? detail.progress_total }}</strong></div>
      </div>
      <el-alert v-if="detail.summary" :title="detail.summary.conclusion" :type="detail.summary.confirmed_signal_count ? 'warning' : 'info'" show-icon :closable="false" />
      <p v-if="detail.summary?.target_start && detail.summary?.target_end">回测日期 {{ detail.summary.target_start }} 至 {{ detail.summary.target_end }} · 明细按最新期优先</p>
      <el-button v-if="detail.summary" @click="downloadSummary(detail)">导出汇总 JSON</el-button>
      <el-alert v-if="detail.status === 'failed'" :title="detail.error_message ?? '任务失败'" type="error" show-icon :closable="false" />
      <div v-if="detail.status === 'failed'" style="margin: 12px 0"><el-button type="primary" :loading="rerunning" @click="rerun(detail)">重跑该任务</el-button></div>
      <template v-if="detail.summary">
        <el-alert v-if="!detail.summary.metrics.some(m => m.mask === 'T123' && m.k === 512)" type="info" :closable="false" title="本任务按原档位展示。新建回测可查看三字定位至 Top 512、四字定位至 Top 1024 的结果。" />
        <div class="mask-switch"><el-radio-group v-model="selectedMask" size="small"><el-radio-button v-for="mask in ['HT','T123','T124','T134','T234','EXACT4']" :key="mask" :value="mask">{{ mask }}</el-radio-button></el-radio-group><span>{{ maskName(selectedMask) }}</span></div>
        <LiftChart :rows="chartRows" />
        <el-table :data="chartRows" stripe>
          <el-table-column prop="k" label="Top-K" width="80" />
          <el-table-column label="命中率" width="100"><template #default="s">{{ percent(s.row.hit_rate, 3) }}</template></el-table-column>
          <el-table-column label="随机基准" width="100"><template #default="s">{{ percent(s.row.baseline_probability, 3) }}</template></el-table-column>
          <el-table-column label="绝对提升" width="110"><template #default="s"><span :class="s.row.absolute_lift > 0 ? 'positive' : 'negative'">{{ percent(s.row.absolute_lift, 3) }}</span></template></el-table-column>
          <el-table-column label="相对Lift" width="100"><template #default="s">{{ s.row.relative_lift?.toFixed(4) ?? '—' }}</template></el-table-column>
          <el-table-column label="95%区间" min-width="160"><template #default="s">{{ percent(s.row.wilson_low, 2) }} – {{ percent(s.row.wilson_high, 2) }}</template></el-table-column>
          <el-table-column label="单侧P值" width="120"><template #default="s">{{ s.row.p_value_one_sided.toExponential(2) }}</template></el-table-column>
          <el-table-column label="校正后显著" width="120"><template #default="s"><el-tag :type="s.row.significant_after_bonferroni ? 'warning' : 'info'" effect="plain">{{ s.row.significant_after_bonferroni ? '需复验' : '否' }}</el-tag></template></el-table-column>
          <el-table-column prop="max_miss_streak" label="最大连续未中" width="130" />
          <el-table-column label="真实平均排名" min-width="130"><template #default="s">{{ s.row.mean_actual_rank.toFixed(1) }}</template></el-table-column>
        </el-table>
      </template>
      <template v-if="detail.status === 'succeeded'">
        <div class="section-heading result-heading">
          <div><h2>逐期结果</h2><p>当前筛选已加载 {{ results.length }} / 共 {{ resultsTotal }} 条</p></div>
          <div v-if="detail.summary">
            <el-button :loading="exporting" @click="downloadExcel(detail)">导出 Excel</el-button>
            <el-button type="primary" @click="imageOpen = true">生成图片</el-button>
          </div>
        </div>
        <div class="mask-switch"><el-radio-group v-model="resultsMask" size="small"><el-radio-button v-for="mask in ['HT','T123','T124','T134','T234','EXACT4']" :key="mask" :value="mask">{{ mask }}</el-radio-button></el-radio-group><el-select v-model="resultsK" style="width: 140px"><el-option v-for="k in resultTiers" :key="k" :label="`Top ${k}`" :value="k" /></el-select><span>{{ maskName(resultsMask) }}</span></div>
        <p>Excel 包含 {{ selectedMask }} 各档汇总、{{ resultsMask }} Top {{ resultsK }} 全部期次和各定位命中率排名，无需加载更多。</p>
        <p>每行是一期开奖结果。实际排名 ≤ Top-K 就算覆盖。<HelpPopover title="怎样看逐期结果" :text="researchHelp.topK" /></p>
        <el-table v-loading="resultsLoading" :data="results" stripe max-height="480">
          <el-table-column prop="target_issue" label="目标期" width="110" />
          <el-table-column prop="target_date" label="日期" width="120" />
          <el-table-column prop="market" label="市场" width="100" />
          <el-table-column label="命中" width="100" align="center"><template #default="s">
            <strong class="result-hit" :class="{ missed: !s.row.hit }">{{ s.row.hit ? '✓ 命中' : '× 未中' }}</strong>
          </template></el-table-column>
          <el-table-column prop="actual_candidate" label="实际组合" width="120" align="center"><template #default="s">
            <strong class="result-code">{{ s.row.actual_candidate }}</strong>
          </template></el-table-column>
          <el-table-column prop="actual_rank" label="实际排名" width="110" align="center"><template #default="s">
            <strong class="result-rank">{{ s.row.actual_rank }}</strong>
          </template></el-table-column>
          <el-table-column label="随机基准" width="110"><template #default="s">{{ percent(s.row.baseline_probability, 3) }}</template></el-table-column>
          <el-table-column label="选中概率质量" width="130"><template #default="s">{{ percent(s.row.selected_probability_mass, 3) }}</template></el-table-column>
        </el-table>
        <div v-if="resultsHasMore" class="pagination-row"><el-button :loading="resultsLoading" @click="loadResults()">加载更多逐期结果</el-button></div>
        <el-empty v-if="!resultsLoading && results.length === 0" description="所选候选空间和 Top-K 暂无逐期结果" />
      </template>
      <el-empty v-if="!detail.summary && detail.status !== 'failed'" description="任务尚未完成" />
    </template>
  </el-drawer>
  <BacktestImageDialog v-if="imageOpen && detail?.summary" :job="detail" :initial-mask="resultsMask" :initial-k="resultsK" @close="imageOpen = false" />
</template>

<style scoped>
.result-heading, .mask-switch { flex-wrap: wrap; gap: 10px; }
.result-hit, .result-code { display: inline-block; padding: 2px 9px; border-radius: 6px; }
.result-hit { background: #d8f7e9; color: #057456; }
.result-hit.missed { background: #ffe8e3; color: #b13528; }
.result-code { background: #eaf2ff; color: #1b52c5; font: bold 16px/23px monospace; letter-spacing: 2px; }
.result-rank { color: #6142b9; font-size: 17px; font-variant-numeric: tabular-nums; }
</style>
