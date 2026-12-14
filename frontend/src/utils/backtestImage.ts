import type { BacktestJob, BacktestResult, MetricRow } from '@/services/api'

export const templates = { phone: '手机分享版', full: '完整数据版', summary: '独立命中率版' }
export type Template = keyof typeof templates

// Percentages below 1% are common for exact matches. Do not round them to zero.
export function rate(n: number) {
  const percent = n * 100
  return Number(percent.toFixed(3)) + '%'
}
export function improvement(n: number) {
  const value = Number((100 * n).toFixed(3))
  return (value > 0 ? '+' : '') + value + ' 个百分点'
}
export function leaders(metrics: MetricRow[]) {
  const best = Math.max(0, ...metrics.map((m) => m.absolute_lift))
  return metrics.filter((m) => best > 1e-10 && Math.abs(best - m.absolute_lift) < 1e-10).map((m) => m.k)
}

export function pagePlan(total: number, limit: number, page: number, template: Template) {
  if (!Number.isInteger(total) || total < 1 || !Number.isInteger(limit) || limit < 1 || limit > total)
    throw new Error('请填写 1 到 ' + total + ' 之间的整数期数')
  const pages = template === 'summary' ? 1 : Math.ceil(limit / 100)
  if (!Number.isInteger(page) || page < 1 || page > pages) throw new Error('页码超出范围')
  const offset = (page - 1) * 100
  const visible = template === 'summary' ? 0 : Math.min(limit - offset, 100)
  // The phone grid shows up to 100 outcomes, independently of the detail count.
  const query = template === 'phone' && page === 1 ? Math.min(total, 100) : visible
  return { offset, visible, pages, query }
}

export interface Poster {
  job: BacktestJob
  game: string
  model: string
  mask: string
  k: number
  template: Template
  limit: number
  page: number
}

// 'history' contains just this page, including the phone grid if applicable.
export function layoutPoster(options: Poster, history: BacktestResult[]) {
  const { job, k, mask, limit, template, page } = options
  const summary = job.summary
  if (!summary) throw new Error('没有回测汇总')
  const total = summary.evaluated_targets
  const plan = pagePlan(total, limit, page, template)
  const metrics = summary.metrics.filter((m) => m.mask === mask).sort((a, b) => a.k - b.k)
  const metric = metrics.find((m) => m.k === k)
  const tiers = summary.k_by_mask?.[mask] ?? job.k_values
  if (!metric || metrics.length !== tiers.length || metrics.some((m, i) => m.n !== total || m.k !== tiers[i]))
    throw new Error('所选定位或档位的回测汇总不完整')
  const expected = Math.min(plan.query, total - plan.offset)
  if (
    history.length !== expected ||
    history.some(
      (r) => r.job_id !== job.id || r.mask !== mask || r.k !== k || r.hit !== r.actual_rank <= k,
    ) ||
    new Set(history.map((r) => r.target_issue)).size !== expected ||
    (expected === total && history.filter((r) => r.hit).length !== metric.hits)
  )
    throw new Error('回测明细与汇总不一致，请刷新重试')
  const rows = history.slice(0, plan.visible)
  const phone = template === 'phone',
    brief = template === 'summary'
  const bands = Math.ceil(metrics.length / 7)
  const w = phone ? 540 : brief ? 780 : 1160
  const h = phone
    ? 416 + rows.length * 50
    : brief
      ? 244 + metrics.length * 52
      : 388 + (bands - 1) * 120 + rows.length * 52
  // Leave room below mobile canvas limits for long pages.
  const scale = Math.min(2, Math.sqrt(14500000 / (w * h)), 8100 / h)
  return { w, h, scale, metric, metrics, rows, phone, brief, plan, bands, total, summary }
}

