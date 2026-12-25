import { codeOf } from './errors'

const WAIT_MS = 1500, LONGEST_MS = 300_000 // after five minutes the server gives an answer up for lost

/** One for every message a person sends, kept for each retry of it. By it the server knows a message it has had before,
 *  and gives the same answer again without asking the AI or charging twice. */
export function messageId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('') // without https
}

/** A repeated message can find the first one still being answered. Then the answer is worth waiting for. */
export async function answered<T>(ask: () => Promise<T>): Promise<T> {
  const until = Date.now() + LONGEST_MS
  for (;;) {
    try {
      return await ask()
    } catch (e) {
      if (codeOf(e) !== 'still_answering' || Date.now() > until) throw e
    }
    await new Promise((r) => setTimeout(r, WAIT_MS))
  }
}
