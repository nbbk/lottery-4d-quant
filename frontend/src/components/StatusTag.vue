<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ status: string }>()
const type = computed<'success' | 'danger' | 'warning' | 'info'>(() => {
  if (props.status === 'succeeded') return 'success'
  if (props.status === 'failed') return 'danger'
  if (props.status === 'running') return 'warning'
  return 'info'
})
const text = computed(() => ({
  queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败',
}[props.status] ?? props.status))
</script>

<template><el-tag :type="type" effect="light" round>{{ text }}</el-tag></template>