export async function renderPoster(options: Poster, history: BacktestResult[]): Promise<Blob> {
  const { game, model, mask, k, page } = options
  const { w, h, scale, metric, metrics, rows, phone, brief, plan, bands, total, summary } = layoutPoster(
    options,
    history,
  )
  const maskTitle = mask === 'HT' ? '头尾' : mask === 'EXACT4' ? '四字定位' : '三字 ' + mask
  const dates =
    summary.target_start && summary.target_end
      ? (summary.target_start + ' – ' + summary.target_end).replace(/-/g, '.')
      : '日期未记录'
  const rowTitle =
    plan.pages > 1
      ? '第 ' + page + ' / ' + plan.pages + ' 页 · ' + rows.length + ' 期'
      : '最近 ' + rows.length + ' 期'
  const cv = document.createElement('canvas')
  cv.width = Math.ceil(w * scale)
  cv.height = Math.ceil(h * scale)
  const ctx = cv.getContext('2d')
  if (!ctx) throw new Error('当前设备无法生成预览，请尝试减少期数')
  const c = ctx
  c.scale(cv.width / w, cv.height / h)
  const ink = '#102844',
    dim = '#53677e',
    light = '#bacddd',
    blue = '#1b52c5',
    mint = '#63f2c5',
    green = '#057456',
    purple = '#6142b9',
    paper = '#ffffff',
    line = '#e4ebf1'
  function rect(x: number, y: number, W: number, H: number, color: string | CanvasGradient, r = 0) {
    c.fillStyle = color
    if (!r || !c.roundRect) {
      c.fillRect(x, y, W, H)
      return
    }
    c.beginPath()
    c.roundRect(x, y, W, H, r)
    c.fill()
  }
  function text(
    a: string | number,
    x: number,
    y: number,
    size: number,
    color = ink,
    weight = 400,
    align: CanvasTextAlign = 'left',
    max = w,
  ) {
    c.fillStyle = color
    c.font = weight + ' ' + size + 'px Arial, "Microsoft YaHei", "PingFang SC", sans-serif'
    c.textAlign = align
    c.textBaseline = 'middle'
    c.fillText(String(a), x, y, max)
  }
  function mark(x: number, y: number, col: string) {
    ;[10, 18, 26].forEach((s, i) => rect(x + i * 8, y - s, 5, s, col, 1.5))
  }
  const rankColor = purple
  const count = rows.filter((a) => a.hit).length
  function status(r: BacktestResult, x: number, y: number) {
    rect(x - 39, y - 15, 78, 30, r.hit ? '#d8f7e9' : '#ffe8e3', 8)
    const color = r.hit ? green : '#b13528'
    c.strokeStyle = color
    c.lineCap = 'round'
    c.lineJoin = 'round'
    c.lineWidth = 2.3
    c.beginPath()
    if (r.hit) {
      c.moveTo(x - 28, y)
      c.lineTo(x - 24, y + 4)
      c.lineTo(x - 17, y - 5)
    } else {
      c.moveTo(x - 27, y - 4)
      c.lineTo(x - 19, y + 4)
      c.moveTo(x - 27, y + 4)
      c.lineTo(x - 19, y - 4)
    }
    c.stroke()
    text(r.hit ? '命中' : '未中', x + 8, y + 0.5, 15, color, 700, 'center')
  }
  function code(r: BacktestResult, x: number, y: number) {
    rect(x - 46, y - 17, 92, 34, '#eaf2ff', 6)
    Array.from(r.actual_candidate).forEach((a, i) =>
      text(a, x + (i - 1.5) * 17, y + 1, a === 'X' ? 19 : 23, a === 'X' ? '#638acb' : blue, 700, 'center'),
    )
  }
  function rank(r: BacktestResult, x: number, y: number) {
    text(r.actual_rank, x, y + 1, 23, rankColor, 700, 'center')
  }
  function grid(x: number, y: number, p: number) {
    history
      .slice()
      .reverse()
      .forEach((a, i) =>
        rect(x + (i % 10) * p, y + Math.floor(i / 10) * p, p - 3, p - 3, a.hit ? mint : '#4b6379', 2.5),
      )
  }
  function mast(x: number, y: number) {
    mark(x, y + 11, mint)
    text(game, x + 36, y, 22, paper, 700)
    rect(x + 115, y - 10, 1, 20, '#59718b')
    text(maskTitle + '命中率', x + 132, y, 21, paper, 700, 'left', 238)
  }
  function head(H: number) {
    const g = c.createLinearGradient(0, 0, w, H)
    g.addColorStop(0, '#0c203d')
    g.addColorStop(1, '#124659')
    rect(0, 0, w, H, g)
  }
  function heading(t: string, x: number, y: number, align: CanvasTextAlign = 'center', color = dim) {
    text(t, x, y, 15, color, 700, align)
  }
  rect(0, 0, w, h, paper)
  if (phone) {
    head(235)
    mast(26, 35)
    rect(410, 19, 104, 32, '#245367', 8)
    text('TOP ' + k, 462, 36, 17, mint, 700, 'center', 94)
    text(model + '    /    ' + dates, 26, 73, 15, light, 400, 'left', 342)
    const score = rate(metric.hit_rate)
    text(score, 23, 135, score.length <= 4 ? 73 : 49, mint, 700, 'left', 180)
    text(total + ' 期命中 ' + metric.hits + ' 期', 214, 142, 17, paper, 700, 'left', 153)
    text('随机基准 ' + rate(metric.baseline_probability), 28, 195, 16, light, 400, 'left', 150)
    rect(189, 185, 1, 18, '#62768c')
    text(
      improvement(metric.absolute_lift),
      206,
      195,
      16,
      metric.absolute_lift < 0 ? '#ffbcaa' : mint,
      700,
      'left',
      160,
    )
    grid(386, 65, 13)
    text(
      (page === 1 ? '近' : '本页 ') + history.length + ' 期 · 亮色命中',
      450,
      210,
      13,
      light,
      400,
      'center',
      164,
    )
    text(rowTitle, 26, 271, 21, ink, 700, 'left', 335)
    text('命中 ' + count + ' 期', 514, 271, 16, green, 700, 'right')
    rect(18, 298, 504, 42, '#eef3f9', 7)
    const x = [80, 204, 332, 460]
    ;['目标期', '命中', '实际组合', '实际排名'].forEach((t, i) =>
      heading(t, x[i], 320, 'center', [dim, green, blue, purple][i]),
    )
    rows.forEach((r, i) => {
      const y = 365 + 50 * i
      rect(18, y - 25, 504, 50, i % 2 ? '#f8fafc' : paper)
      rect(18, y + 24, 504, 1, line)
      text(r.target_issue, x[0], y + 1, 18, ink, 500, 'center', 111)
      status(r, x[1], y)
      code(r, x[2], y)
      rank(r, x[3], y)
    })
    text('实际排名 ≤ ' + k + ' 即命中', 26, h - 39, 15, dim, 500)
    text('历史回测，不代表下期概率', 514, h - 39, 14, dim, 400, 'right')
  } else if (!brief) {
    rect(0, 0, w, 7, blue)
    mark(35, 57, blue)
    text(game + '    /    ' + maskTitle + '命中率', 78, 45, 27, ink, 700, 'left', 430)
    text(model + '    ·    ' + total + ' 期滚动回测    ·    ' + dates, w - 34, 46, 17, dim, 400, 'right', 598)
    metrics.forEach((m, i) => {
      const x = 32 + 158 * (i % 7),
        b = m.k === k,
        y = Math.floor(i / 7) * 120
      rect(x, 88 + y, 148, 109, b ? ink : '#f0f5fb', 10)
      text('TOP ' + m.k, x + 74, 111 + y, 15, b ? light : dim, 700, 'center')
      text(rate(m.hit_rate), x + 74, 149 + y, 35, b ? mint : ink, 700, 'center', 134)
      text('基准 ' + rate(m.baseline_probability), x + 74, 180 + y, 14, b ? light : dim, 400, 'center')
    })
    const shift = (bands - 1) * 120
    c.translate(0, shift)
    text('Top ' + k + '   /   ' + rowTitle, 34, 239, 21, ink, 700, 'left', 374)
    text('命中 ' + count + ' 期', 434, 239, 17, green, 700)
    text('实际排名 ≤ ' + k + ' 即命中', w - 34, 239, 16, dim, 400, 'right')
    const xs = [87, 214, 361, 489, 621, 751, 889, 1045]
    rect(32, 270, 1096, 46, '#eef3f9', 7)
    ;['目标期', '日期', '市场', '命中', '实际组合', '实际排名', '随机基准', '选中概率质量'].forEach((s, i) =>
      heading(s, xs[i], 294, 'center', [dim, dim, dim, green, blue, purple, dim, dim][i]),
    )
    rows.forEach((r, i) => {
      const y = 343 + 52 * i
      rect(32, y - 26, 1096, 52, i % 2 ? '#f8fafc' : paper)
      rect(32, y + 25, 1096, 1, line)
      text(r.target_issue, xs[0], y, 17, ink, 500, 'center', 106)
      text(r.target_date, xs[1], y, 16, dim, 400, 'center')
      text(r.market, xs[2], y, 16, dim, 400, 'center')
      status(r, xs[3], y)
      code(r, xs[4], y)
      rank(r, xs[5], y)
      text((100 * r.baseline_probability).toFixed(3) + '%', xs[6], y, 16, dim, 400, 'center')
      text((100 * r.selected_probability_mass).toFixed(3) + '%', xs[7], y, 16, ink, 500, 'center')
    })
    text(
      maskTitle + '    ' + mask + '  ·  ' + rows[0].target_issue + ' – ' + rows[rows.length - 1].target_issue,
      34,
      h - shift - 37,
      15,
      dim,
      500,
    )
    text('历史回测仅供研究，不代表下一期命中概率', 1126, h - shift - 37, 15, dim, 400, 'right')
  } else {
    head(115)
    mast(28, 37)
    text(model + '    /    ' + total + ' 期滚动回测', 29, 82, 17, light)
    text(dates, 750, 40, 17, paper, 700, 'right')
    text(mask + '    /    ' + metrics.length + ' 档汇总', 750, 82, 16, light, 400, 'right')
    const xs = [80, 208, 352, 512, 682]
    const best = leaders(metrics)
    ;['Top-K', '命中期数', '命中率', '随机基准', '绝对提升'].forEach((s, i) => heading(s, xs[i], 150))
    metrics.forEach((m, i) => {
      const y = 202 + 52 * i,
        b = best.includes(m.k)
      rect(21, y - 25, 738, 50, b ? '#e0f7ef' : i % 2 ? paper : '#f5f8fb', 6)
      if (b) rect(21, y - 20, 4, 40, green, 2)
      text('Top ' + m.k, xs[0], y, 17, b ? green : ink, 700, 'center', 100)
      text(m.hits + ' / ' + m.n, xs[1], y, 17, dim, 400, 'center', 136)
      text(rate(m.hit_rate), xs[2], y, 24, blue, 700, 'center', 132)
      text(rate(m.baseline_probability), xs[3], y, 18, dim, 500, 'center')
      text(
        improvement(m.absolute_lift),
        xs[4],
        y,
        17,
        m.absolute_lift > 0 ? green : m.absolute_lift < 0 ? '#b13528' : dim,
        700,
        'center',
        145,
      )
    })
    const note = best.length ? '浅绿底标出较随机基准提升最多的档位。' : '各档命中率均未超过随机基准。'
    const warning = metrics.some((m) => m.significant_after_bonferroni)
      ? '通过校正的信号仍需独立样本复验。'
      : '经多重检验校正，各档均未达到显著水平。'
    text(note + warning, 29, h - 36, 16, dim, 400, 'left', 720)
  }
  try {
    return await new Promise<Blob>((resolve, reject) =>
      cv.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error('无法生成 PNG，请减少展示期数后重试'))),
        'image/png',
      ),
    )
  } finally {
    cv.width = cv.height = 0
  }
}
