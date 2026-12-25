import {
  BufferGeometry, CanvasTexture, CapsuleGeometry, CatmullRomCurve3, Color, ConeGeometry, CylinderGeometry, Euler, Float32BufferAttribute, Group, InstancedBufferAttribute, InstancedBufferGeometry,
  LatheGeometry, Matrix4, Mesh, MeshBasicMaterial, QuadraticBezierCurve3, Quaternion, ShaderMaterial, SphereGeometry, TorusGeometry, TubeGeometry, Vector2, Vector3, type IUniform,
} from 'three'
import { FISH_FRAGMENT, FISH_VERTEX, SOLID_FRAGMENT, SOLID_VERTEX } from './shaders'

export type Uniforms = Record<string, IUniform>
export interface Part { shape: BufferGeometry; colour: string; at?: Matrix4; sway?: number }

const CREAM = '#ffe7ad', CREAM_DEEP = '#ffdd98', ROPE = '#f3e2b8', ANCHOR = '#3f69ef', INK = '#0c1748'
export const place = (x: number, y: number, z: number, rx = 0, ry = 0, rz = 0, s: [number, number, number] = [1, 1, 1]) =>
  new Matrix4().compose(new Vector3(x, y, z), new Quaternion().setFromEuler(new Euler(rx, ry, rz)), new Vector3(...s))

/** Several shapes as one, each with its own colour. */
export function sew(parts: Part[]): BufferGeometry {
  const position: number[] = [], normal: number[] = [], colour: number[] = [], sway: number[] = []
  for (const part of parts) {
    const g = part.shape.index ? part.shape.toNonIndexed() : part.shape
    if (part.at) g.applyMatrix4(part.at)
    const p = g.getAttribute('position'), n = g.getAttribute('normal'), w = g.getAttribute('aW'), c = new Color(part.colour)
    for (let i = 0; i < p.count; i++) {
      position.push(p.getX(i), p.getY(i), p.getZ(i))
      normal.push(n.getX(i), n.getY(i), n.getZ(i))
      colour.push(c.r, c.g, c.b)
      sway.push(w ? w.getX(i) : part.sway ?? 0)
    }
    g.dispose()
    part.shape.dispose()
  }
  const out = new BufferGeometry()
  for (const [name, data, size] of [['position', position, 3], ['normal', normal, 3], ['aCol', colour, 3], ['aW', sway, 1]] as const) out.setAttribute(name, new Float32BufferAttribute(data, size))
  return out
}
function instanced(from: BufferGeometry): InstancedBufferGeometry {
  const g = new InstancedBufferGeometry()
  for (const [name, attribute] of Object.entries(from.attributes)) g.setAttribute(name, attribute)
  return g
}

/** Felt: the same shape drawn many times, each a little larger and with fewer fibres left. */
export function felted(shape: BufferGeometry, shared: Uniforms, { shells, length, scale, ambient = 1, sway = 0 }: { shells: number; length: number; scale: number; ambient?: number; sway?: number }) {
  const g = instanced(shape)
  g.setAttribute('aS', new InstancedBufferAttribute(Float32Array.from({ length: shells }, (_, i) => i / (shells - 1)), 1))
  g.instanceCount = shells
  const material = new ShaderMaterial({
    uniforms: { ...shared, uLen: { value: length }, uSway: { value: sway }, uCut: { value: 9 }, uScale: { value: scale }, uAmb: { value: ambient } },
    vertexShader: SOLID_VERTEX, fragmentShader: SOLID_FRAGMENT,
  })
  const mesh = new Mesh(g, material)
  mesh.frustumCulled = false
  return mesh
}

export const RING_Y = 1.13
export function makeAnchor(shared: Uniforms) {
  const arms = new CatmullRomCurve3(Array.from({ length: 17 }, (_, i) => {
    const a = Math.PI * (1.09 + (0.82 * i) / 16)
    return new Vector3(Math.cos(a) * 0.74, Math.sin(a) * 0.74 - 0.12, 0)
  }))
  const fluke = () => new LatheGeometry([[0, -0.05], [0.13, -0.045], [0.23, 0.01], [0.262, 0.09], [0.235, 0.18], [0.165, 0.3], [0.09, 0.42], [0.04, 0.5], [0, 0.525]].map(([x, y]) => new Vector2(x, y)), 26)
  const anchor = felted(sew([
    { shape: new TorusGeometry(0.2, 0.075, 16, 40), colour: ROPE, at: place(0, RING_Y, 0) },
    { shape: new CapsuleGeometry(0.105, 1.72, 8, 20), colour: ANCHOR, at: place(0, 0.02, 0) },
    { shape: new CapsuleGeometry(0.088, 0.78, 8, 18), colour: ANCHOR, at: place(0, 0.62, 0, 0, 0, Math.PI / 2) },
    { shape: new SphereGeometry(0.14, 18, 14), colour: ROPE, at: place(-0.47, 0.62, 0) },
    { shape: new SphereGeometry(0.14, 18, 14), colour: ROPE, at: place(0.47, 0.62, 0) },
    { shape: new TubeGeometry(arms, 48, 0.112, 16), colour: ANCHOR },
    { shape: fluke(), colour: ROPE, at: place(-0.72, -0.36, 0, 0, 0, 0.2, [1, 1, 0.52]) },
    { shape: fluke(), colour: ROPE, at: place(0.72, -0.36, 0, 0, 0, -0.2, [1, 1, 0.52]) },
  ]), shared, { shells: 16, length: 0.05, scale: 0.95, ambient: 1.05 })
  anchor.add(felted(sew([{ shape: new CylinderGeometry(0.038, 0.038, 14, 10, 80), colour: ROPE, at: place(0, 8.3, 0) }]), shared, { shells: 6, length: 0.022, scale: 2 }))
  return anchor
}

