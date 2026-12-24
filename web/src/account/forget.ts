/** Clears what this tab kept for the person who is leaving: drafts, unsent words, which chat was open. */
export function forgetTab(): void {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('anchorty-') && key !== 'anchorty-greeted') sessionStorage.removeItem(key)
  } catch { /* then nothing was kept */ }
}
