<script setup lang="ts">
import { Key } from '@element-plus/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, getAdminKey, saveAdminKey } from '@/services/api'
import { clearRecentCodes } from '@/utils/recentCodes'

const route = useRoute()
const router = useRouter()
const username = ref('')
onMounted(async () => {
  try { username.value = (await api.get('/admin/session')).data.username ?? '' }
  catch { /* The page handles service availability. */ }
})
async function logout() {
  try {
    await api.post('/admin/logout')
    clearRecentCodes()
    saveAdminKey('')
    await router.replace('/login')
  } catch { ElMessage.error('退出失败，请重试。') }
}
const keyDialog = ref(false)
const adminKey = ref(getAdminKey())
const pageTitle = computed(() => String(route.meta.title ?? '研究平台'))
const localAutoAuth = (import.meta.env.VITE_LOCAL_AUTO_AUTH ?? 'false').toLowerCase() === 'true'
const navItems = [
  { path: '/', label: '研究总览', icon: 'DataAnalysis' },
  { path: '/data', label: '数据中心', icon: 'Coin' },
  { path: '/backtests', label: '滚动回测', icon: 'TrendCharts' },
  { path: '/probabilities', label: '下一期概率', icon: 'DataAnalysis' },
  { path: '/exclude', label: '组码排除', icon: 'Filter' },
  { path: '/replay', label: '历史回放', icon: 'Clock' },
  { path: '/methodology', label: '方法与审计', icon: 'DocumentChecked' },
  { path: '/settings', label: '管理设置', icon: 'Setting' },
]
function storeKey() {
  saveAdminKey(adminKey.value)
  keyDialog.value = false
  ElMessage.success(adminKey.value ? 'API 密钥已保存到当前标签页' : '已清除 API 密钥')
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark">4D</div>
        <div><strong>四位量化研究</strong><span>Lottery Research Lab</span></div>
      </div>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          <el-icon><component :is="item.icon" /></el-icon><span>{{ item.label }}</span>
        </RouterLink>
      </nav>
      <div class="sidebar-note">
        <el-icon><Warning /></el-icon>
        <p>只做官方历史数据、随机性检验与样本外回测。</p>
      </div>
    </aside>
    <div class="main-column">
      <header class="topbar">
        <div><h1>{{ pageTitle }}</h1><p>排列5 · 7星彩 · 前四位</p></div>
        <div class="topbar-actions">
          <span class="system-state"><i></i>研究模式</span>
          <span v-if="localAutoAuth" class="system-state"><i></i>本机自动授权</span>
          <el-button v-if="username" @click="logout">退出登录 · {{ username }}</el-button>
          <el-button v-else-if="!localAutoAuth" :icon="Key" @click="keyDialog = true">API密钥</el-button>
        </div>
      </header>
      <main class="page-content">
        <RouterView v-slot="{ Component }">
          <KeepAlive include="ProbabilitySummaryView"><component :is="Component" /></KeepAlive>
        </RouterView>
      </main>
    </div>
  </div>

  <el-dialog v-if="!localAutoAuth" v-model="keyDialog" title="配置写操作API密钥" width="480px">
    <p class="dialog-help">密钥保存在当前标签页，用于数据同步、回测和历史回放。关闭标签页后需要重新输入。</p>
    <el-input v-model="adminKey" type="password" show-password placeholder="填写与后端 ADMIN_API_KEY 一致的密钥" />
    <template #footer><el-button @click="keyDialog = false">取消</el-button><el-button type="primary" @click="storeKey">保存</el-button></template>
  </el-dialog>
</template>
