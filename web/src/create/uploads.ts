let running: Promise<void> | undefined, held = 0

/** Files that are on their way to the server, from whichever page. */
export function track(work: Promise<void>): void {
  const mine = Promise.all([running, work]).then(() => { if (running === mine) running = undefined })
  running = mine
}
/** Resolves once nothing is on its way any more. */
export async function uploadsDone(): Promise<void> { while (running) await running }
export const uploading = () => !!running

/** Files on the page that can't be sent until there's a description. */
export const hold = (count: number) => { held = count }
export const filesHeld = () => held
