/** The felt creatures that live on working screens, as pictures. Made of the same felt as the live scene (src/scene/felt3d.ts).
 *  Render them with `node scripts/art/render.mjs` while `npm run dev` is running. */
import {
  CapsuleGeometry, CatmullRomCurve3, ConeGeometry, CylinderGeometry, Group, LatheGeometry, Matrix4, Mesh, MeshBasicMaterial, Object3D, QuadraticBezierCurve3, Quaternion, SphereGeometry, TorusGeometry, TubeGeometry, Vector2, Vector3,
} from 'three'
import { felted, makeOctopus, place, sew, type Part, type Uniforms } from '../../src/scene/felt3d'

type Point = [number, number, number]
const INK = '#0c1748', CREAM = '#ffe7ad', BLUE = '#3f69ef', ROSE = '#ff8fa9', LIME = '#dcff55'

/** A bent, tapering tube with round ends. */
function limb(points: Point[], colour: string, thick: number, thin = thick, steps = 44): Part[] {
  const curve = new CatmullRomCurve3(points.map((p) => new Vector3(...p))), around = 16
  const shape = new TubeGeometry(curve, steps, 1, around), p = shape.getAttribute('position'), n = shape.getAttribute('normal'), c = new Vector3()
  for (let j = 0; j < p.count; j++) {
    const t = Math.floor(j / (around + 1)) / steps, r = thick + (thin - thick) * t
    curve.getPointAt(t, c)
    p.setXYZ(j, c.x + n.getX(j) * r, c.y + n.getY(j) * r, c.z + n.getZ(j) * r)
  }
  const cap = (at: Point, r: number): Part => ({ shape: new SphereGeometry(r, 16, 12), colour, at: place(...at) })
  return [{ shape, colour }, cap(points[0]!, thick), cap(points.at(-1)!, thin)]
}
const ball = (colour: string, at: Point, r: number, s: Point = [1, 1, 1], turn: Point = [0, 0, 0]): Part => ({ shape: new SphereGeometry(r, 40, 30), colour, at: place(...at, ...turn, s) })
const profile = (points: [number, number][]) => new LatheGeometry(points.map(([x, y]) => new Vector2(x, y)), 48)

function eye(at: Point, r: number, look: Point = [0, 0, 0]): Object3D {
  const g = new Group(), pupil = new Mesh(new SphereGeometry(r, 28, 20), new MeshBasicMaterial({ color: INK })), shine = new Mesh(new SphereGeometry(r * 0.29, 12, 8), new MeshBasicMaterial({ color: '#fff6dc' }))
  pupil.scale.z = 0.5
  shine.position.set(-r * 0.3, r * 0.36, r * 0.47)
  g.add(pupil, shine)
  g.position.set(...at)
  g.rotation.set(...look)
  return g
}
function smile(at: Point, wide: number, deep: number, thick = 0.012): Object3D {
  const curve = new QuadraticBezierCurve3(new Vector3(-wide, 0, 0), new Vector3(0, -deep, 0.015), new Vector3(wide, 0, 0))
  const m = new Mesh(new TubeGeometry(curve, 16, thick, 8), new MeshBasicMaterial({ color: INK }))
  m.position.set(...at)
  return m
}
const FUR = { shells: 20, length: 0.05, scale: 1.05, ambient: 1.08 }

/** Letters from visitors: pale glass, a cork, and a rolled page behind the front of the glass. */
function bottle(shared: Uniforms): Object3D {
  const glass = '#a9cbff', page = '#fff0c4'
  const g = felted(sew([
    { shape: profile([[0, -0.86], [0.27, -0.86], [0.36, -0.81], [0.395, -0.7], [0.4, -0.2], [0.395, 0.1], [0.34, 0.3], [0.22, 0.46], [0.16, 0.6], [0.15, 0.82], [0, 0.82]]), colour: glass },
    { shape: new TorusGeometry(0.165, 0.045, 14, 40), colour: '#8db6fb', at: place(0, 0.8, 0, Math.PI / 2) },
    { shape: new CylinderGeometry(0.125, 0.115, 0.26, 28), colour: '#d99a5b', at: place(0, 0.94, 0) },
    { shape: new CapsuleGeometry(0.172, 0.66, 10, 32), colour: page, at: place(0.05, -0.29, 0.272, 0, 0, -0.1) },
    { shape: new CylinderGeometry(0.181, 0.181, 0.12, 32), colour: '#ff7d9c', at: place(0.055, -0.27, 0.279, 0, 0, -0.1) },
    { shape: new CapsuleGeometry(0.035, 0.52, 8, 14), colour: '#eef6ff', at: place(-0.27, -0.16, 0.28, 0, 0, 0.02) },
    ball('#eef6ff', [-0.27, -0.6, 0.285], 0.04),
  ]), shared, { ...FUR, length: 0.034 })
  const out = new Group()
  out.add(g)
  out.rotation.set(0.1, -0.12, -0.3)
  return out
}

