<script setup lang="ts">
import HelpPopover from '@/components/HelpPopover.vue'
import { modelHelp, researchHelp } from '@/utils/help'
import { Search } from '@element-plus/icons-vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type ModelRunSummary, type ReplayResult } from '@/services/api'
import { dateTime, gameName, maskName, modelName, percent } from '@/utils/format'
import { exactTiers } from '@/utils/tiers'

const form = reactive({ game: 'p5', target_issue: '', model_name: 'bayesian_position', min_train_size: 100, alpha: 1, window: 0, half_life: 120, pair_alpha: 2, pair_weight: 0.2 })
const issues = ref<Array<{ issue: string; draw_date: string }>>([])
const running = ref(false)
const result = ref<ReplayResult | null>(null)
const historyRuns = ref<ModelRunSummary[]>([])
const historyLoading = ref(false)
const historyHasMore = ref(false)
const activeMask = ref('HT')
const activeMarket = computed(() => result.value?.markets.find((market) => market.mask === activeMask.value) ?? null)
const parameters = computed(() => {
  if (form.model_name === 'uniform') return {}
  if (form.model_name === 'bayesian_position') return { alpha: form.alpha, window: form.window }
  if (form.model_name === 'decay_position') return { alpha: form.alpha, window: form.window, half_life: form.half_life }
  return { alpha: form.alpha, window: form.window, half_life: form.half_life, pair_alpha: form.pair_alpha, pair_weight: form.pair_weight }
})
async function loadIssues() {
  issues.value = (await api.get('/draws/issues', { params: { game: form.game, limit: 2000 } })).data
  form.target_issue = issues.value.find((_, index) => index >= 10)?.issue ?? issues.value[0]?.issue ?? ''
  result.value = null
}
async function loadHistory(reset = true) {
  historyLoading.value = true
  try {
    const offset = reset ? 0 : historyRuns.value.length
    const { data } = await api.get<ModelRunSummary[]>('/research/runs', { params: { limit: 30, offset } })
    historyRuns.value = reset ? data : [...historyRuns.value, ...data]
    historyHasMore.value = data.length === 30
  } finally { historyLoading.value = false }
}
async function viewRun(run: ModelRunSummary) {
  try {
    result.value = (await api.get<ReplayResult>(`/research/runs/${run.id}`)).data
    activeMask.value = 'HT'
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '加载历史回放失败') }
}
async function run() {
  if (!form.target_issue) return ElMessage.warning('请先同步数据并选择历史期号')
  running.value = true
  try {
    result.value = (await api.post<ReplayResult>('/research/replay', { ...form, parameters: parameters.value, k_values: exactTiers })).data
    activeMask.value = 'HT'
    await loadHistory()
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '历史回放失败') }
  finally { running.value = false }
}
watch(() => form.game, loadIssues)
onMounted(async () => { await Promise.all([loadIssues(), loadHistory()]) })
</script>

