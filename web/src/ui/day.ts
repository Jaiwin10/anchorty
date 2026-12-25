/** Seconds since 1970 as a day people say. */
export const day = (at: number) => new Date(at * 1000).toLocaleDateString('en', { day: 'numeric', month: 'long' })
