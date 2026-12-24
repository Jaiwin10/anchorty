import { still } from './motion'

const POINTS = 90, SIDE = 50 // the canvas is wider than the rope on both sides, so the light is never cut off
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

export class RopeDrawing {
  private y = new Float32Array(POINTS)
  private v = new Float32Array(POINTS)
  private near = 0
  private nearX = 0
  private shown = 0
  private pointer = { x: -999, y: -999 }

  constructor(private canvas: HTMLCanvasElement, private colour: string) {}

  /** Draws until the returned function is called. */
  run(progress: () => number): () => void {
    const g = this.canvas.getContext('2d')
    if (!g) return () => {}
    let frame = 0, last = performance.now()
    this.shown = progress()
    const move = (e: PointerEvent) => { this.pointer = { x: e.clientX, y: e.clientY } }
    const loop = (now: number) => {
      const quiet = still()
      this.shown = quiet ? progress() : this.shown + (progress() - this.shown) * (1 - Math.exp((-(now - last) / 1000) * 3))
      last = now
      this.draw(g, this.shown, quiet ? 0 : now / 1000, quiet)
      frame = requestAnimationFrame(loop)
    }
    addEventListener('pointermove', move)
    frame = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(frame)
      removeEventListener('pointermove', move)
    }
  }

  private draw(g: CanvasRenderingContext2D, progress: number, t: number, quiet: boolean) {
    const { canvas, y, v } = this, box = canvas.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1)
    const w = box.width - SIDE * 2, h = box.height, mid = h / 2
    if (w <= 0) return
    if (canvas.width !== Math.round(box.width * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(box.width * dpr)
      canvas.height = Math.round(h * dpr)
    }
    const px = this.pointer.x - box.left - SIDE, py = this.pointer.y - box.top - mid
    const touching = !quiet && px > -20 && px < w + 20 && Math.abs(py) < h * 0.75
    this.near += ((touching ? 1 : 0) - this.near) * 0.12
    if (touching) this.nearX += (px - this.nearX) * 0.3

    // a string of springs: each point is pulled by its neighbours, towards rest, and by the pointer
    for (let pass = 0; pass < 2; pass++) {
      for (let i = 1; i < POINTS - 1; i++) {
        let force = (y[i - 1]! + y[i + 1]! - 2 * y[i]!) * 0.42 - y[i]! * 0.012
        if (touching) force += (clamp(py, -24, 24) - y[i]!) * Math.exp(-(((i / (POINTS - 1)) * w - px) ** 2) / 2600) * 0.1
        v[i] = (v[i]! + force) * 0.955
      }
      for (let i = 1; i < POINTS - 1; i++) y[i]! += v[i]!
    }
    const X = (i: number) => (i / (POINTS - 1)) * w
    const Y = (i: number) => mid + y[i]! + Math.sin((i / (POINTS - 1)) * Math.PI) * 5 + (quiet ? 0 : Math.sin(i * 0.16 + t * 1.6) * 1.4)
    const strand = (to: number, colour: string, twist: string) => {
      g.lineCap = 'round'
      g.lineWidth = 9
      g.strokeStyle = colour
      g.beginPath()
      for (let i = 0; i <= to; i++) g.lineTo(X(i), Y(i))
      g.stroke()
      g.lineWidth = 2
      g.strokeStyle = twist
      for (let i = 0; i <= to; i++) {
        g.beginPath()
        g.moveTo(X(i) - 3, Y(i) + 4)
        g.lineTo(X(i) + 3, Y(i) - 4)
        g.stroke()
      }
    }
    const glow = (x: number, cy: number, r: number, a: number) => {
      const light = g.createRadialGradient(x, cy, 0, x, cy, r)
      light.addColorStop(0, `rgba(220,255,90,${a})`)
      light.addColorStop(0.35, `rgba(200,255,60,${a * 0.35})`)
      light.addColorStop(1, 'rgba(200,255,60,0)')
      g.fillStyle = light
      g.fillRect(-SIDE, 0, w + SIDE * 2, h)
    }
    g.setTransform(dpr, 0, 0, dpr, SIDE * dpr, 0)
    g.clearRect(-SIDE, 0, w + SIDE * 2, h)
    const lit = Math.floor(clamp(progress, 0, 1) * (POINTS - 1))
    strand(POINTS - 1, this.colour, 'rgba(8,16,52,.4)')
    if (lit > 0) strand(lit, '#d6ff3f', 'rgba(70,110,0,.45)')
    g.globalCompositeOperation = 'lighter'
    glow(X(lit), Y(lit), h * 0.5, 0.75 + (quiet ? 0 : 0.12 * Math.sin(t * 5)))
    if (this.near > 0.02) {
      const x = clamp(this.nearX, 0, w)
      glow(x, Y(Math.round((x / w) * (POINTS - 1))), h * 0.5, (x <= X(lit) ? 0.95 : 0.3) * this.near)
    }
    g.globalCompositeOperation = 'source-over'
    g.fillStyle = '#f4ffc4'
    g.beginPath()
    g.arc(X(lit), Y(lit), 7, 0, Math.PI * 2)
    g.fill()
  }
}