<template>
  <div class="stack-xl">
    <section class="surface-panel">
      <div class="section-heading"><div><h2>选择已经开奖的历史期次</h2><p>系统在目标期前截断数据，生成榜单后再与已知结果比较</p></div></div>
      <el-form label-position="top" class="replay-form">
        <el-form-item label="彩种"><el-select v-model="form.game"><el-option label="排列5" value="p5" /><el-option label="7星彩" value="qxc" /></el-select></el-form-item>
        <el-form-item label="目标历史期号"><el-select v-model="form.target_issue" filterable><el-option v-for="item in issues" :key="item.issue" :label="`${item.issue} · ${item.draw_date}`" :value="item.issue" /></el-select></el-form-item>
        <el-form-item>
          <template #label>模型 <HelpPopover :title="modelName(form.model_name)" :text="modelHelp[form.model_name] ?? ''" /></template>
          <el-select v-model="form.model_name">
            <el-option v-for="(text, name) in modelHelp" :key="name" :label="modelName(name)" :value="name">
              <span>{{ modelName(name) }}</span><HelpPopover :title="modelName(name)" :text="text" />
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item><template #label>最小训练期数 <HelpPopover title="最小训练期数" :text="researchHelp.training" /></template><el-input-number v-model="form.min_train_size" :min="30" :step="50" controls-position="right" /></el-form-item>
        <el-form-item v-if="form.model_name !== 'uniform'" label="平滑 α"><el-input-number v-model="form.alpha" :min="0.01" :step="0.25" /></el-form-item>
        <el-form-item v-if="form.model_name !== 'uniform'"><template #label>训练窗口 <HelpPopover title="训练窗口" :text="researchHelp.window" /></template><el-input-number v-model="form.window" :min="0" :step="30" /></el-form-item>
        <el-form-item v-if="['decay_position','pairwise_bayesian'].includes(form.model_name)"><template #label>半衰期 <HelpPopover title="半衰期" :text="researchHelp.halfLife" /></template><el-input-number v-model="form.half_life" :min="1" :step="30" /></el-form-item>
        <el-form-item class="form-action"><el-button type="primary" :loading="running" :icon="Search" @click="run">运行历史回放</el-button></el-form-item>
      </el-form>
    </section>

    <template v-if="result">
      <section class="replay-hero">
        <div><span>目标期 {{ result.target_issue }} · {{ result.target_date }}</span><h2>{{ result.actual_four }}</h2><p>该期实际前四位</p></div>
        <div class="replay-meta"><div><span>模型</span><strong>{{ modelName(result.model_name) }}</strong></div><div><span>训练范围</span><strong>{{ result.train_start_issue }} → {{ result.train_end_issue }}</strong></div><div><span>训练样本</span><strong>{{ result.train_size }} 期</strong></div><div><span>回放编号</span><strong>{{ result.run_id.slice(0, 8) }}</strong></div></div>
      </section>
      <el-alert :title="result.warning" type="warning" show-icon :closable="false" />
      <section class="surface-panel">
        <el-tabs v-model="activeMask">
          <el-tab-pane v-for="market in result.markets" :key="market.mask" :name="market.mask" :label="market.mask" />
        </el-tabs>
        <template v-if="activeMarket">
          <div class="market-header"><div><h2>{{ maskName(activeMarket.mask) }}</h2><p>候选空间 {{ activeMarket.candidate_space }} 组</p></div><div class="actual-rank"><span>真实组合</span><strong>{{ activeMarket.actual_candidate }}</strong><small>模型排名 #{{ activeMarket.actual_rank }}</small></div></div>
          <div class="k-grid">
            <div v-for="k in Object.keys(activeMarket.hit_by_k)" :key="k" :class="['k-card', activeMarket.hit_by_k[String(k)] ? 'hit' : 'miss']">
              <span>Top {{ k }}</span><strong>{{ activeMarket.hit_by_k[String(k)] ? '覆盖' : '未覆盖' }}</strong><small>随机基准 {{ percent(activeMarket.baseline_by_k[String(k)], 2) }}</small><small>模型概率质量 {{ percent(activeMarket.selected_mass_by_k[String(k)], 2) }}</small>
            </div>
          </div>
          <el-table :data="activeMarket.ranking" stripe max-height="560">
            <el-table-column prop="rank" label="排名" width="90" />
            <el-table-column label="候选组合" min-width="160"><template #default="s"><span class="number-code">{{ s.row.candidate }}</span></template></el-table-column>
            <el-table-column label="模型概率" min-width="180"><template #default="s">{{ percent(s.row.probability, 5) }}</template></el-table-column>
            <el-table-column label="相对均匀基准" min-width="180"><template #default="s">{{ (s.row.probability * activeMarket.candidate_space).toFixed(4) }}×</template></el-table-column>
          </el-table>
        </template>
      </section>
    </template>
    <section v-else class="empty-research"><el-icon><Clock /></el-icon><h3>尚未运行历史回放</h3><p>这里只允许选择已经存在于数据库中的开奖期号，不提供未来期榜单。</p></section>

    <section class="surface-panel">
      <div class="section-heading"><div><h2>历史回放</h2><p>按生成时间倒序；点一条可重新加载该次回放结果，刷新页面不再丢失</p></div></div>
      <el-table v-loading="historyLoading" :data="historyRuns" stripe @row-click="viewRun">
        <el-table-column prop="target_issue" label="目标期" width="110" />
        <el-table-column label="彩种" width="90"><template #default="s">{{ gameName(s.row.game) }}</template></el-table-column>
        <el-table-column label="模型" min-width="160"><template #default="s">{{ modelName(s.row.model_name) }}</template></el-table-column>
        <el-table-column prop="train_size" label="训练期数" width="100" />
        <el-table-column label="生成时间" min-width="170"><template #default="s">{{ dateTime(s.row.generated_at) }}</template></el-table-column>
        <el-table-column label="操作" width="100"><template #default="s"><el-button size="small" @click.stop="viewRun(s.row)">查看</el-button></template></el-table-column>
      </el-table>
      <div v-if="historyHasMore" class="pagination-row"><el-button @click="loadHistory(false)">加载更多</el-button></div>
      <el-empty v-if="!historyLoading && historyRuns.length === 0" description="暂无历史回放" />
    </section>
  </div>
</template>
