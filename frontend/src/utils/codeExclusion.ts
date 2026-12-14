// Accept the six four-position layouts and the exact notation produced by compactCodes.
const layouts = new Set(['DXXD', 'DDDX', 'DDXD', 'DXDD', 'XDDD', 'DDDD'])

function expand(token: string): string[] {
  const ht = /^(\d{1,10})XX(\d{1,10})$/.exec(token)
  if (ht && (ht[1].length === 1 || ht[2].length === 1)) {
    return [...ht[1]].flatMap(first => [...ht[2]].map(last => first + 'XX' + last))
  }
  const bracket = /^([\dX]{0,3})\[(\d{1,10})\]([\dX]{0,3})$/.exec(token)
  if (bracket) return [...bracket[2]].map(d => bracket[1] + d + bracket[3])
  return [token]
}

export function parseCodes(text: string) {
  const codes = new Set<string>()
  let duplicates = 0
  let layout = ''
  let error = ''
  for (const [index, line] of text.split(/\r\n?|\n/).entries()) {
    // A pasted list can use literal backslashes as line separators.
    for (const token of line.toUpperCase().split(/[\s,，、;；\\]+/).filter(Boolean)) {
      for (const code of expand(token)) {
        const shape = code.replace(/\d/g, 'D')
        if (!layouts.has(shape)) error = '无法识别「' + token.slice(0, 24) + '」'
        else if (layout && shape !== layout) error = '混用了不同定位方式'
        if (error) return { codes, duplicates, layout, error: '第 ' + (index + 1) + ' 行' + error }
        layout = shape
        if (codes.has(code)) duplicates++
        codes.add(code)
      }
    }
  }
  return { codes, duplicates, layout, error }
}

export function subtractCodes(original: string, exclusions: string[], prefix = 0) {
  const source = parseCodes(original)
  const lists = exclusions.map(parseCodes)
  let error = source.error ? '原组码 · ' + source.error : ''
  if (!error && (!Number.isInteger(prefix) || prefix < 0 || prefix > source.codes.size)) {
    error = '排除数量应为 0 至 ' + source.codes.size + ' 的整数'
  }
  const excluded = new Set<string>()
  let duplicates = 0
  let layout = source.layout
  for (const [i, list] of lists.entries()) {
    const mismatch = layout && list.layout && layout !== list.layout
    const issue = list.error || (mismatch ? '定位方式不一致，请检查 X 的位置' : '')
    if (issue && !error) error = '排除名单 ' + (i + 1) + ' · ' + issue
    layout ||= list.layout
    duplicates += list.duplicates
    for (const code of list.codes) {
      if (excluded.has(code)) duplicates++
      excluded.add(code)
    }
  }
  const kept: string[] = []
  const removed: string[] = []
  const unmatched: string[] = []
  if (!error && source.codes.size) {
    let rank = 0
    for (const code of source.codes) {
      rank++
      if (rank <= prefix || excluded.has(code)) removed.push(code)
      else kept.push(code)
    }
    for (const code of excluded) if (!source.codes.has(code)) unmatched.push(code)
  }
  return { source, lists, excluded, duplicates, error, kept, removed, unmatched }
}
