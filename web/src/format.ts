/** "2026-12-29" becomes "29 Dec 2026". */
export const day = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

/** Matches per club while a live league is still filling up; undefined once ratings have settled. */
export const earlyMatches = (league?: { matches?: number }) =>
  league?.matches !== undefined && league.matches < 12 ? league.matches : undefined
