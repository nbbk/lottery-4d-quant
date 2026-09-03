<script setup lang="ts">
import { VideoPlay } from '@element-plus/icons-vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type BacktestJob, type MetricRow } from '@/services/api'
import { dateTime, gameName, maskName, modelName, percent } from '@/utils/format'
import StatusTag from '@/components/StatusTag.vue'
import LiftChart from '@/components/LiftChart.vue'

const form = reactive({ game: 'p5', model_name: 'bayesian_position', min_train_size: 500, max_targets: 1000 as number | undefined, alpha: 1, window: 0, half_life: 120, pair_alpha: 2, pair_weight: 0.2 })
const jobs = ref<BacktestJob[]>([])
const creating = ref(false)
const detail = ref<BacktestJob | null>(null)
const detailOpen = ref(false)
const selectedMask = ref('HT')
let timer: number | undefined
const chartRows = computed<MetricRow[]>(() => detail.value?.summary?.metrics.filter((r) => r.mask === selectedMask.value) ?? [])
const parameters = computed(() => {
  if (form.model_name === 'uniform') return {}
  if (form.model_name === 'bayesian_position') return { alpha: form.alpha, window: form.window }
  if (form.model_name === 'decay_position') return { alpha: form.alpha, window: form.window, half_life: form.half_life }
  return { alpha: form.alpha, window: form.window, half_life: form.half_life, pair_alpha: form.pair_alpha, pair_weight: form.pair_weight }
})
async function load() { jobs.value = (await api.get<BacktestJob[]>('/backtests')).data; if (detail.value) detail.value = jobs.value.find((j) => j.id === detail.value?.id) ?? detail.value }
async function create() {
  creating.value = true
  try {
    await api.post('/backtests', { game: form.game, model_name: form.model_name, parameters: parameters.value, min_train_size: form.min_train_size, max_targets: form.max_targets ?? null, k_values: [1, 3, 6, 9, 18, 36, 72] })
    ElMessage.success('回测任务已进入队列')
    await load()
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '创建失败') }
  finally { creating.value = false }
}
function openDetail(job: BacktestJob) { detail.value = job; selectedMask.value = 'HT'; detailOpen.value = true }
onMounted(async () => { await load(); timer = window.setInterval(load, 3000) })
onBeforeUnmount(() => timer && window.clearInterval(timer))
</script>

<template>
  <div class="stack-xl">
    <section class="surface-panel">
      <div class="section-heading"><div><h2>创建滚动样本外回测</h2><p>每个目标期只使用它之前的历史数据；Worker不会偷看当期结果</p></div></div>
      <el-form label-position="top" class="backtest-form">
        <el-form-item label="彩种"><el-select v-model="form.game"><el-option label="排列5" value="p5" /><el-option label="7星彩" value="qxc" /></el-select></el-form-item>
        <el-form-item label="模型"><el-select v-model="form.model_name"><el-option label="均匀随机基准" value="uniform" /><el-option label="位置贝叶斯" value="bayesian_position" /><el-option label="指数衰减位置" value="decay_position" /><el-option label="两位联合贝叶斯" value="pairwise_bayesian" /></el-select></el-form-item>
        <el-form-item label="最小训练期数"><el-input-number v-model="form.min_train_size" :min="30" :step="50" controls-position="right" /></el-form-item>
        <el-form-item label="最多评估期数"><el-input-number v-model="form.max_targets" :min="10" :step="100" controls-position="right" /><small>先用1000期快速验证，留空则跑全部</small></el-form-item>
        <el-form-item v-if="form.model_name !== 'uniform'" label="平滑 α"><el-input-number v-model="form.alpha" :min="0.01" :step="0.25" controls-position="right" /></el-form-item>
        <el-form-item v-if="form.model_name !== 'uniform'" label="训练窗口"><el-input-number v-model="form.window" :min="0" :step="30" controls-position="right" /><small>0表示全部历史</small></el-form-item>
        <el-form-item v-if="['decay_position','pairwise_bayesian'].includes(form.model_name)" label="半衰期"><el-input-number v-model="form.half_life" :min="1" :step="30" controls-position="right" /></el-form-item>
        <el-form-item v-if="form.model_name === 'pairwise_bayesian'" label="联合权重"><el-input-number v-model="form.pair_weight" :min="0" :max="1" :step="0.05" controls-position="right" /></el-form-item>
        <el-form-item class="form-action"><el-button type="primary" :loading="creating" :icon="VideoPlay" @click="create">开始回测</el-button></el-form-item>
      </el-form>
    </section>

    <section class="surface-panel">
      <div class="section-heading"><div><h2>任务记录</h2><p>固定层级：72 / 36 / 18 / 9 / 6 / 3 / 1</p></div></div>
      <el-table :data="jobs" stripe @row-click="openDetail">
        <el-table-column label="彩种" width="90"><template #default="s">{{ gameName(s.row.game) }}</template></el-table-column>
        <el-table-column label="模型" min-width="170"><template #default="s">{{ modelName(s.row.model_name) }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="s"><StatusTag :status="s.row.status" /></template></el-table-column>
        <el-table-column label="进度" min-width="180"><template #default="s"><el-progress v-if="s.row.progress_total" :percentage="Math.round(s.row.progress_current / s.row.progress_total * 100)" :stroke-width="7" /><span v-else>等待Worker</span></template></el-table-column>
        <el-table-column label="结论" min-width="300" show-overflow-tooltip><template #default="s">{{ s.row.summary?.conclusion ?? s.row.error_message ?? '—' }}</template></el-table-column>
        <el-table-column label="创建时间" min-width="170"><template #default="s">{{ dateTime(s.row.created_at) }}</template></el-table-column>
      </el-table>
    </section>
  </div>

  <el-drawer v-model="detailOpen" title="回测审计结果" size="78%">
    <template v-if="detail">
      <div class="detail-summary">
        <div><span>彩种</span><strong>{{ gameName(detail.game) }}</strong></div><div><span>模型</span><strong>{{ modelName(detail.model_name) }}</strong></div><div><span>状态</span><StatusTag :status="detail.status" /></div><div><span>评估期数</span><strong>{{ detail.summary?.evaluated_targets ?? detail.progress_total }}</strong></div>
      </div>
      <el-alert v-if="detail.summary" :title="detail.summary.conclusion" :type="detail.summary.confirmed_signal_count ? 'warning' : 'info'" show-icon :closable="false" />
      <template v-if="detail.summary">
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
      <el-empty v-else description="任务尚未完成" />
    </template>
  </el-drawer>
</template>
