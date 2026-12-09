<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '@/services/api'
import HelpPopover from '@/components/HelpPopover.vue'

type Value = string | number | boolean
const values = ref<Record<string, Value>>({})
const secretStatus = ref<Record<string, boolean>>({})
const secrets = reactive<Record<string, string>>({})
const sources = ref<string[]>([])
const account = reactive({ username: '', password: '' })
const session = reactive({ configured: false, authenticated: false })
const error = ref('')
const version = ref('')
const saving = ref(false)
const host = ref<{ enabled: boolean; operation: { status?: string; message?: string } }>({ enabled: false, operation: {} })
const domain = ref('')
const labels: Record<string, string> = {
  collector_sources: '启用顺序', collector_page_size: '每页期数',
  collector_page_delay_seconds: '页间等待（秒）', collector_timeout_seconds: '请求超时（秒）',
  collector_max_retries: '官方源尝试次数', collector_hard_max_pages: '采集页数上限',
  collector_verify_crosscheck: '启用交叉核验', collector_crosscheck_sample: '交叉核验抽样数',
  collector_crosscheck_max_single_queries: '单期核验查询上限', collector_source_max_failures: '冷却前允许失败次数',
  collector_source_cooldown_hours: '来源冷却时长（小时）', collector_verify_history_days: '补核验最近天数',
  collector_verify_history_limit: '补核验期数上限', scheduler_enabled: '开启定时同步',
  scheduler_hour: '同步小时（北京时间）', scheduler_minute: '同步分钟',
  scheduler_recent_pages: '定时同步页数', sporttery_history_url: '中国体彩网接口',
  source_17500_pl5_url: '17500 排列 5 接口', source_17500_qxc_url: '17500 7 星彩接口',
  source_500com_base_url: '500.com 基础地址', source_qxtool_url: 'qxtool 接口',
  source_owlcloud_base_url: '开奖档案馆地址', source_juhe_url: '聚合数据接口', source_liuliu1_url: '幻影 API 地址',
  source_owlcloud_pl5_slug: '开奖档案馆排列 5 标识', source_owlcloud_qxc_slug: '开奖档案馆 7 星彩标识',
  source_juhe_pl5_id: '聚合数据排列 5 标识', source_juhe_qxc_id: '聚合数据 7 星彩标识',
  source_liuliu1_pl5_id: '幻影 API 排列 5 标识', source_liuliu1_qxc_id: '幻影 API 7 星彩标识',
  owlcloud_api_key: '开奖档案馆 API Key', juhe_api_key: '聚合数据 API Key', liuliu1_api_key: '幻影 API Key',
}

