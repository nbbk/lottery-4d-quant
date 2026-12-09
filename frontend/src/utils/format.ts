export const gameName = (game: string): string => (game === 'p5' ? '排列5' : '7星彩')

export const modelName = (model: string): string => {
  const names: Record<string, string> = {
    uniform: '均匀随机基准',
    ensemble: '综合四种模型',
    bayesian_position: '位置贝叶斯',
    decay_position: '指数衰减位置',
    pairwise_bayesian: '两位联合贝叶斯',
  }
  return names[model] ?? model
}

export const maskName = (mask: string): string => {
  const names: Record<string, string> = {
    HT: '头尾 P1XXP4',
    T123: '三字 P1P2P3X',
    T124: '三字 P1P2XP4',
    T134: '三字 P1XP3P4',
    T234: '三字 XP2P3P4',
    EXACT4: '四字完全定位',
  }
  return names[mask] ?? mask
}

export const percent = (value: number, digits = 2): string => `${(value * 100).toFixed(digits)}%`

export const dateTime = (value: string | null | undefined): string => {
  if (!value) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}
