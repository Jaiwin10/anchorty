/** A seamless tile of thousands of short, crossed, curved fibres. Grey, so any colour can be laid under it. */
export function makeFeltTile(size = 512, seed = 7): HTMLCanvasElement {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const g = canvas.getContext('2d')
  if (!g) return canvas
  let s = seed
  const random = () => (s = (s * 16807) % 2147483647) / 2147483647

  g.fillStyle = '#808080'
  g.fillRect(0, 0, size, size)
  g.lineCap = 'round'
  const count = Math.round(15000 * (size / 512) ** 2)
  const wraps = (v: number) => (v < 70 ? [0, size] : v > size - 70 ? [0, -size] : [0])
  for (let i = 0; i < count; i++) {
    const x = random() * size, y = random() * size, angle = random() * Math.PI * 2
    const length = 9 + random() * 30, bend = (random() - 0.5) * 34
    const dx = Math.cos(angle), dy = Math.sin(angle)
    g.strokeStyle = random() > 0.5 ? `rgba(255,255,255,${0.07 + random() * 0.2})` : `rgba(0,0,0,${0.06 + random() * 0.18})`
    g.lineWidth = 0.5 + random() * 0.9
    for (const ox of wraps(x)) for (const oy of wraps(y)) {
      const px = x + ox, py = y + oy
      g.beginPath()
      g.moveTo(px, py)
      g.quadraticCurveTo(px + (dx * length) / 2 - dy * bend, py + (dy * length) / 2 + dx * bend, px + dx * length, py + dy * length)
      g.stroke()
    }
  }
  return canvas
}

export function installFelt(): void {
  makeFeltTile(384).toBlob((blob) => {
    if (blob) document.documentElement.style.setProperty('--felt', `url(${URL.createObjectURL(blob)})`)
  })
}
