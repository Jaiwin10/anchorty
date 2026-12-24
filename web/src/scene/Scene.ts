import { BufferAttribute, BufferGeometry, CanvasTexture, ColorManagement, DoubleSide, LinearSRGBColorSpace, Material, Mesh, Object3D, OrthographicCamera, PerspectiveCamera, PlaneGeometry, Points, RepeatWrapping, Scene as Stage, ShaderMaterial, Vector2, Vector3, WebGLRenderer } from 'three'
import { fish, type BuildState, type FishState } from '../build/buildState'
import { makeFeltTile } from '../look/felt'
import { fileTexture, makeAnchor, makeOctopus, pointsOn, RING_Y, School, type Uniforms } from './felt3d'
import { cameraFor, depthFor, failedSpot, fishSize } from './layout'
import { BACKDROP_FRAGMENT, BACKDROP_VERTEX, DOTS_FRAGMENT, DOTS_VERTEX, FILE_FRAGMENT, FILE_VERTEX } from './shaders'

export interface SceneInput {
  build: BuildState
  files: string[]
  /** No movement: draw the state as it is, and again only when it changes. */
  still: boolean
  /** Part of the screen is covered by the result, so the agent moves aside. */
  panel: boolean
  picked?: string
}
interface Swimmer { at: Vector3; speed: Vector3; yaw: number; roll: number; colour: number[]; pulse: number; dart: number; state?: FishState['state'] }

const clamp = (v: number, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v))
const mix = (a: number, b: number, t: number) => a + (b - a) * t
const ease = (a: number, b: number, v: number) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t) }
const COLOURS: Record<FishState['state'], number[]> = { waiting: [0.5, 0.66, 1, 0], passed: [0.93, 0.96, 0.62, 0.42], failed: [1, 0.42, 0.56, 0] }
const SHEETS = ['#f7e9c6', '#ffffff', '#dfe9ff']
const MOST_FILES = 5, DOTS = 5200

/** The sea, the anchor, the agent and its test questions. It only ever moves towards the state it is given. */
export class Scene {
  onLost?: () => void
  /** Told when the view goes below or above the surface, so words can change colour with it. */
  onUnder?: (under: boolean) => void
  private under?: boolean
  private renderer: WebGLRenderer
  private stage = new Stage()
  private backdrop = new Stage()
  private flat = new OrthographicCamera(-1, 1, 1, -1, 0, 1)
  private camera = new PerspectiveCamera(26, 1, 0.1, 50)
  private felt: CanvasTexture
  private tile = makeFeltTile()
  private shared: Uniforms
  private back: Uniforms
  private anchor
  private octopus
  private dots: Points<BufferGeometry, ShaderMaterial>
  private school?: School
  private swimmers: Swimmer[] = []
  private sheets: Mesh<PlaneGeometry, ShaderMaterial>[] = []
  private input?: SceneInput
  private shown: FishState[] = []

  private frame = 0
  private last = 0
  private time = 0
  private clock = 0 // seconds since the files were let go
  private gather = 0
  private knit = 0
  private depth = 0
  private aside = 0
  private slow = { ms: 0, frames: 0 }
  private detail = Math.min(devicePixelRatio || 1, 1.6)
  private pointer = { x: -999, y: -999, seen: false }
  private light = new Vector2(0.5, 0.5)
  private aim = new Vector2()
  private v = new Vector3()

