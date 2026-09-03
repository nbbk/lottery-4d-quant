<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/services/api'
import { dateTime, gameName, modelName } from '@/utils/format'
import StatusTag from '@/components/StatusTag.vue'

interface Overview {
  counts: { p5: number; qxc: number }
  coverage: Record<string, { earliest: string | null; latest: string | null; unverified: number }>
  latest_draws: Array<{ game: string; issue: string; draw_date: string; four: string; full_result: string }>
  recent_jobs: Array<{ id: string; game: string; model_name: string; status: string; progress_current: number; progress_total: number; created_at: string }>
  last_collector: null | { game: string; status: string; finished_at: string | null }
  research_notice: string
}
const loading = ref(false)
const overview = ref<Overview | null>(null)
async function load() {
  loading.value = true
  try { overview.value = (await api.get<Overview>('/dashboard/overview')).data }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <div v-loading="loading" class="stack-xl">
    <section class="notice-banner">
      <div><el-icon><InfoFilled /></el-icon></div>
      <div><strong>研究边界</strong><p>{{ overview?.research_notice ?? '平台不生成未来期下注建议。' }}</p></div>
    </section>

    <section class="metric-grid">
      <article class="metric-panel"><span>排列5数据</span><strong>{{ overview?.counts.p5 ?? 0 }}</strong><small>官方历史期数</small></article>
      <article class="metric-panel"><span>7星彩数据</span><strong>{{ overview?.counts.qxc ?? 0 }}</strong><small>官方历史期数</small></article>
      <article class="metric-panel"><span>排列5覆盖</span><strong class="metric-date">{{ overview?.coverage.p5?.latest ?? '待同步' }}</strong><small>{{ overview?.coverage.p5?.earliest ?? '—' }} 起</small></article>
      <article class="metric-panel"><span>7星彩覆盖</span><strong class="metric-date">{{ overview?.coverage.qxc?.latest ?? '待同步' }}</strong><small>{{ overview?.coverage.qxc?.earliest ?? '—' }} 起</small></article>
    </section>

    <section class="two-column">
      <div class="surface-panel">
        <div class="section-heading"><div><h2>最近开奖数据</h2><p>统一抽取从左到右 P1–P4</p></div><RouterLink to="/data">查看全部</RouterLink></div>
        <el-table :data="overview?.latest_draws ?? []" stripe>
          <el-table-column label="彩种" width="90"><template #default="s">{{ gameName(s.row.game) }}</template></el-table-column>
          <el-table-column prop="issue" label="期号" min-width="100" />
          <el-table-column prop="draw_date" label="日期" width="120" />
          <el-table-column label="前四位" width="120"><template #default="s"><span class="number-code">{{ s.row.four }}</span></template></el-table-column>
          <el-table-column prop="full_result" label="完整结果" min-width="150" />
        </el-table>
      </div>
      <div class="surface-panel">
        <div class="section-heading"><div><h2>最近回测任务</h2><p>后台Worker顺序执行</p></div><RouterLink to="/backtests">进入回测</RouterLink></div>
        <div v-if="overview?.recent_jobs.length" class="job-list">
          <div v-for="job in overview.recent_jobs" :key="job.id" class="job-row">
            <div><strong>{{ gameName(job.game) }} · {{ modelName(job.model_name) }}</strong><span>{{ dateTime(job.created_at) }}</span></div>
            <div class="job-state"><StatusTag :status="job.status" /><small v-if="job.progress_total">{{ job.progress_current }}/{{ job.progress_total }}</small></div>
          </div>
        </div>
        <div v-else class="empty-state"><el-icon><Histogram /></el-icon><p>尚未创建回测任务</p></div>
      </div>
    </section>
  </div>
</template>
