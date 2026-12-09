/** Each output line combines only one varying digit, preserving the candidate set. */
export function compactCodes(candidates: string[]): string {
  const remaining = new Set(candidates.map((code) => code.toUpperCase()))
  const lines: string[] = []
  while (remaining.size) {
    const groups = new Map<string, string[]>()
    for (const code of remaining) {
      for (let i = 0; i < code.length; i++) {
        if (!/\d/.test(code[i])) continue
        const pattern = code.slice(0, i) + '*' + code.slice(i + 1)
        const members = groups.get(pattern)
        if (members) members.push(code)
        else groups.set(pattern, [code])
      }
    }
    let bestPattern = ''
    let best: string[] = []
    for (const [pattern, members] of groups) {
      if (members.length > best.length) {
        bestPattern = pattern
        best = members
      }
    }
    if (best.length < 2) {
      lines.push(...remaining)
      break
    }
    const position = bestPattern.indexOf('*')
    const digits = best.map((code) => code[position]).sort().join('')
    const headTail = /^[\d*]XX[\d*]$/.test(bestPattern)
    lines.push(bestPattern.replace('*', headTail ? digits : `[${digits}]`))
    for (const code of best) remaining.delete(code)
  }
  return lines.join('\n')
}