  constructor(private canvas: HTMLCanvasElement) {
    ColorManagement.enabled = false // every colour here is mixed by the shaders, as drawn in the prototype
    this.renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' })
    this.renderer.outputColorSpace = LinearSRGBColorSpace
    this.renderer.autoClear = false
    this.camera.position.z = 2 / Math.tan((13 * Math.PI) / 180) // so the view is 4 units high at the agent
    this.felt = new CanvasTexture(this.tile)
    this.felt.wrapS = this.felt.wrapT = RepeatWrapping
    this.felt.anisotropy = 4

    const common = { uT: { value: 0 }, uFelt: { value: this.felt }, uRes: { value: new Vector2(1, 1) } }
    this.shared = { uT: common.uT, uFelt: common.uFelt, uLight: { value: new Vector3() }, uLit: { value: 0 } }
    this.back = { ...common, uCam: { value: 0 }, uGlow: { value: 0 }, uMouse: { value: this.light } }
    this.backdrop.add(new Mesh(new PlaneGeometry(2, 2), new ShaderMaterial({ uniforms: this.back, depthTest: false, depthWrite: false, vertexShader: BACKDROP_VERTEX, fragmentShader: BACKDROP_FRAGMENT })))

    this.anchor = makeAnchor(this.shared)
    this.octopus = makeOctopus(this.shared)
    const cloud = new BufferGeometry()
    cloud.setAttribute('position', new BufferAttribute(pointsOn(this.octopus.body.geometry, DOTS), 3))
    cloud.setAttribute('aR', new BufferAttribute(Float32Array.from({ length: DOTS * 4 }, Math.random), 4))
    this.dots = new Points(cloud, new ShaderMaterial({
      transparent: true, depthWrite: false, vertexShader: DOTS_VERTEX, fragmentShader: DOTS_FRAGMENT,
      uniforms: { uT: common.uT, uRes: common.uRes, uLight: this.shared.uLight!, uGather: { value: 0 }, uAlpha: { value: 0 }, uFrom: { value: new Vector3() }, uAt: { value: new Vector3() }, uSize: { value: 1 } },
    }))
    this.dots.frustumCulled = false
    this.dots.renderOrder = 6
    this.stage.add(this.anchor, this.octopus.body, this.dots)

    addEventListener('resize', this.resize)
    addEventListener('pointermove', this.move)
    canvas.addEventListener('webglcontextlost', this.lost)
    this.resize()
  }

  set(input: SceneInput): void {
    const first = !this.input, files = input.files.slice(0, MOST_FILES)
    if (first || files.join() !== this.input!.files.slice(0, MOST_FILES).join()) this.cutSheets(files)
    this.input = input
    this.shown = fish(input.build)
    if ((this.school?.count ?? 0) !== this.shown.length) this.stock(this.shown.length)
    const over = input.build.stage === 'ready' && this.knit < 1 // the build outran the picture
    if (input.still || over) this.jump()
    if (input.still) {
      cancelAnimationFrame(this.frame)
      this.frame = 0
    } else if (!this.frame) {
      this.last = performance.now()
      this.frame = requestAnimationFrame(this.loop)
    }
  }

  /** Go straight to where everything is heading. */
  jump(): void {
    if (!this.input) return
    this.clock = 99
    this.depth = cameraFor(depthFor(this.input.build))
    this.aside = this.input.panel ? 1 : 0
    this.gather = this.knit = this.input.build.draftReady ? 1 : 0
    if (!this.input.build.draftReady) this.gather = 0.42
    for (const s of this.swimmers) s.dart = 0
    this.step(0)
    this.swimmers.forEach((s, i) => {
      s.at.copy(this.target(i, new Vector3()))
      s.speed.set(0, 0, 0)
      const state = this.shown[i]!.state
      Object.assign(s, { state, colour: [...COLOURS[state]], pulse: 0, yaw: state === 'failed' ? 0.35 : i % 2 ? 0.3 : Math.PI - 0.3, roll: state === 'failed' ? Math.PI : 0 })
    })
    this.step(0)
    this.draw()
  }

  /** The test question under a point of the screen, if any. */
  fishAt(x: number, y: number): string | undefined {
    let nearest = 44, key: string | undefined
    const box = this.canvas.getBoundingClientRect()
    this.swimmers.forEach((s, i) => {
      this.v.copy(s.at).project(this.camera)
      const d = Math.hypot(((this.v.x + 1) / 2) * box.width + box.left - x, ((1 - this.v.y) / 2) * box.height + box.top - y)
      if (d < nearest) {
        nearest = d
        key = this.shown[i]?.key
      }
    })
    return key
  }

  dispose(): void {
    cancelAnimationFrame(this.frame)
    removeEventListener('resize', this.resize)
    removeEventListener('pointermove', this.move)
    this.canvas.removeEventListener('webglcontextlost', this.lost)
    this.cutSheets([])
    for (const root of [this.stage, this.backdrop]) discard(root)
    this.felt.dispose()
    this.renderer.dispose()
  }