/** Walks the web: sideways, as crabs do. */
function crab(shared: Uniforms): Object3D {
  const shell = '#ffab63', claw = '#ff9650', belly = '#ffdca6', parts: Part[] = [ball(shell, [0, 0, 0], 0.46, [1.3, 0.84, 0.92]), ball(belly, [0, -0.12, 0.1], 0.4, [1.12, 0.66, 0.9])]
  const faces = new Group()
  for (const s of [-1, 1]) {
    parts.push(...limb([[s * 0.17, 0.26, 0.2], [s * 0.2, 0.42, 0.24], [s * 0.22, 0.54, 0.26]], shell, 0.06, 0.055))
    parts.push(ball('#ffd9a0', [s * 0.225, 0.62, 0.26], 0.135))
    faces.add(eye([s * 0.222, 0.63, 0.425], 0.086))
    parts.push(ball(ROSE, [s * 0.33, 0.0, 0.36], 0.082, [1, 0.72, 0.4], [0, s * 0.6, 0]))
    // arms, and claws that open upwards
    parts.push(...limb([[s * 0.5, 0.0, 0.1], [s * 0.76, 0.02, 0.2], [s * 0.88, 0.2, 0.26]], claw, 0.085, 0.09))
    parts.push(ball(claw, [s * 0.92, 0.34, 0.27], 0.17, [1, 0.95, 0.72]))
    parts.push(...limb([[s * 0.99, 0.38, 0.27], [s * 1.12, 0.52, 0.28], [s * 1.08, 0.72, 0.28], [s * 0.96, 0.82, 0.28]], claw, 0.13, 0.035))
    parts.push(...limb([[s * 0.86, 0.4, 0.27], [s * 0.76, 0.52, 0.28], [s * 0.77, 0.66, 0.28], [s * 0.84, 0.76, 0.28]], claw, 0.095, 0.03))
    // legs
    for (const [k, z] of [[0, 0.26], [1, 0.02], [2, -0.2]] as const)
      parts.push(...limb([[s * 0.42, -0.16, z], [s * (0.66 + k * 0.06), -0.1 + k * 0.05, z], [s * (0.8 + k * 0.09), -0.34 + k * 0.03, z], [s * (0.78 + k * 0.1), -0.54 + k * 0.03, z]], claw, 0.065, 0.028))
  }
  faces.add(smile([0, 0.07, 0.492], 0.075, 0.08, 0.014))
  const g = felted(sew(parts), shared, FUR), out = new Group()
  out.add(g, faces)
  return out
}

/** Reads scans with the lamp on its head. */
function angler(shared: Uniforms): Object3D {
  const skin = '#5b82ff', dark = '#3f62e8', parts: Part[] = [ball(skin, [0, 0, 0], 0.55, [1.12, 0.98, 0.96]), ball('#86a5ff', [0, -0.24, 0.14], 0.42, [1.05, 0.66, 0.92])]
  const faces = new Group()
  // a wide grin with felt teeth
  parts.push(ball('#14205c', [0, -0.14, 0.4], 0.32, [1.12, 0.6, 0.5]))
  const teeth: Part[] = []
  for (const x of [-0.21, -0.07, 0.07, 0.21]) teeth.push({ shape: new ConeGeometry(0.056, 0.17, 18), colour: '#fff3cf', at: place(x, -0.045 - Math.abs(x) * 0.12, 0.575 - Math.abs(x) * 0.2, Math.PI + 0.1) })
  for (const x of [-0.14, 0, 0.14]) teeth.push({ shape: new ConeGeometry(0.05, 0.14, 18), colour: '#fff3cf', at: place(x, -0.235 + Math.abs(x) * 0.08, 0.56 - Math.abs(x) * 0.2, -0.1) })
  for (const s of [-1, 1]) {
    faces.add(eye([s * 0.2, 0.22, 0.49], 0.085, [-0.25, s * 0.3, 0]))
    parts.push(ball(ROSE, [s * 0.42, 0.05, 0.39], 0.085, [1, 0.72, 0.4], [0, s * 0.75, 0]))
    parts.push(...limb([[s * 0.52, -0.05, 0.05], [s * 0.74, 0.04, 0.02], [s * 0.9, -0.06, -0.02]], dark, 0.12, 0.05))
    parts.push(...limb([[s * 0.52, -0.1, 0.05], [s * 0.72, -0.14, 0.02], [s * 0.82, -0.28, -0.02]], dark, 0.1, 0.045))
  }
  for (const [x, y, r] of [[0, 0.56, 0.12], [-0.16, 0.5, 0.09], [0.16, 0.5, 0.09]] as const) parts.push(ball(dark, [x, y, -0.12], r, [0.7, 1.2, 0.7]))
  parts.push(...limb([[0, 0.46, 0.18], [0.02, 0.78, 0.3], [0.2, 1.02, 0.42], [0.5, 1.02, 0.52], [0.64, 0.84, 0.56]], dark, 0.055, 0.032))
  parts.push(ball(LIME, [0.66, 0.7, 0.57], 0.145))
  const g = felted(sew(parts), shared, FUR), out = new Group()
  out.add(g, felted(sew(teeth), shared, { shells: 6, length: 0.008, scale: 2 }), faces)
  out.rotation.set(0.04, 0.2, 0)
  return out
}

