const COLOURS = ['cream', 'sky', 'peach', 'lilac']
/** Each agent keeps its own colour wherever it shows up. */
export function octopusOf(id: string): string {
  let sum = 0
  for (const c of id) sum = (sum * 31 + c.charCodeAt(0)) >>> 0
  return `/art/octo-${COLOURS[sum % COLOURS.length]}.webp`
}
