/** Whether the time to close the shift has come (docs/DECISIONS.md, D-025). */
export const isDue = (at: string | null | undefined, now: number) => !!at && Date.parse(at) <= now
