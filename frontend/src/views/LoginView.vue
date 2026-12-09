<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, saveAdminKey } from '@/services/api'

const router = useRouter()
const route = useRoute()
const credentials = reactive({ username: '', password: '' })
const submitting = ref(false)
const error = ref('')

async function login() {
  submitting.value = true
  error.value = ''
  try {
    await api.post('/admin/login', credentials)
    saveAdminKey('')
    const target = typeof route.query.next === 'string' && /^\/(?![\/\\])/.test(route.query.next)
      ? route.query.next : '/'
    await router.replace(target)
  } catch (reason: any) {
    error.value = typeof reason?.response?.data?.detail === 'string' ? reason.response.data.detail : '登录失败，请重试。'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="surface-panel login-panel">
      <h1>四位量化研究</h1>
      <p>登录以查看开奖数据、历史回放和回测报告。</p>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <el-form label-position="top" @submit.prevent="login">
        <el-form-item label="用户名">
          <el-input v-model="credentials.username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="credentials.password" type="password" autocomplete="current-password" show-password />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="submitting" :disabled="!credentials.username || !credentials.password">登录</el-button>
      </el-form>
    </section>
  </main>
</template>

<style scoped>
.login-page { min-height: 100dvh; display: grid; place-items: center; padding: 1rem; }
.login-panel { width: min(100%, 390px); padding: 2rem; }
.login-panel h1 { margin-top: 0; }
.login-panel form { margin-top: 1.25rem; }
</style>
