import { CanvasTexture, ColorManagement, LinearSRGBColorSpace, PerspectiveCamera, RepeatWrapping, Scene, Texture, Vector2, Vector3, WebGLRenderer } from 'three'
import { makeFeltTile } from '../../src/look/felt'
import { CREATURES } from './creatures'

/** Each creature on a clear background, as a PNG. */
export async function shoot(names: string[], size = 1100): Promise<Record<string, string>> {
  ColorManagement.enabled = false
  const canvas = document.createElement('canvas'), renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true })
  renderer.outputColorSpace = LinearSRGBColorSpace
  renderer.setPixelRatio(1)
  renderer.setSize(size, size, false)
  renderer.setClearColor(0, 0)
  const felt = new CanvasTexture(makeFeltTile(512))
  felt.wrapS = felt.wrapT = RepeatWrapping
  felt.anisotropy = 8
  const shared = { uT: { value: 6 }, uFelt: { value: felt }, uRes: { value: new Vector2(size, size) }, uTrail: { value: new Texture() }, uOpen: { value: 0 }, uLight: { value: new Vector3() }, uLit: { value: 0 } }
  const camera = new PerspectiveCamera(26, 1, 0.1, 50), out: Record<string, string> = {}
  camera.position.z = 6.4
  for (const name of names) {
    const stage = new Scene()
    stage.add(CREATURES[name]!.make(shared))
    renderer.clear()
    renderer.render(stage, camera)
    out[name] = canvas.toDataURL('image/png')
  }
  renderer.dispose()
  return out
}
export { CREATURES }