  // ------------------------------------------------------------------ set-up
  private cutSheets(files: string[]) {
    for (const s of this.sheets) {
      this.stage.remove(s)
      ;(s.material.uniforms.uTex!.value as CanvasTexture).dispose()
      discard(s)
    }
    this.sheets = files.map((name, i) => {
      const sheet = new Mesh(new PlaneGeometry(1, 1.305, 12, 40), new ShaderMaterial({
        transparent: true, side: DoubleSide, depthTest: false, vertexShader: FILE_VERTEX, fragmentShader: FILE_FRAGMENT,
        uniforms: { uTex: { value: fileTexture(name, this.tile, SHEETS[i % 3]!) }, uPull: { value: 0 }, uTo: { value: new Vector3() }, uFrom: { value: new Vector3() }, uSize: { value: 1 }, uTilt: { value: 0 }, uAlpha: { value: 0 } },
      }))
      sheet.frustumCulled = false
      sheet.renderOrder = 5
      this.stage.add(sheet)
      return sheet
    })
  }
  private stock(count: number) {
    if (this.school) {
      this.stage.remove(this.school.mesh)
      discard(this.school.mesh)
    }
    this.school = undefined
    if (count) {
      this.school = new School(count, this.shared)
      this.stage.add(this.school.mesh)
    }
    this.swimmers = Array.from({ length: count }, (_, i) => this.swimmers[i] ?? {
      at: new Vector3((i % 2 ? 1 : -1) * (this.half + 1.5), Math.sin(i * 7) * 1.5, Math.cos(i * 5)), speed: new Vector3(), yaw: 0, roll: 0, colour: [...COLOURS.waiting], pulse: 0, dart: 0,
    })
  }

  // ---------------------------------------------------------------- the page
  private get half() { return (innerWidth / innerHeight) * 2 }
  private get narrow() { return innerWidth <= 760 }
  private resize = () => {
    this.renderer.setPixelRatio(this.detail)
    this.renderer.setSize(innerWidth, innerHeight, false)
    this.renderer.getDrawingBufferSize(this.back.uRes!.value as Vector2)
    this.camera.aspect = innerWidth / innerHeight
    this.camera.updateProjectionMatrix()
    if (this.input?.still) this.jump()
  }
  private move = (e: PointerEvent) => { this.pointer = { x: e.clientX, y: e.clientY, seen: true } }
  private lost = (e: Event) => {
    e.preventDefault()
    cancelAnimationFrame(this.frame)
    this.onLost?.()
  }
  private loop = (now: number) => {
    this.frame = requestAnimationFrame(this.loop)
    const ms = now - this.last
    this.last = now
    this.watchSpeed(ms)
    // Small steps keep the movement right, several of them keep a slow machine in time with the build.
    for (let left = Math.min(0.6, ms / 1000); left > 0; left -= 0.1) this.step(Math.min(0.1, left))
    this.draw()
  }
  /** Fewer pixels when frames come too slowly. A long gap means the tab was hidden, which says nothing. */
  private watchSpeed(ms: number) {
    if (ms > 1000) return
    this.slow.ms += ms
    if (++this.slow.frames < 40 && this.slow.ms < 1500) return
    const each = this.slow.ms / this.slow.frames
    this.slow = { ms: 0, frames: 0 }
    if (each > 26 && this.detail > 0.55) {
      this.detail = Math.max(0.55, this.detail * (each > 60 ? 0.6 : 0.8))
      this.resize()
    }
  }

  // -------------------------------------------------------------- one moment
  private get agentAt() { return this.octopus.body.position }

  /** Where a swimmer wants to be. */
  private target(i: number, out: Vector3): Vector3 {
    const { build, panel, still } = this.input!, state = this.shown[i]!.state, agent = this.agentAt, half = this.half, narrow = this.narrow, count = this.shown.length
    const ready = depthFor(build) === 1
    if (state === 'failed') {
      const failed = this.shown.flatMap((f, j) => (f.state === 'failed' ? [j] : [])), size = fishSize(count, innerWidth)
      const room = panel && !narrow ? Math.min(half * 0.53 - 0.32, 1.7) : Math.min(half * 0.92, 2.6), spot = failedSpot(failed.indexOf(i), failed.length, room, size)
      const floor = narrow ? (panel ? -0.3 : -0.86) : panel ? (ready ? -1.55 : -1.3) : -1.02
      return out.set(agent.x + spot.x, floor - spot.y + (still ? 0 : Math.sin(this.time * 1.2 + i) * 0.03), 1.05)
    }
    if (this.swimmers[i]!.dart > 0) return out.set(agent.x + (i % 2 ? 0.95 : -0.95), agent.y + 0.12, 1)
    const angle = i * 2.399 + (still ? 0 : this.time * (0.16 + 0.05 * (i % 3))), ring = narrow ? 0.92 + 0.14 * (i % 3) : 1.42 + 0.27 * (i % 4)
    let x = agent.x + Math.cos(angle) * ring * (narrow ? 1 : Math.min(1.22, half / 2.9))
    let y = (narrow ? 0.05 : -0.1) + Math.sin(angle) * (narrow ? 0.95 : 1) + Math.sin(i * 5.1) * 0.16
    if (narrow) {
      x = clamp(x, -half * 0.86, half * 0.86)
      y = panel ? Math.abs(y) * 0.5 + 0.55 : clamp(y, -0.62, 0.78)
    } else if (panel) x = Math.max(x, agent.x - 1.12)
    else if (y > 0.35 && Math.abs(x) > half * 0.2) y = 0.35 - (y - 0.35) * 0.4 // clear of the words at the top
    return out.set(x, y, -0.35 + Math.sin(angle * 2 + i) * 0.45)
  }

