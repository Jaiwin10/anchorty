export interface Line { text: string; x: number; y: number; height: number }

/** The lines a browser broke an element's text into, and where each one is on the screen. */
export function linesOf(el: HTMLElement): Line[] {
  const node = el.firstChild, lines: Line[] = []
  if (!(node instanceof Text)) return lines
  const range = document.createRange()
  for (let i = 0; i < node.data.length; i++) {
    range.setStart(node, i)
    range.setEnd(node, i + 1)
    const box = range.getClientRects()[0]
    if (!box) continue
    const last = lines.at(-1)
    if (last && Math.abs(last.y - box.top) < 4) last.text += node.data[i]
    else lines.push({ text: node.data[i]!, x: box.left, y: box.top, height: box.height })
  }
  return lines
}

/** Draws the first element's words in red, for the scene to cut out of felt, and soft green patches over the others,
    which stay page text and must never be melted away from under. */
export function drawWords(canvas: HTMLCanvasElement, words: HTMLElement[], frame: DOMRect): boolean {
  const g = canvas.getContext('2d'), sharp = Math.min(2, devicePixelRatio || 1)
  if (!g || !frame.width) return false
  canvas.width = frame.width * sharp
  canvas.height = frame.height * sharp
  g.setTransform(sharp, 0, 0, sharp, -frame.left * sharp, -frame.top * sharp)
  g.fillStyle = '#000'
  g.fillRect(frame.left, frame.top, frame.width, frame.height)
  g.globalCompositeOperation = 'lighter'
  words.forEach((el, i) => {
    if (i) {
      const box = el.getBoundingClientRect()
      g.filter = 'blur(14px)'
      g.fillStyle = '#0f0'
      g.fillRect(box.left - 14, box.top - 8, box.width + 28, box.height + 16)
      g.filter = 'none'
      return
    }
    const css = getComputedStyle(el)
    g.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`
    g.fillStyle = '#f00'
    if ('letterSpacing' in g) g.letterSpacing = css.letterSpacing === 'normal' ? '0px' : css.letterSpacing
    const { fontBoundingBoxAscent: up, fontBoundingBoxDescent: down } = g.measureText('H')
    for (const line of linesOf(el)) g.fillText(line.text, line.x, line.y + (line.height - up - down) / 2 + up)
  })
  return true
}
