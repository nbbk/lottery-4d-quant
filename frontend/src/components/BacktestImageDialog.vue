<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, type BacktestJob, type BacktestResultList } from '@/services/api'
import { gameName, maskName, modelName } from '@/utils/format'
import { pagePlan, renderPoster, templates, type Template } from '@/utils/backtestImage'

const props = defineProps<{ job: BacktestJob; initialMask: string; initialK: number }>()
defineEmits<{ close: [] }>()
// A completed task is immutable. Parent polling must not restart a download.
const job = props.job
const total = job.summary!.evaluated_targets
const mask = ref(props.initialMask)
const k = ref(props.initialK)
const tiers = computed(() => job.summary?.k_by_mask?.[mask.value] ?? job.k_values)
watch(tiers, (values) => {
  if (!values.includes(k.value)) k.value = values.includes(9) ? 9 : values[0]
}, { flush: 'sync' })
const template = ref<Template>('phone')
const presets = [5, 10, 20, 30, 50, 100].filter((n) => n <= total)
const range = ref<number | 'custom'>(total >= 10 ? 10 : (presets[0] ?? 'custom'))
const custom = ref<number | undefined>(Math.min(10, total))
const summaryOnly = computed(() => template.value === 'summary')
const limit = computed(() =>
  summaryOnly.value ? total : range.value === 'custom' ? (custom.value ?? 0) : range.value,
)
const page = ref(1)
const pages = computed(() => (summaryOnly.value ? 1 : Math.ceil(limit.value / 100)))
const busy = ref(false)
const error = ref('')
const retry = ref(0)
const preview = shallowRef<{ url: string; file: Blob; name: string } | null>(null)
const zoom = ref(false)
watch(
  [template, limit, mask, k],
  () => {
    page.value = 1
    zoom.value = false
  },
  { flush: 'sync' },
)

watch(
  [template, mask, k, limit, page, retry],
  (_, __, cleanup) => {
    const controller = new AbortController()
    const { signal } = controller
    const options = {
      job,
      game: gameName(job.game),
      model: modelName(job.model_name),
      mask: mask.value,
      k: k.value,
      template: template.value,
      limit: limit.value,
      page: page.value,
    }
    const name =
      [
        '回测',
        options.game,
        options.model,
        options.mask,
        templates[options.template],
        summaryOnly.value ? '各档' : 'Top' + options.k + '-近' + options.limit + '期',
        job.id.slice(0, 8),
        ...(pages.value > 1 ? ['第' + page.value + '页'] : []),
      ].join('-') + '.png'
    busy.value = true
    error.value = ''
    preview.value = null
    let url = ''
    const timer = window.setTimeout(async () => {
      try {
        const plan = pagePlan(total, options.limit, options.page, options.template)
        let history: BacktestResultList['items'] = []
        if (plan.query) {
          const { data } = await api.get<BacktestResultList>('/backtests/' + job.id + '/results', {
            signal,
            params: {
              mask: options.mask,
              k: options.k,
              newest: true,
              limit: plan.query,
              offset: plan.offset,
            },
          })
          if (data.total !== total) throw new Error('回测明细期数与汇总不一致，请刷新后重试。')
          history = data.items
        }
        if (signal.aborted) return
        const file = await renderPoster(options, history)
        if (signal.aborted) return
        url = URL.createObjectURL(file)
        preview.value = { url, file, name }
      } catch (e) {
        if (!signal.aborted)
          error.value =
            e instanceof Error && !('isAxiosError' in e)
              ? e.message
              : '读取回测明细失败，请检查网络和登录状态。'
      } finally {
        if (!signal.aborted) busy.value = false
      }
    }, 140)
    cleanup(() => {
      window.clearTimeout(timer)
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    })
  },
  { immediate: true },
)

