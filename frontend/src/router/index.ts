import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '@/layouts/MainLayout.vue'
import DashboardView from '@/views/DashboardView.vue'
import DataCenterView from '@/views/DataCenterView.vue'
import BacktestsView from '@/views/BacktestsView.vue'
import ReplayView from '@/views/ReplayView.vue'
import MethodologyView from '@/views/MethodologyView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: MainLayout,
      children: [
        { path: '', name: 'dashboard', component: DashboardView, meta: { title: '研究总览' } },
        { path: 'data', name: 'data', component: DataCenterView, meta: { title: '数据中心' } },
        { path: 'backtests', name: 'backtests', component: BacktestsView, meta: { title: '滚动回测' } },
        { path: 'replay', name: 'replay', component: ReplayView, meta: { title: '历史回放' } },
        { path: 'methodology', name: 'methodology', component: MethodologyView, meta: { title: '方法与审计' } },
      ],
    },
  ],
})

router.afterEach((to) => {
  document.title = `${String(to.meta.title ?? '研究平台')} · 四位数开奖量化研究平台`
})

export default router
