// Draws the felt creatures, the waves and the bubble into public/art. Needs `npm run dev` in another terminal.
//   node scripts/art/render.mjs            everything
//   node scripts/art/render.mjs crab eel   only these
import { chromium } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'

const out = process.env.OUT ?? new URL('../../public/art/', import.meta.url).pathname
mkdirSync(out, { recursive: true })
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
const page = await browser.newPage()
page.on('pageerror', (e) => console.log(e.message))
page.on('console', (m) => m.type() === 'error' && console.log(m.text().slice(0, 600)))
await page.route('**/studio', (r) => r.fulfill({ contentType: 'text/html', body: '<!doctype html>' }))
await page.goto('http://localhost:5173/studio')
const made = await page.evaluate(async (names) => {
  const [{ shoot, CREATURES }, { cut, PIECES }] = await Promise.all([import('/scripts/art/studio.ts'), import('/scripts/art/sea.ts')])
  const wanted = (all) => (names.length ? all.filter((n) => names.includes(n)) : all)
  const pictures = { ...(await shoot(wanted(Object.keys(CREATURES)))), ...cut(wanted(Object.keys(PIECES))) }, files = {}
  for (const [name, data] of Object.entries(pictures)) {
    const image = new Image()
    image.src = data
    await image.decode()
    let from = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height })
    let g = from.getContext('2d', { willReadFrequently: true })
    g.drawImage(image, 0, 0)
    // creatures: only the part with something on it
    let [x0, y0, x1, y1] = [0, 0, image.width, image.height]
    const size = CREATURES[name]?.size ?? PIECES[name].size
    if (CREATURES[name]) {
      const px = g.getImageData(0, 0, image.width, image.height).data;
      [x0, y0, x1, y1] = [image.width, image.height, 0, 0]
      for (let y = 0; y < image.height; y++) for (let x = 0; x < image.width; x++) if (px[(y * image.width + x) * 4 + 3] > 8) {
        x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x + 1); y1 = Math.max(y1, y + 1)
      }
    }
    let w = x1 - x0, h = y1 - y0
    const least = (size * w) / Math.max(w, h)
    // halving step by step keeps the fibres crisp
    while (w * 0.5 > least) {
      const next = Object.assign(document.createElement('canvas'), { width: Math.ceil(w / 2), height: Math.ceil(h / 2) })
      const n = next.getContext('2d')
      n.imageSmoothingQuality = 'high'
      n.drawImage(from, x0, y0, w, h, 0, 0, next.width, next.height)
      from = next; w = next.width; h = next.height; x0 = y0 = 0
    }
    const last = Object.assign(document.createElement('canvas'), { width: Math.round((size * w) / Math.max(w, h)), height: Math.round((size * h) / Math.max(w, h)) })
    const l = last.getContext('2d')
    l.imageSmoothingQuality = 'high'
    l.drawImage(from, x0, y0, w, h, 0, 0, last.width, last.height)
    files[name] = { data: last.toDataURL('image/webp', CREATURES[name] ? 0.86 : 0.72), w: last.width, h: last.height }
  }
  return files
}, process.argv.slice(2))
for (const [name, { data, w, h }] of Object.entries(made)) {
  const bytes = Buffer.from(data.split(',')[1], 'base64')
  writeFileSync(`${out}/${name}.webp`, bytes)
  console.log(`${name}.webp  ${w}×${h}  ${Math.round(bytes.length / 1000)} kB`)
}
await browser.close()
