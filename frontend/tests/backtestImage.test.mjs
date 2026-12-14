import test from 'node:test'
import assert from 'node:assert/strict'
import {
  rate,
  improvement,
  leaders,
  layoutPoster,
  pagePlan,
  renderPoster,
  templates,
} from '../src/utils/backtestImage.ts'

function example(n = 100) {
  const job = {
    id: 'a',
    k_values: [9],
    summary: {
      evaluated_targets: n,
      metrics: [
        {
          mask: 'HT',
          k: 9,
          n,
          hits: 1,
          hit_rate: 1 / n,
          baseline_probability: 0.09,
          absolute_lift: 1 / n - 0.09,
        },
      ],
    },
  }
  const options = {
    job,
    game: '排列5',
    model: '位置贝叶斯',
    mask: 'HT',
    k: 9,
    limit: 10,
    template: 'phone',
    page: 1,
  }
  const rows = Array.from({ length: n }, (_, i) => ({
    job_id: 'a',
    target_issue: String(n - i),
    mask: 'HT',
    k: 9,
    hit: i === 0,
    actual_candidate: '0XX1',
    actual_rank: i ? 10 : 9,
    baseline_probability: 0.09,
    selected_probability_mass: 0.1,
  }))
  return { options, rows }
}

test('retain small probabilities, signed deltas and tied leaders', () => {
  assert.equal(rate(0.0001), '0.01%')
  assert.equal(rate(0.000029), '0.003%')
  assert.equal(improvement(0.16 - 0.09), '+7 个百分点')
  assert.equal(improvement(-0.01), '-1 个百分点')
  const ms = [9, 18, 36].map((k, i) => ({ k, absolute_lift: [0.16 - 0.09, 0.25 - 0.18, -0.01][i] }))
  assert.deepEqual(leaders(ms), [9, 18])
  assert.deepEqual(leaders(ms.slice(2)), [])
})
test('summary stays on the full run when changing visible detail count', () => {
  const { options, rows } = example()
  const phone = layoutPoster(options, rows)
  assert.equal(phone.rows.length, 10)
  assert.equal(phone.metric.n, 100)
  assert.equal(phone.plan.query, 100)
  assert.equal(layoutPoster({ ...options, template: 'summary' }, []).plan.query, 0)
  for (const limit of [5, 10, 17, 20, 30, 50, 100]) {
    const full = layoutPoster({ ...options, template: 'full', limit }, rows.slice(0, limit))
    assert.equal(full.rows.length, limit)
    assert.ok(full.w * full.h * full.scale ** 2 < 15000000)
    assert.ok(full.h * full.scale <= 8101)
  }
})
test('page windows cover custom lengths, reject invalid counts and stale or incomplete data', () => {
  assert.deepEqual(pagePlan(400, 205, 3, 'phone'), { offset: 200, visible: 5, pages: 3, query: 5 })
  for (const n of [0, -1, 12.5, 101, NaN]) assert.throws(() => pagePlan(100, n, 1, 'full'))
  assert.throws(() => pagePlan(100, 99, 2, 'phone'))
  const { options, rows } = example()
  assert.throws(() => layoutPoster(options, rows.slice(1)))
  for (const patch of [
    { k: 1 },
    { mask: 'T123' },
    { job_id: 'b' },
    { hit: false },
    { target_issue: rows[2].target_issue },
  ]) {
    assert.throws(() => layoutPoster(options, [{ ...rows[0], ...patch }, ...rows.slice(1)]))
  }
})
test('all templates draw current values without losing placeholders and release the canvas', async (t) => {
  const { options, rows } = example()
  const labels = []
  const context = new Proxy(
    { fillText: (label) => labels.push(label), createLinearGradient: () => ({ addColorStop() {} }) },
    {
      get: (target, key) => target[key] ?? (() => {}),
    },
  )
  const canvas = {
    getContext: () => context,
    toBlob: (callback) => callback(new Blob([], { type: 'image/png' })),
  }
  globalThis.document = { createElement: () => canvas }
  t.after(() => {
    delete globalThis.document
  })
  for (const template of Object.keys(templates)) {
    labels.length = 0
    const input = template === 'summary' ? [] : template === 'phone' ? rows : rows.slice(0, 10)
    const image = await renderPoster({ ...options, template }, input)
    assert.equal(image.type, 'image/png')
    assert.equal(canvas.width, 0)
    assert.ok(labels.includes('1%'))
    if (template !== 'summary') {
      assert.ok(labels.join('').includes('0XX1'))
      assert.equal(labels.filter((v) => v === '未中').length, 9)
    }
  }
})
test('HT, triples and EXACT4 have 7, 10 and 11 tiers, with old reports preserved', async () => {
  const { tiersFor } = await import('../src/utils/tiers.ts')
  const levels = [1, 3, 6, 9, 18, 36, 72]
  const extended = [...levels, 128, 256, 512, 1024]
  assert.deepEqual(tiersFor('EXACT4'), extended)
  assert.deepEqual(tiersFor('HT'),levels)
  for (const mask of ['T123','T124','T134','T234']) assert.deepEqual(tiersFor(mask),extended.slice(0,-1))
  const { options } = example()
  options.template = 'summary'
  options.job.k_values = extended
  options.job.summary.k_by_mask = { HT: levels, T123: extended.slice(0,-1), EXACT4: extended }
  options.job.summary.metrics = Object.entries(options.job.summary.k_by_mask).flatMap(
    ([mask, tiers]) => tiers.map(k => ({mask, k, n:100}))
  )
  assert.equal(layoutPoster(options,[]).metrics.length,7)
  assert.equal(layoutPoster({...options,mask:'T123',k:512},[]).metrics.length,10)
  assert.throws(()=>layoutPoster({...options,mask:'T123',k:1024},[]))
  const exact = { ...options, mask:'EXACT4', k:1024 }
  assert.equal(layoutPoster(exact,[]).metrics.length,11)
  assert.equal(layoutPoster({...exact,template:'full'},example().rows.slice(0,10).map(r=>({
    ...r,mask:'EXACT4',k:1024,hit:true
  }))).bands,2)
  assert.throws(()=>layoutPoster({...options,k:1024},[]))
  delete options.job.summary.k_by_mask
  options.job.summary.metrics = options.job.summary.metrics.filter(m=>m.k<=72)
  options.job.k_values = levels
  assert.equal(layoutPoster({...exact,k:72},[]).metrics.length,7)
})

