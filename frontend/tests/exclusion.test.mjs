import test from 'node:test'
import assert from 'node:assert/strict'
import { subtractCodes, parseCodes } from '../src/utils/codeExclusion.ts'
import { compactCodes } from '../src/utils/compactCodes.ts'
import { clearRecentCodes, recentCodes, rememberCodes, sendRanking } from '../src/utils/recentCodes.ts'

const sample = ['8XX4','2XX4','9XX4','0XX4','8XX2','6XX4','4XX4','3XX4','8XX5']
test('seven merged rows expand to exactly 36 exclusions with or without literal backslashes', () => {
  const lines = ['0123456789XX4', '2XX0125678', '9XX0125678', '1XX02678', '045XX6', '5XX05', '03XX7']
  const universe = Array.from({length: 100}, (_, i) => Math.floor(i / 10) + 'XX' + (i % 10))
  // Expected tails for each first digit, enumerated independently of the parser.
  const tails = ['467','024678','01245678','47','46','0456','4','4','4','01245678']
  const excluded = universe.filter(code => tails[Number(code[0])].includes(code[3]))
  assert.equal(excluded.length, 36)
  const kept = universe.filter(code => !excluded.includes(code)).slice(0, 36)
  const source = excluded.concat(kept)
  for (const separator of ['\n', '\\\r\n', '\\\n', '\\']) {
    const text = lines.join(separator)
    for (const original of [source.join('\n'), compactCodes(source)]) {
      const result = subtractCodes(original, [text, '2xx4'])
      assert.equal(result.error, '')
      assert.equal(result.duplicates, 1)
      assert.deepEqual(new Set(result.removed), new Set(excluded))
      assert.deepEqual(new Set(result.kept), new Set(kept))
      const merged = compactCodes(result.kept)
      assert.doesNotMatch(merged, /[x\\]/)
      assert.deepEqual(parseCodes(merged).codes, new Set(kept))
    }
    assert.deepEqual(subtractCodes(text, ['0123456789XX4']).kept.length, 26)
  }
})
test('manual combinations, partial matches, duplicates and formatting', () => {
  const merged = '0234689XX4\n8XX25'
  assert.equal(compactCodes(sample), merged)
  const r = subtractCodes(merged, ['0xx4，8XX2  1XX1', '8XX2\r\n8XX5;2XX4'])
  assert.deepEqual(r.kept, ['3XX4','4XX4','6XX4','8XX4','9XX4'])
  assert.equal(compactCodes(r.kept), '34689XX4')
  assert.equal(r.duplicates, 1)
  assert.deepEqual(r.unmatched, ['1XX1'])
  assert.deepEqual(subtractCodes('0001 0002 0001', ['000[12]']).kept, [])
  assert.deepEqual(subtractCodes('12[35]X', ['125x']).kept, ['123X'])
})
test('rank exclusions plus multiple manual lists round trip across all six markets', () => {
  for (const shape of ['DXXD','DDDX','DDXD','DXDD','XDDD','DDDD']) {
    const codes = Array.from({length:72}, (_, i) => {
      const digits = [...String((i * 17) % 100).padStart(shape.replaceAll('X','').length, '0')]
      return shape.replaceAll('D', () => digits.shift())
    })
    for (const n of [0,1,3,6,9,12,18,36,71,72]) {
      const manual = [codes[0],codes[40],codes[68]]
      const result = subtractCodes(codes.join('\n'), [manual.join('、'), codes[40]], n)
      assert.equal(result.error, '')
      assert.deepEqual(result.kept, codes.slice(n).filter(code => !manual.includes(code)))
      assert.deepEqual(parseCodes(compactCodes(result.kept)).codes, new Set(result.kept))
      assert.equal(result.removed.length + result.kept.length, 72)
    }
  }
})
test('invalid input and mixed layouts fail closed', () => {
  for (const bad of ['not-code','1XX','123X','0001','8XX[2','12XX34','12X[45]']) {
    const result = subtractCodes('0XX4', ['0XX5',bad])
    assert.ok(result.error)
    assert.deepEqual(result.kept, [])
  }
  for (const n of [-1,2,1.5,NaN]) assert.ok(subtractCodes('0XX4',[],n).error)
})
test('two latest compatible copied lists and explicit rank transfer', () => {
  rememberCodes('p5/1/HT',sample.slice(0,3))
  rememberCodes('p5/1/HT',sample)
  assert.equal(recentCodes().exclusion, sample.slice(0,3).join('\n'))
  rememberCodes('qxc/1/HT',sample)
  assert.equal(recentCodes().exclusion, '')
  sendRanking('ranking', sample)
  assert.equal(recentCodes().source,sample.join('\n'))
  clearRecentCodes()
  assert.equal(recentCodes(),null)
})
