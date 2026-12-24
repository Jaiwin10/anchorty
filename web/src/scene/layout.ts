import type { BuildState } from '../build/buildState'

const SHORT_OF_THE_BOTTOM = 0.9
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** 0 at the surface, 1 on the seabed. Only an agent that is ready gets to touch it. */
export function depthFor(b: BuildState): number {
  if (b.stage === 'ready' && (b.verdict === 'ready' || b.verdict === 'ready_with_caveats')) return 1
  return Math.min(SHORT_OF_THE_BOTTOM, b.progress * SHORT_OF_THE_BOTTOM)
}

/** How far down to look. Just short of the bottom, the seabed is already in view below the agent. */
export function cameraFor(depth: number): number {
  const inView = 0.965
  return depth <= SHORT_OF_THE_BOTTOM ? (depth / SHORT_OF_THE_BOTTOM) * inView : inView + ((depth - SHORT_OF_THE_BOTTOM) / (1 - SHORT_OF_THE_BOTTOM)) * (1 - inView)
}

export function fishSize(count: number, width: number): number {
  return clamp((width <= 760 ? 0.66 : 0.98) * Math.sqrt(24 / Math.max(24, count)), 0.4, 1)
}

/** Where the i-th of n failed fish comes to rest: centred rows, the last one lowest, the others stacked above it. */
export function failedSpot(i: number, n: number, half: number, size: number): { x: number; y: number } {
  const gap = 0.58 * size, perRow = Math.max(1, Math.floor((half * 2 - gap * 0.6) / gap)), row = Math.floor(i / perRow)
  const inRow = Math.min(perRow, n - row * perRow)
  return { x: ((i % perRow) - (inRow - 1) / 2) * gap, y: (row - (Math.ceil(n / perRow) - 1)) * 0.4 * size }
}
