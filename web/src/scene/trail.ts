const W = 224, H = 126
/** How strong the trail must be for the world below to show through. The shader uses the same number. */
export const SEEN = 0.4
/** What is left of a trail after so many seconds. */
export const left = (seconds: number) => Math.pow(0.976, seconds * 60)
/** How wide a stamp is, for a pointer moving so many pixels a frame. */
export const radius = (speed: number) => Math.min(21, 7 + speed * 0.42)

/** Whether this kind of pointer leads the reveal. A finger is there to scroll, so on touch it goes on wandering by itself. */
export const leads = (kind: string) => kind !== 'touch'

/** Where the pointer has been, as soft light on a small dark canvas. Overlapping stamps melt together like liquid. */
export class Trail {
  readonly canvas = document.createElement('canvas')
  private g: CanvasRenderingContext2D | null
  constructor() {
    this.canvas.width = W
    this.canvas.height = H
    this.g = this.canvas.getContext('2d')
  }
  clear() { this.g?.clearRect(0, 0, W, H) }
  fade(dt: number) {
    if (!this.g) return
    this.g.globalCompositeOperation = 'source-over'
    this.g.fillStyle = `rgba(0,0,0,${1 - left(dt)})`
    this.g.fillRect(0, 0, W, H)
  }
  /** Places run from 0 to 1. `shape` is the width of the screen divided by its height. */
  stamp(from: { x: number; y: number }, to: { x: number; y: number }, r: number, shape: number) {
    const g = this.g
    if (!g) return
    g.globalCompositeOperation = 'lighter'
    const size = r * (shape > 1 ? 1 : 0.7), squeeze = W / H / shape // the small canvas has its own shape, so circles need correcting
    for (let k = 0; k < 5; k++) {
      const x = (from.x + ((to.x - from.x) * k) / 4) * W, y = (from.y + ((to.y - from.y) * k) / 4) * H
      const light = g.createRadialGradient(0, 0, 0, 0, 0, size)
      light.addColorStop(0, 'rgba(255,255,255,.34)')
      light.addColorStop(1, 'rgba(255,255,255,0)')
      g.setTransform(squeeze, 0, 0, 1, x, y)
      g.fillStyle = light
      g.fillRect(-size, -size, size * 2, size * 2)
    }
    g.setTransform(1, 0, 0, 1, 0, 0)
  }
}
