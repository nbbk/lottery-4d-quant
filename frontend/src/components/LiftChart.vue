<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import type { MetricRow } from '@/services/api'
import { percent } from '@/utils/format'

use([CanvasRenderer, BarChart, LineChart, GridComponent, LegendComponent, TooltipComponent])
const props = defineProps<{ rows: MetricRow[] }>()
const option = computed(() => {
  const sorted = [...props.rows].sort((a, b) => a.k - b.k)
  return {
    tooltip: { trigger: 'axis', valueFormatter: (v: unknown) => percent(Number(v), 3) },
    legend: { bottom: 0, data: ['模型命中率', '随机基准'] },
    grid: { left: 52, right: 20, top: 20, bottom: 48 },
    xAxis: { type: 'category', data: sorted.map((row) => `Top ${row.k}`), axisTick: { show: false } },
    yAxis: { type: 'value', axisLabel: { formatter: (v: unknown) => percent(Number(v), 0) }, splitLine: { lineStyle: { type: 'dashed' } } },
    series: [
      { name: '模型命中率', type: 'bar', data: sorted.map((row) => row.hit_rate), barMaxWidth: 28 },
      { name: '随机基准', type: 'line', data: sorted.map((row) => row.baseline_probability), symbolSize: 7 },
    ],
  }
})
</script>

<template><VChart class="lift-chart" :option="option" autoresize /></template>

<style scoped>.lift-chart { height: 320px; width: 100%; }</style>