export function makeOctopus(shared: Uniforms) {
  const parts: Part[] = [
    { shape: new SphereGeometry(0.46, 40, 32), colour: CREAM, at: place(0, 0.16, 0, 0, 0, 0, [1, 1.12, 0.95]) },
    { shape: new SphereGeometry(0.34, 28, 20), colour: CREAM, at: place(0, -0.22, 0, 0, 0, 0, [1.05, 0.8, 0.95]) },
  ]
  const steps = 34, around = 12
  for (let i = 0; i < 8; i++) {
    const a = ((i + 0.5) / 8) * Math.PI * 2, c = Math.cos(a), s = Math.sin(a) * 0.75, reach = i % 2 ? 1 : 0.86
    const curve = new CatmullRomCurve3([
      new Vector3(c * 0.12, -0.28, s * 0.12), new Vector3(c * 0.36, -0.5, s * 0.36), new Vector3(c * 0.62 * reach, -0.66 - 0.06 * reach, s * 0.62),
      new Vector3(c * 0.88 * reach, -0.6, s * 0.8), new Vector3(c * 0.98 * reach, -0.42, s * 0.86), new Vector3(c * 0.86 * reach, -0.33, s * 0.8),
    ])
    const leg = new TubeGeometry(curve, steps, 0.13, around), p = leg.getAttribute('position'), sway = new Float32Array(p.count), centre = new Vector3()
    for (let j = 0; j < p.count; j++) {
      const t = Math.floor(j / (around + 1)) / steps, thin = 1 - t * 0.72
      curve.getPointAt(t, centre)
      p.setXYZ(j, centre.x + (p.getX(j) - centre.x) * thin, centre.y + (p.getY(j) - centre.y) * thin, centre.z + (p.getZ(j) - centre.z) * thin)
      sway[j] = t
    }
    leg.setAttribute('aW', new Float32BufferAttribute(sway, 1))
    parts.push({ shape: leg, colour: i % 2 ? CREAM_DEEP : CREAM })
  }
  for (const side of [-1, 1]) parts.push({ shape: new SphereGeometry(0.085, 16, 12), colour: '#ff8fa9', at: place(side * 0.27, -0.02, 0.375, 0, side * 0.6, 0, [1, 0.7, 0.3]) })
  const body = felted(sew(parts), shared, { shells: 18, length: 0.055, scale: 1.05, ambient: 1.08, sway: 0.16 })

  const face = new Group(), eyes: Group[] = []
  for (const side of [-1, 1]) {
    const eye = new Group(), ball = new Mesh(new SphereGeometry(0.072, 24, 16), new MeshBasicMaterial({ color: INK })), shine = new Mesh(new SphereGeometry(0.021, 12, 8), new MeshBasicMaterial({ color: '#fff6dc' }))
    ball.scale.z = 0.5
    shine.position.set(-0.022, 0.026, 0.034)
    eye.add(ball, shine)
    eye.position.set(side * 0.165, 0.115, 0.488)
    eyes.push(eye)
    face.add(eye)
  }
  const smile = new QuadraticBezierCurve3(new Vector3(-0.055, 0.02, 0.5), new Vector3(0, -0.045, 0.515), new Vector3(0.055, 0.02, 0.5))
  face.add(new Mesh(new TubeGeometry(smile, 14, 0.012, 8), new MeshBasicMaterial({ color: INK })))
  body.add(face)
  return { body, face, eyes }
}

/** Points spread evenly over a shape's triangles, for the dots to settle on. */
export function pointsOn(shape: BufferGeometry, count: number): Float32Array {
  const p = shape.getAttribute('position').array, triangles = p.length / 9, out = new Float32Array(count * 3)
  for (let i = 0; i < count; i++) {
    const t = Math.floor(Math.random() * triangles) * 9, a = 1 - Math.sqrt(Math.random()), b = Math.random() * (1 - a)
    for (let k = 0; k < 3; k++) out[i * 3 + k] = p[t + k]! * a + p[t + 3 + k]! * b + p[t + 6 + k]! * (1 - a - b)
  }
  return out
}

