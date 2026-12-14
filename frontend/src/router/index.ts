import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '@/layouts/MainLayout.vue'
import DashboardView from '@/views/DashboardView.vue'
import DataCenterView from '@/views/DataCenterView.vue'
import BacktestsView from '@/views/BacktestsView.vue'
import ReplayView from '@/views/ReplayView.vue'
import MethodologyView from '@/views/MethodologyView.vue'
import AdminSettingsView from '@/views/AdminSettingsView.vue'
import LoginView from '@/views/LoginView.vue'
import ProbabilitySummaryView from '@/views/ProbabilitySummaryView.vue'
import CodeExclusionView from '@/views/CodeExclusionView.vue'
import { api, getAdminKey } from '@/services/api'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView, meta: { title: '登录' } },
    {
      path: '/',
      component: MainLayout,
      children: [
        { path: '', name: 'dashboard', component: DashboardView, meta: { title: '研究总览' } },
        { path: 'data', name: 'data', component: DataCenterView, meta: { title: '数据中心' } },
        { path: 'backtests', name: 'backtests', component: BacktestsView, meta: { title: '滚动回测' } },
        { path: 'probabilities', name: 'probabilities', component: ProbabilitySummaryView, meta: { title: '下一期概率' } },
        { path: 'exclude', name: 'exclude', component: CodeExclusionView, meta: { title: '组码排除' } },
        { path: 'replay', name: 'replay', component: ReplayView, meta: { title: '历史回放' } },
        { path: 'methodology', name: 'methodology', component: MethodologyView, meta: { title: '方法与审计' } },
        { path: 'settings', name: 'settings', component: AdminSettingsView, meta: { title: '管理设置' } },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  if (to.name === 'login') return
  try {
    const { data } = await api.get('/admin/session')
    if (data.configured && !data.authenticated && !getAdminKey()) {
      return { name: 'login', query: { next: to.fullPath } }
    }
  } catch {
    // Let the destination page show its own service availability message.
  }
})

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = String(to.meta.title ?? '研究总览')
})

export default router
