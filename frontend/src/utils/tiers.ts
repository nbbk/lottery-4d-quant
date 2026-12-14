export const standardTiers = [1, 3, 6, 9, 18, 36, 72]
export const tripleTiers = [...standardTiers, 128, 256, 512]
export const exactTiers = [...tripleTiers, 1024]

export function tiersFor(mask: string) {
  if (mask === 'EXACT4') return exactTiers
  return ['T123', 'T124', 'T134', 'T234'].includes(mask) ? tripleTiers : standardTiers
}

export function exclusionTiers(layout: string) {
  if (layout === 'DDDD') return exactTiers
  return ['DDDX', 'DDXD', 'DXDD', 'XDDD'].includes(layout) ? tripleTiers : standardTiers
}