async function copyImage() {
  if (!preview.value) return
  if (!window.isSecureContext || !navigator.clipboard?.write || !window.ClipboardItem) {
    ElMessage.warning('复制图片需要 HTTPS 或本机访问及支持的浏览器。请下载 PNG 或长按图片保存。')
    return
  }
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': preview.value.file })])
    ElMessage.success('图片已复制')
  } catch {
    ElMessage.warning('浏览器未允许复制图片，请下载 PNG 或长按图片保存。')
  }
}
</script>
<template>
  <el-dialog
    :model-value="true"
    title="生成回测图片"
    append-to-body
    width="min(96vw, 1050px)"
    top="3vh"
    class="poster-dialog"
    @close="$emit('close')"
  >
    <div class="poster-layout">
      <div class="poster-settings">
        <label
          >图片模板
          <select v-model="template" aria-label="图片模板">
            <option v-for="(label, value) in templates" :key="value" :value="value">{{ label }}</option>
          </select>
        </label>
        <label
          >定位
          <select v-model="mask" aria-label="图片定位">
            <option
              v-for="item in ['HT', 'T123', 'T124', 'T134', 'T234', 'EXACT4']"
              :key="item"
              :value="item"
            >
              {{ item }} · {{ maskName(item) }}
            </option>
          </select>
        </label>
        <template v-if="!summaryOnly">
          <label
            >组数
            <select v-model="k" aria-label="图片组数">
              <option v-for="n in tiers" :key="n" :value="n">Top {{ n }}</option>
            </select>
          </label>
          <label
            >展示期数
            <select v-model="range" aria-label="展示期数">
              <option v-for="n in presets" :key="n" :value="n">最近 {{ n }} 期</option>
              <option value="custom">自定义</option>
            </select>
          </label>
          <label v-if="range === 'custom'"
            >自定义期数
            <input
              v-model.number="custom"
              type="number"
              aria-label="自定义期数"
              min="1"
              :max="total"
              step="1"
            />
          </label>
        </template>
        <p>
          命中率按任务全部 {{ total }} 期统计。{{
            summaryOnly ? '汇总图展示该定位的所有档位。' : '展示期数只影响明细，每张最多 100 期。'
          }}
        </p>
        <div v-if="pages > 1 && limit <= total" class="poster-pages">
          <el-button :disabled="page === 1" @click="page--">上一页</el-button>
          <span>{{ page }} / {{ pages }}</span>
          <el-button :disabled="page === pages" @click="page++">下一页</el-button>
        </div>
      </div>
      <div class="poster-stage" :key="preview?.url" v-loading="busy" aria-live="polite">
        <div v-if="error" role="alert">
          {{ error }} <el-button link type="primary" @click="retry++">重试</el-button>
        </div>
        <img
          v-if="preview"
          :src="preview.url"
          :alt="templates[template] + '预览'"
          :class="{ zoom }"
          :style="{ maxWidth: template === 'phone' ? '540px' : '100%' }"
        />
      </div>
    </div>
    <template #footer>
      <div class="poster-actions">
        <el-button link type="primary" :disabled="!preview" @click="zoom = !zoom">{{
          zoom ? '适应宽度' : '放大查看'
        }}</el-button>
        <el-button :disabled="!preview" @click="copyImage">复制图片</el-button>
        <a v-if="preview" class="el-button el-button--primary" :href="preview.url" :download="preview.name"
          >下载{{ pages > 1 ? '本页 ' : '' }} PNG</a
        >
        <el-button v-else type="primary" disabled>下载 PNG</el-button>
      </div>
    </template>
  </el-dialog>
</template>
<style scoped>
.poster-layout {
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr);
  gap: 18px;
}
.poster-settings {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.poster-settings label {
  display: grid;
  gap: 6px;
  font-size: 13px;
  color: var(--el-text-color-primary);
}
.poster-settings select,
.poster-settings input {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  border-radius: 7px;
  border: 1px solid var(--el-border-color);
  background: var(--el-bg-color);
  color: inherit;
  padding: 9px;
  font-size: 14px;
}
.poster-settings p {
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.6;
  margin: 0;
}
.poster-pages,
.poster-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.poster-actions {
  justify-content: flex-end;
  flex-wrap: wrap;
}
.poster-actions .el-button {
  margin: 0;
  text-decoration: none;
}
.poster-stage {
  overflow: auto;
  max-height: 70vh;
  min-height: 260px;
  padding: 12px;
  background: #edf2f8;
  border-radius: 10px;
}
.poster-stage img {
  display: block;
  width: 100%;
  height: auto;
  margin: auto;
  box-shadow: 0 3px 16px #22385715;
}
.poster-stage img.zoom {
  width: auto;
  max-width: none !important;
}
@media (max-width: 740px) {
  .poster-layout {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  .poster-settings {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .poster-settings p,
  .poster-pages {
    grid-column: 1/-1;
  }
  .poster-stage {
    padding: 4px;
    max-height: 42vh;
    min-height: 130px;
  }
  .poster-actions .el-button {
    padding: 8px 6px;
    font-size: 13px;
  }
}
</style>
