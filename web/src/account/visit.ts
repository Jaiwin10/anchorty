let visit = 0

/** Which person's visit this is. Work that takes a while compares it before going on, so it never continues for the next person. */
export const currentVisit = () => visit
/** Called before signing out or deleting the account: whatever is still under way stops here. */
export const endVisit = () => { visit++ }

/** Clears what this tab kept for the person who is leaving: drafts, unsent words, which chat was open. */
export function forgetTab(): void {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('anchorty-') && key !== 'anchorty-greeted') sessionStorage.removeItem(key)
  } catch { /* then nothing was kept */ }
}