/** Electric, with a plug for a tail. */
function eel(shared: Uniforms): Object3D {
  const skin = '#d8ff4f', parts: Part[] = []
  const spine: Point[] = [[0.98, 0.4, 0.2], [0.66, 0.42, 0.12], [0.36, 0.2, 0.05], [0.1, -0.12, 0], [-0.24, -0.26, 0], [-0.56, -0.08, 0], [-0.82, 0.16, 0], [-1.12, 0.14, 0]]
  parts.push(...limb(spine, skin, 0.2, 0.085, 90))
  parts.push(ball(skin, [1.0, 0.42, 0.22], 0.27, [1.08, 0.96, 0.98]))
  for (const x of [0.815, 1.2]) parts.push(ball(ROSE, [x, 0.38, 0.4], 0.05, [1, 0.72, 0.5]))
  // bands along the back
  const curve = new CatmullRomCurve3(spine.map((p) => new Vector3(...p)))
  for (const t of [0.22, 0.34, 0.46, 0.58, 0.7, 0.82]) {
    const at = curve.getPointAt(t), round = new Quaternion().setFromUnitVectors(new Vector3(0, 0, 1), curve.getTangentAt(t)), r = 0.2 + (0.085 - 0.2) * t
    parts.push({ shape: new TorusGeometry(r, 0.024, 10, 40), colour: BLUE, at: new Matrix4().compose(at, round, new Vector3(1, 1, 1.5)) })
  }
  // the plug
  parts.push({ shape: new CylinderGeometry(0.17, 0.12, 0.24, 28), colour: CREAM, at: place(-1.26, 0.13, 0, 0, 0, Math.PI / 2 + 0.05) })
  for (const y of [-0.07, 0.07]) parts.push({ shape: new CapsuleGeometry(0.03, 0.17, 8, 14), colour: '#eef4ff', at: place(-1.47, 0.12 + y, 0.02, 0, 0, Math.PI / 2 + 0.05) })
  const g = felted(sew(parts), shared, { ...FUR, length: 0.042 }), out = new Group()
  out.position.set(0.16, 0, -0.9)
  out.add(g, eye([0.9, 0.49, 0.515], 0.062, [-0.1, -0.15, 0]), eye([1.115, 0.49, 0.51], 0.062, [-0.1, 0.25, 0]), smile([1.01, 0.4, 0.535], 0.05, 0.05, 0.011))
  return out
}

