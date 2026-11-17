<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type CollectorRun, type Draw } from '@/services/api'
import { dateTime, gameName } from '@/utils/format'
import StatusTag from '@/components/StatusTag.vue'

const game = ref<'p5' | 'qxc'>('p5')
const loading = ref(false)
const syncing = ref(false)
const rerunningId = ref<string | null>(null)
const rows = ref<Draw[]>([])
const runs = ref<CollectorRun[]>([])
const runsHasMore = ref(false)
const pager = reactive({ page: 1, pageSize: 30, total: 0 })
const issue = ref('')
const pages = ref(3)
let timer: number | undefined

async function loadDraws() {
  loading.value = true
  try {
    const { data } = await api.get('/draws', { params: { game: game.value, issue: issue.value || undefined, page: pager.page, page_size: pager.pageSize } })
    rows.value = data.items
    pager.total = data.total
  } finally { loading.value = false }
}
async function loadRuns(reset = true) {
  const offset = reset ? 0 : runs.value.length
  const { data } = await api.get<CollectorRun[]>('/collectors/runs', { params: { limit: 20, offset } })
  runs.value = reset ? data : [...runs.value, ...data]
  runsHasMore.value = data.length === 20
}
async function loadMoreRuns() { await loadRuns(false) }
async function rerun(run: CollectorRun) {
  rerunningId.value = run.id
  try {
    await api.post(`/collectors/runs/${run.id}/run-now`)
    ElMessage.success('采集任务已重新执行')
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '重跑失败，请稍后刷新查看状态') }
  finally { rerunningId.value = null; await loadRuns() }
}
async function sync() {
  syncing.value = true
  try {
    const { data } = await api.post<CollectorRun>('/collectors/sync', { game: game.value, max_pages: pages.value })
    ElMessage.success(`同步任务已创建：${data.id.slice(0, 8)}`)
    await loadRuns()
  } catch (error: any) { ElMessage.error(error?.response?.data?.detail ?? '同步任务创建失败') }
  finally { syncing.value = false }
}
watch(game, () => { pager.page = 1; loadDraws() })
onMounted(async () => { await Promise.all([loadDraws(), loadRuns()]); timer = window.setInterval(loadRuns, 4000) })
onBeforeUnmount(() => timer && window.clearInterval(timer))
</script>

<template>
  <div class="stack-xl">
    <section class="surface-panel toolbar-panel">
      <div class="toolbar-left">
        <el-segmented v-model="game" :options="[{ label: '排列5', value: 'p5' }, { label: '7星彩', value: 'qxc' }]" />
        <el-input v-model="issue" clearable placeholder="搜索期号" style="width: 190px" @keyup.enter="pager.page = 1; loadDraws()" />
        <el-button @click="pager.page = 1; loadDraws()">查询</el-button>
      </div>
      <div class="toolbar-right">
        <el-select v-model="pages" style="width: 150px">
          <el-option label="最近3页" :value="3" /><el-option label="最近10页" :value="10" />
          <el-option label="全量上限500页" :value="500" />
        </el-select>
        <el-button type="primary" :loading="syncing" :icon="Refresh" @click="sync">同步官方数据</el-button>
      </div>
    </section>

    <section class="surface-panel">
      <div class="section-heading"><div><h2>{{ gameName(game) }}开奖记录</h2><p>前导零按字符串保留；数据库唯一键为彩种+期号</p></div><span class="record-count">共 {{ pager.total }} 期</span></div>
      <el-table v-loading="loading" :data="rows" stripe>
        <el-table-column prop="issue" label="期号" min-width="110" />
        <el-table-column prop="draw_date" label="开奖日期" width="130" />
        <el-table-column label="P1" width="70"><template #default="s"><span class="digit-cell">{{ s.row.p1 }}</span></template></el-table-column>
        <el-table-column label="P2" width="70"><template #default="s"><span class="digit-cell">{{ s.row.p2 }}</span></template></el-table-column>
        <el-table-column label="P3" width="70"><template #default="s"><span class="digit-cell">{{ s.row.p3 }}</span></template></el-table-column>
        <el-table-column label="P4" width="70"><template #default="s"><span class="digit-cell">{{ s.row.p4 }}</span></template></el-table-column>
        <el-table-column prop="full_result" label="完整开奖号" min-width="190" />
        <el-table-column prop="rule_version" label="规则时期" width="150" />
        <el-table-column label="校验" width="90"><template #default="s"><el-tag :type="s.row.verified ? 'success' : 'info'" effect="plain">{{ s.row.verified ? '双源' : '单源' }}</el-tag></template></el-table-column>
      </el-table>
      <div class="pagination-row"><el-pagination v-model:current-page="pager.page" v-model:page-size="pager.pageSize" background layout="prev, pager, next" :total="pager.total" @current-change="loadDraws" /></div>
    </section>

    <section class="surface-panel">
      <div class="section-heading"><div><h2>采集任务</h2><p>官方接口受WAF限制时自动重试，并在排列5候选接口间回退</p></div></div>
      <el-table :data="runs" stripe>
        <el-table-column label="彩种" width="90"><template #default="s">{{ gameName(s.row.game) }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="s"><StatusTag :status="s.row.status" /></template></el-table-column>
        <el-table-column prop="pages_fetched" label="已抓页" width="90" />
        <el-table-column prop="rows_received" label="接收" width="90" />
        <el-table-column prop="rows_inserted" label="新增" width="90" />
        <el-table-column prop="rows_updated" label="更新" width="90" />
        <el-table-column label="开始时间" min-width="170"><template #default="s">{{ dateTime(s.row.started_at ?? s.row.created_at) }}</template></el-table-column>
        <el-table-column prop="error_message" label="错误" min-width="220" show-overflow-tooltip />
        <el-table-column label="操作" width="100"><template #default="s"><el-button v-if="s.row.status === 'failed'" size="small" :loading="rerunningId === s.row.id" @click="rerun(s.row)">重跑</el-button></template></el-table-column>
      </el-table>
      <div v-if="runsHasMore" class="pagination-row"><el-button @click="loadMoreRuns">加载更多</el-button></div>
    </section>
  </div>
</template>
