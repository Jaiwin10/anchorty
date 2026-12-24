// The working screens must not load the 3D code. Run after `npm run build`.
import { readFileSync, statSync } from 'node:fs'
import { gzipSync } from 'node:zlib'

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

const kB = (bytes) => Math.round(bytes / 1000)
const script = [...seen].reduce((sum, k) => sum + gzipSync(readFileSync(`dist/${manifest[k].file}`)).length, 0)
if (script > 170_000) throw new Error(`The first page load has ${kB(script)} kB of script. The limit is 170.`)
const pictures = ['high.jpg', 'anchor.webp'].reduce((sum, f) => sum + statSync(`public/art/${f}`).size, 0)
if (pictures > 300_000) throw new Error(`The first screen needs ${kB(pictures)} kB of pictures. The limit is 300.`)
console.log(`Script on the first load: ${kB(script)} kB. Pictures on the first screen: ${kB(pictures)} kB.`)