/** Its lamp is lit on the page, while an agent is shared. */
function lighthouse(shared: Uniforms): Object3D {
  const parts: Part[] = [], wide = (y: number) => 0.37 - (y + 1) * 0.1
  // the tower, in rings of cream and blue
  const rings = [-1, -0.72, -0.44, -0.16, 0.12, 0.4]
  for (let i = 0; i < rings.length - 1; i++) {
    const a = rings[i]!, b = rings[i + 1]!
    parts.push({ shape: profile([[0, a], [wide(a), a], [wide((a + b) / 2) + 0.004, (a + b) / 2], [wide(b), b], [0, b]]), colour: i % 2 ? BLUE : '#fff0cf' })
  }
  parts.push({ shape: new CylinderGeometry(0.31, 0.27, 0.075, 40), colour: '#fff0cf', at: place(0, 0.43, 0) }, { shape: new TorusGeometry(0.31, 0.028, 12, 48), colour: BLUE, at: place(0, 0.53, 0, Math.PI / 2) })
  for (let i = 0; i < 10; i++) parts.push({ shape: new CapsuleGeometry(0.014, 0.07, 6, 10), colour: BLUE, at: place(Math.cos((i / 10) * Math.PI * 2) * 0.31, 0.49, Math.sin((i / 10) * Math.PI * 2) * 0.31) })
  parts.push({ shape: new CylinderGeometry(0.17, 0.17, 0.28, 36), colour: '#fff3c0', at: place(0, 0.61, 0) })
  for (let i = 0; i < 6; i++) parts.push({ shape: new CapsuleGeometry(0.018, 0.24, 6, 10), colour: '#22379a', at: place(Math.cos(((i + 0.5) / 6) * Math.PI * 2) * 0.185, 0.61, Math.sin(((i + 0.5) / 6) * Math.PI * 2) * 0.185) })
  parts.push({ shape: new ConeGeometry(0.29, 0.28, 40), colour: '#ff9650', at: place(0, 0.9, 0) }, ball('#fff0cf', [0, 1.06, 0], 0.055))
  // a door and two windows
  parts.push({ shape: new CapsuleGeometry(0.085, 0.14, 8, 20), colour: '#22379a', at: place(0, -0.86, 0.335, -0.1, 0, 0, [1, 1, 0.35]) })
  parts.push(ball('#22379a', [0, -0.3, 0.3], 0.052, [1, 1.35, 0.4]), ball('#22379a', [0, 0.24, 0.245], 0.046, [1, 1.35, 0.4]))
  // the rock it stands on
  for (const [x, y, z, r, c] of [[0, -1.12, 0.05, 0.4, '#7f9be8'], [-0.42, -1.18, 0.12, 0.27, '#6c8be2'], [0.44, -1.2, 0.05, 0.25, '#6c8be2'], [0.16, -1.2, 0.34, 0.22, '#8fa9ef'], [-0.2, -1.22, 0.36, 0.19, '#7f9be8']] as const) parts.push(ball(c, [x, y, z], r, [1.25, 0.62, 1]))
  const out = new Group()
  out.add(felted(sew(parts), shared, { ...FUR, length: 0.026 }))
  out.rotation.set(0.1, -0.28, 0)
  return out
}

/** An octopus of some colour, ready to go down. */
function diver(colour: string, turn: number) {
  return (shared: Uniforms): Object3D => {
    const { body } = makeOctopus(shared), paint = body.geometry.getAttribute('aCol'), old = paint.array.slice(), [r, g, b] = [1, 3, 5].map((i) => parseInt(colour.slice(i, i + 2), 16) / 255) as Point
    for (let i = 0; i < paint.count; i++) {
      if (old[i * 3 + 1]! < 0.7) continue // the cheeks
      const shade = old[i * 3]! * (0.55 + 0.45 * old[i * 3 + 1]!)
      paint.setXYZ(i, r * shade, g * shade, b * shade)
    }
    const open = 0.93, R = 0.6, rim = R * Math.sin(open), z = R * Math.cos(open), y = 0.15
    const bolts = Array.from({ length: 8 }, (_, i): Part => ball('#fff3cf', [Math.cos((i / 8) * Math.PI * 2) * (rim + 0.005), y + Math.sin((i / 8) * Math.PI * 2) * (rim + 0.005), z + 0.075], 0.032))
    const helmet = felted(sew([
      { shape: new SphereGeometry(R, 52, 40, 0, Math.PI * 2, open, Math.PI - open), colour: BLUE, at: place(0, y, 0, Math.PI / 2) },
      { shape: new TorusGeometry(rim, 0.07, 18, 60), colour: CREAM, at: place(0, y, z) },
      ...bolts,
      { shape: new TorusGeometry(0.42, 0.075, 16, 48), colour: CREAM, at: place(0, y - 0.45, 0, Math.PI / 2) },
      { shape: new CylinderGeometry(0.11, 0.13, 0.16, 26), colour: CREAM, at: place(0, y + 0.64, 0) },
      { shape: new TorusGeometry(0.085, 0.033, 12, 30), colour: CREAM, at: place(0, y + 0.78, 0) },
      { shape: new CylinderGeometry(0.12, 0.12, 0.12, 24), colour: CREAM, at: place(-0.6, y, 0, 0, 0, Math.PI / 2) },
      { shape: new CylinderGeometry(0.12, 0.12, 0.12, 24), colour: CREAM, at: place(0.6, y, 0, 0, 0, Math.PI / 2) },
    ]), shared, { ...FUR, length: 0.036 })
    const out = new Group()
    out.add(body, helmet)
    out.rotation.y = turn
    return out
  }
}

export const CREATURES: Record<string, { make(shared: Uniforms): Object3D; /** Widest side in pixels, twice what screens show. */ size: number }> = {
  bottle: { make: bottle, size: 340 }, lighthouse: { make: lighthouse, size: 520 }, crab: { make: crab, size: 300 }, angler: { make: angler, size: 400 }, eel: { make: eel, size: 720 },
  'diver-sky': { make: diver('#8fc0ff', 0.3), size: 320 }, 'diver-peach': { make: diver('#ffb56b', -0.3), size: 320 }, 'diver-lilac': { make: diver('#cfa8ff', 0.16), size: 320 }, 'diver-cream': { make: diver('#ffe7ad', -0.16), size: 320 },
}
