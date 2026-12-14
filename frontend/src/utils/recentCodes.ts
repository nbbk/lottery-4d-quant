// Tab memory only. Never read the system clipboard or upload these lists.
interface CandidateCopy {
  context: string
  text: string
  size: number
}
const recent: CandidateCopy[] = []
let ranking: { source: string; exclusion: string; title: string } | null = null
export function sendRanking(title: string, codes: string[]) {
  ranking = { title, source: codes.join('\n'), exclusion: '' }
}
export function rememberCodes(context: string, codes: string[]) {
  ranking = null
  const text = codes.join('\n')
  if (!text || (recent[0]?.context === context && recent[0].text === text)) return
  recent.unshift({ context, text, size: codes.length })
  recent.splice(2)
}
export function recentCodes() {
  if (ranking) return ranking
  const [latest, previous] = recent
  if (!latest) return null
  if (previous?.context !== latest.context) return { source: latest.text, exclusion: '', title: '' }
  const [a, b] = latest.size >= previous.size ? [latest, previous] : [previous, latest]
  return { source: a.text, exclusion: b.text, title: '' }
}
export function clearRecentCodes() {
  ranking = null
  recent.length = 0
}