test('copy, merge and exclude 512 groups in every triple layout', async () => {
  const { exclusionTiers } = await import('../src/utils/tiers.ts')
  const { compactCodes } = await import('../src/utils/compactCodes.ts')
  const { subtractCodes, parseCodes } = await import('../src/utils/codeExclusion.ts')
  for (const pos of [0,1,2,3]) {
    const codes=Array.from({length:512},(_,i)=>{
      const digits=String(i).padStart(3,'0')
      return digits.slice(0,pos)+'X'+digits.slice(pos)
    })
    const source=codes.join('\n')
    assert.deepEqual(exclusionTiers(parseCodes(source).layout).slice(-3),[128,256,512])
    assert.deepEqual(parseCodes(compactCodes(codes)).codes,new Set(codes))
    assert.deepEqual(subtractCodes(source,[],256).kept,codes.slice(256))
  }
})

test('copy and exclude 1024 four-digit codes without losing leading zeros', async () => {
  const { compactCodes } = await import('../src/utils/compactCodes.ts')
  const { subtractCodes } = await import('../src/utils/codeExclusion.ts')
  const codes = Array.from({length:1024},(_,i)=>String(i).padStart(4,'0'))
  const result = subtractCodes(codes.join('\n'),[compactCodes(codes.slice(0,256))],128)
  assert.equal(result.error,'')
  assert.deepEqual(result.kept,codes.slice(256))
})
