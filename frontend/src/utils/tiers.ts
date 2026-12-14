export const standardTiers = [1, 3, 6, 9, 18, 36, 72]
export const exactTiers = [...standardTiers, 128, 256, 512, 1024]

export function tiersFor(mask: string) {
  return mask === 'EXACT4' ? exactTiers : standardTiers
}
