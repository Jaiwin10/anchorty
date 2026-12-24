// The working screens must not load the 3D code. Run after `npm run build`.
import { readFileSync } from 'node:fs'

const manifest = JSON.parse(readFileSync('dist/.vite/manifest.json', 'utf8'))
const seen = new Set()
const walk = (key) => {
  if (seen.has(key)) return
  seen.add(key)
  for (const next of manifest[key].imports ?? []) walk(next)
}
walk('index.html')
const scene = Object.keys(manifest).find((k) => k.endsWith('scene/Scene.ts'))
if (!scene) throw new Error('The scene is no longer a separate chunk')
if (seen.has(scene)) throw new Error('The first page load includes the 3D scene')
const heavy = [...seen].filter((k) => readFileSync(`dist/${manifest[k].file}`, 'utf8').includes('WebGLRenderer'))
if (heavy.length) throw new Error(`Three.js is in the first page load: ${heavy}`)
console.log('The first page load has no 3D code.')