function showError(reason: any) {
  error.value = typeof reason?.response?.data?.detail === 'string'
    ? reason.response.data.detail : '请求未完成，请稍后重试。'
}
async function load() {
  error.value = ''
  try {
    const reply = await api.get('/admin/session')
    Object.assign(session, reply.data)
    if (reply.data.username) account.username = reply.data.username
    const { data } = await api.get('/admin/settings')
    values.value = data.values
    sources.value = data.sources
    secretStatus.value = data.secret_status
    version.value = data.version
    await refreshHost()
  } catch (reason) { showError(reason) }
}
async function refreshHost() {
  host.value = (await api.get('/admin/host')).data
}
async function hostAction(action: 'update' | 'domain') {
  error.value = ''
  try {
    if (action === 'update' && !window.confirm('备份数据库后安装最新正式版，期间应用可能短暂中断。继续吗？')) return
    await api.post('/admin/host', { action, domain: domain.value })
    await refreshHost()
    ElMessage.success('请求已提交给服务器。')
  } catch (reason) { showError(reason) }
}
async function submit(action: 'login' | 'account') {
  error.value = ''
  try {
    if (action === 'login') await api.post('/admin/login', account)
    else await api.put('/admin/account', account)
    account.password = ''
    await load()
    ElMessage.success(action === 'login' ? '已登录' : '账号已保存')
  } catch (reason) { showError(reason) }
}
async function logout() {
  try {
    await api.post('/admin/logout')
    values.value = {}
    await load()
  } catch (reason) { showError(reason) }
}
async function save() {
  saving.value = true
  error.value = ''
  try {
    await api.put('/admin/settings', { ...values.value, ...secrets })
    for (const key of Object.keys(secrets)) delete secrets[key]
    await load()
    ElMessage.success('配置已保存，新的采集任务会采用更新后的配置。')
  } catch (reason) { showError(reason) }
  finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <div class="stack-xl">
    <el-alert v-if="error" :title="error" type="warning" show-icon :closable="false" />
    <section class="surface-panel">
      <h2>管理员账号 <HelpPopover title="管理员账号" text="首次设置时用已有 API 密钥进入管理设置。创建账号后，可用账号密码登录；修改密码会使旧会话失效。" /></h2>
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="用户名"><el-input v-model="account.username" autocomplete="username" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="account.password" type="password" show-password /></el-form-item>
        <el-button v-if="session.configured && !session.authenticated" type="primary" @click="submit('login')">登录后台</el-button>
        <el-button v-if="Object.keys(values).length" @click="submit('account')">{{ session.configured ? '保存新账号密码' : '创建管理员账号' }}</el-button>
        <el-button v-if="session.authenticated" @click="logout">退出</el-button>
        <el-button @click="load">刷新权限</el-button>
      </el-form>
    </section>
    <section v-if="Object.keys(values).length" class="surface-panel">
      <h2>域名 HTTPS 与更新</h2>
      <template v-if="host.enabled">
        <el-form-item label="完整域名">
          <el-input v-model="domain" placeholder="lottery.example.com" />
          <HelpPopover title="域名 HTTPS" text="先将域名的 A 记录指向服务器，并放行 TCP 443。若 443 已由其他代理使用，请在现有代理添加域名。" />
        </el-form-item>
        <el-button :disabled="!domain.trim()" @click="hostAction('domain')">绑定域名并启用 HTTPS</el-button>
        <el-button type="primary" @click="hostAction('update')">更新到最新正式版</el-button>
        <el-button @click="refreshHost">刷新操作状态</el-button>
        <p v-if="host.operation.status">状态 {{ host.operation.status }} · {{ host.operation.message }}</p>
      </template>
      <p v-else>服务器管理员启用主机管理后，可在这里绑定域名和更新版本。</p>
    </section>
    <section v-if="Object.keys(values).length" class="surface-panel">
      <h2>数据源和运行设置 <HelpPopover title="来源顺序" text="按填写顺序轮询，以逗号分隔。不配置 API Key 的付费来源会跳过；接口仅接受各数据源自己的公开 HTTPS 地址。" /></h2>
      <p>可用来源：{{ sources.join('、') }}</p>
      <el-form label-position="top" class="two-column">
        <el-form-item v-for="(value, name) in values" :key="name" :label="labels[name] ?? name">
          <el-switch v-if="typeof value === 'boolean'" :model-value="value" @update:model-value="values[name] = Boolean($event)" />
          <el-input-number v-else-if="typeof value === 'number'" :model-value="value" @update:model-value="values[name] = $event ?? value" />
          <el-input v-else :model-value="value" @update:model-value="values[name] = $event" />
        </el-form-item>
        <el-form-item v-for="(configured, name) in secretStatus" :key="name" :label="labels[name] ?? name">
          <el-input :model-value="secrets[name] ?? ''" type="password" show-password
            :placeholder="configured ? '已配置，留空保留' : '未配置'"
            @update:model-value="$event ? secrets[name] = $event : delete secrets[name]" />
          <el-button v-if="configured" text @click="secrets[name] = ''; ElMessage.info('保存后将清除这项密钥')">清除已存密钥</el-button>
        </el-form-item>
      </el-form>
      <el-button type="primary" :loading="saving" @click="save">保存运行设置</el-button>
      <p>当前版本 {{ version }}</p>
    </section>
  </div>
</template>