  private step(dt: number) {
    const input = this.input
    if (!input) return
    const { build, still, panel } = input, narrow = this.narrow, half = this.half
    this.time += dt
    this.clock += dt
    const t = still ? 4 : this.time, sway = (speed: number, by: number) => (still ? 0 : Math.sin(this.time * speed) * by)
    this.shared.uT!.value = t

    // the pointer carries a light
    const seen = this.pointer.seen && !still, mx = seen ? this.pointer.x / innerWidth : 0.5, my = seen ? this.pointer.y / innerHeight : 0.5
    this.light.lerp(this.aim.set(mx, 1 - my), 0.14)
    ;(this.shared.uLight!.value as Vector3).set((this.light.x - 0.5) * 2 * half, (this.light.y - 0.5) * 4, 0.75)

    const deep = depthFor(build)
    this.depth = Math.max(this.depth, mix(this.depth, cameraFor(deep), 1 - Math.exp(-dt * 0.9)))
    if (cameraFor(deep) < this.depth - 0.05 && build.progress < 0.2) this.depth = mix(this.depth, cameraFor(deep), 1 - Math.exp(-dt * 0.9)) // a new build began
    const wet = ease(0.03, 0.1, this.depth)
    if (this.under !== this.depth > 0.075) this.onUnder?.((this.under = this.depth > 0.075))
    this.back.uCam!.value = this.depth
    this.back.uGlow!.value = seen ? wet : 0
    this.shared.uLit!.value = seen ? mix(0.25, 2.1, wet) : 0

    // anchor
    this.aside = mix(this.aside, panel ? 1 : 0, 1 - Math.exp(-dt * 2.5))
    const landed = ease(0.965, 1, this.depth), ax = narrow ? 0 : half * 0.47 * this.aside
    const size = narrow ? 0.34 : 0.66, ay = (narrow ? mix(0.44, 1, this.aside) : 0.96) - (narrow ? 0 : landed * 0.3)
    this.anchor.position.set(ax, ay + sway(1.1, 0.035) * (1 - landed), 0)
    this.anchor.scale.setScalar(size)
    this.anchor.rotation.set((my - 0.5) * 0.22, (still ? -0.35 : Math.sin(this.time * 0.6) * 0.3 - 0.3) + (mx - 0.5) * 0.7, sway(0.9, 0.045))
    const ring = this.v.set(0, RING_Y * size, 0).applyEuler(this.anchor.rotation).add(this.anchor.position).clone()

    // files go into the ring one after another
    this.sheets.forEach((sheet, i, all) => {
      const u = sheet.material.uniforms, q = this.clock - i * 0.55
      sheet.visible = q >= 0 && q < 3.2
      if (!sheet.visible) return
      const lift = ease(0, 1.1, q), from = i - (all.length - 1) / 2
      ;(u.uFrom!.value as Vector3).set(from * (narrow ? 0.62 : 1.05), mix(-2.6, -0.72, 1 - (1 - lift) ** 3), 0)
      u.uSize!.value = mix(0.35, narrow ? 0.55 : 0.82, lift)
      u.uTilt!.value = from * -0.1 * lift
      u.uAlpha!.value = ease(0, 0.3, q)
      u.uPull!.value = ease(1.35, 3, q)
      ;(u.uTo!.value as Vector3).copy(ring)
    })

    // dots drift until there is a draft, then become it
    const released = this.clock > (this.sheets.length ? 1.6 : 0)
    if (released) this.gather = build.draftReady ? Math.min(1, this.gather + dt / 5) : Math.min(0.42 + sway(0.35, 0.05), this.gather + dt / 8)
    if (build.draftReady && this.gather >= 0.86) this.knit = Math.min(1, this.knit + dt / 2.2)
    const scale = narrow ? 0.72 : 0.98, oy = (narrow ? mix(-0.1, 0.42, this.aside) : -0.42) - (narrow ? 0 : landed * 0.36)
    this.agentAt.set(this.anchor.position.x, oy + sway(1.3, 0.05) * (1 - landed), 0.45)
    const cloud = this.dots.material.uniforms, fade = 1 - ease(0.55, 1, this.knit)
    this.dots.visible = released && fade > 0 && !(still && !build.draftReady)
    cloud.uGather!.value = this.gather
    cloud.uAlpha!.value = fade
    cloud.uSize!.value = scale
    ;(cloud.uFrom!.value as Vector3).copy(ring)
    ;(cloud.uAt!.value as Vector3).copy(this.agentAt)

    const { body, face, eyes } = this.octopus
    body.visible = this.knit > 0
    body.scale.setScalar(scale * (0.94 + 0.06 * this.knit))
    body.material.uniforms.uCut!.value = this.knit >= 1 ? 9 : mix(-1.1, 1, this.knit)
    body.rotation.set((my - 0.5) * 0.35, clamp((mx - 0.5) * 1.1 - 0.16 * this.aside, -0.6, 0.6), sway(0.8, 0.05))
    face.visible = this.knit > 0.93
    for (const eye of eyes) eye.scale.y = !still && this.time % 4.3 < 0.13 ? 0.12 : 1

    // the questions
    if (!this.school) return
    const big = fishSize(this.shown.length, innerWidth), blend = 1 - Math.pow(0.02, dt), want = new Vector3(), light = this.shared.uLight!.value as Vector3
    this.swimmers.forEach((s, i) => {
      const f = this.shown[i]!, failed = f.state === 'failed'
      if (s.state !== f.state) {
        if (s.state && f.state !== 'waiting') Object.assign(s, { pulse: 1, dart: 0.8 })
        s.state = f.state
      }
      s.pulse *= Math.pow(0.08, dt)
      s.dart = Math.max(0, s.dart - dt)
      this.target(i, want)
      s.speed.lerp(want.sub(s.at).multiplyScalar(failed ? 2.6 : 3.2), blend).clampLength(0, 4.5)
      if (seen && !failed) {
        const dx = s.at.x - light.x, dy = s.at.y - light.y, d = dx * dx + dy * dy
        if (d < 0.35 && d > 0.03) s.speed.add(this.v.set(dx, dy, 0).multiplyScalar((0.35 - d) * 140 * dt))
      }
      s.at.addScaledVector(s.speed, dt)
      if (dt) {
        const turn = (failed ? 0.35 : Math.atan2(-s.speed.z, s.speed.x)) - s.yaw
        s.yaw += Math.atan2(Math.sin(turn), Math.cos(turn)) * blend
        s.roll = mix(s.roll, failed ? Math.PI : clamp(s.speed.y * 0.25, -0.5, 0.5) * (Math.cos(s.yaw) < 0 ? -1 : 1), 0.08)
        s.colour = s.colour.map((c, k) => mix(c, COLOURS[f.state][k]!, 0.12))
      }
      const glow = [...s.colour]
      glow[3]! += f.state === 'passed' ? s.pulse * 0.7 : 0
      this.school!.put(i, s.at, big * (1 + s.pulse * 0.45 + (input.picked === f.key ? 0.25 : 0)), s.yaw, s.roll, failed || still ? 0.1 : 0.6 + (i % 5) * 0.12, glow)
    })
    this.school.flush()
  }

  private draw() {
    this.renderer.clear()
    this.renderer.render(this.backdrop, this.flat)
    this.renderer.clearDepth()
    this.renderer.render(this.stage, this.camera)
  }
}

function discard(root: Object3D) {
  root.traverse((o) => {
    if (!(o instanceof Mesh || o instanceof Points)) return
    ;(o.geometry as BufferGeometry).dispose()
    ;(o.material as Material).dispose()
  })
}
