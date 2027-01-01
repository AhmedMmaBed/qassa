/** Whether the time to close the shift has come (docs/DECISIONS.md, D-026). */
export const isDue = (at: string | null | undefined, now: number) => !!at && Date.parse(at) <= now
