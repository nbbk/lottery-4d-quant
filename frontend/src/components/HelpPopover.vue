<script setup lang="ts">
defineProps<{ title: string; text: string }>()
</script>

<template>
  <el-popover trigger="click" placement="top" :title="title" :width="300">
    <p class="help-text">{{ text }}</p>
    <template #reference>
      <button type="button" class="help-button" :aria-label="`查看${title}说明`" @click.stop>!</button>
    </template>
  </el-popover>
</template>

<style scoped>
.help-button {
  display: inline-grid;
  place-items: center;
  border: 1px solid currentColor;
  border-radius: 50%;
  background: transparent;
  color: var(--el-color-primary);
  width: 1.125rem;
  height: 1.125rem;
  margin-inline: .35rem;
  padding: 0;
  font: 700 .75rem/1 system-ui;
  cursor: pointer;
}
.help-text { margin: 0; line-height: 1.65; }
</style>
