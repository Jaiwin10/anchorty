const COLOURS = ['cream', 'sky', 'peach', 'lilac']
/** Each agent keeps its own colour wherever it shows up, also for visitors, who only know its name. */
export function octopusOf(name: string | null | undefined, otherwise: string): string {
  let sum = 0
  for (const c of name || otherwise) sum = (sum * 31 + c.charCodeAt(0)) >>> 0
  return `/art/octo-${COLOURS[sum % COLOURS.length]}.webp`
}