function fishShape(): BufferGeometry {
  const fin = (tilt: number) => place(-0.29, 0, 0, 0, 0, tilt, [1, 1, 0.35]), body = '#ffffff', eye = '#000000'
  return sew([
    { shape: new SphereGeometry(0.2, 20, 14), colour: body, at: place(0, 0, 0, 0, 0, 0, [1.15, 0.86, 0.62]) },
    { shape: new ConeGeometry(0.095, 0.24, 12), colour: body, at: fin(-Math.PI / 2 + 0.5) },
    { shape: new ConeGeometry(0.095, 0.24, 12), colour: body, at: fin(-Math.PI / 2 - 0.5) },
    { shape: new ConeGeometry(0.07, 0.15, 10), colour: body, at: place(-0.02, 0.185, 0, 0, 0, 0.5, [1, 1, 0.35]) },
    { shape: new SphereGeometry(0.036, 10, 8), colour: eye, at: place(0.135, 0.03, 0.108, 0, 0, 0, [1, 1, 0.5]) },
    { shape: new SphereGeometry(0.036, 10, 8), colour: eye, at: place(0.135, 0.03, -0.108, 0, 0, 0, [1, 1, 0.5]) },
  ])
}

/** Every fish in one draw call. */
export class School {
  readonly mesh: Mesh<InstancedBufferGeometry, ShaderMaterial>
  private place: Float32Array
  private turn: Float32Array
  private colour: Float32Array
  private shells: number

  constructor(readonly count: number, shared: Uniforms) {
    const shells = (this.shells = count > 40 ? 6 : 10), n = Math.max(1, count) * shells, g = instanced(fishShape())
    this.place = new Float32Array(n * 4)
    this.turn = new Float32Array(n * 3)
    this.colour = new Float32Array(n * 4)
    g.setAttribute('aS', new InstancedBufferAttribute(Float32Array.from({ length: n }, (_, i) => (i % shells) / (shells - 1)), 1))
    g.setAttribute('iPlace', new InstancedBufferAttribute(this.place, 4))
    g.setAttribute('iTurn', new InstancedBufferAttribute(this.turn, 3))
    g.setAttribute('iColour', new InstancedBufferAttribute(this.colour, 4))
    g.instanceCount = count * shells
    this.mesh = new Mesh(g, new ShaderMaterial({
      uniforms: { ...shared, uLen: { value: 0.034 }, uSway: { value: 0 }, uCut: { value: 9 }, uScale: { value: 1.9 }, uAmb: { value: 1.1 } }, vertexShader: FISH_VERTEX, fragmentShader: FISH_FRAGMENT,
    }))
    this.mesh.frustumCulled = false
  }
  put(i: number, at: Vector3, size: number, yaw: number, roll: number, wiggle: number, colour: number[]) {
    for (let s = 0; s < this.shells; s++) {
      const j = i * this.shells + s
      this.place.set([at.x, at.y, at.z, size], j * 4)
      this.turn.set([yaw, roll, wiggle], j * 3)
      this.colour.set(colour, j * 4)
    }
  }
  flush() {
    for (const name of ['iPlace', 'iTurn', 'iColour']) this.mesh.geometry.getAttribute(name).needsUpdate = true
  }
}

/** A file drawn as a sheet of felt. */
export function fileTexture(name: string, tile: HTMLCanvasElement, colour: string): CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = 360
  canvas.height = 470
  const g = canvas.getContext('2d')!
  g.fillStyle = colour
  g.beginPath()
  g.roundRect(4, 4, 352, 462, 34)
  g.fill()
  g.globalCompositeOperation = 'source-atop'
  g.globalAlpha = 0.16
  g.drawImage(tile, 0, 0)
  g.globalCompositeOperation = 'source-over'
  g.globalAlpha = 1
  g.fillStyle = '#101f5c'
  g.font = '600 27px "Onest Variable", sans-serif'
  const dot = name.lastIndexOf('.'), lines: string[] = ['']
  for (const word of (dot > 0 ? name.slice(0, dot) : name).split(/[_\s-]+/)) {
    const joined = `${lines.at(-1)} ${word}`.trim()
    if (joined.length <= 17 || !lines.at(-1)) lines[lines.length - 1] = joined.slice(0, 18)
    else lines.push(word.slice(0, 18))
  }
  const shown = lines.slice(0, 4)
  shown.forEach((line, i) => g.fillText(line, 36, 66 + i * 34))
  g.fillStyle = 'rgba(16,31,92,.28)'
  for (let y = 76 + shown.length * 34, k = 0; y < 385; y += 30, k++) g.fillRect(36, y, [288, 260, 275, 190][k % 4]!, 10)
  g.setLineDash([13, 10])
  g.lineWidth = 4
  g.strokeStyle = 'rgba(16,31,92,.35)'
  g.strokeRect(18, 18, 324, 434)
  g.fillStyle = '#2c4fc4'
  g.font = '900 38px Doto, monospace'
  g.fillText((dot > 0 ? name.slice(dot + 1) : 'file').slice(0, 5).toUpperCase(), 36, 430)
  return new CanvasTexture(canvas)
}
