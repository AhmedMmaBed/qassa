const NOTES = [5000n, 10000n, 20000n]

/** For each note, how much of it covers the bill: 3.500 → 5, 10, 20 · 23 → 25, 30, 40. The exact amount has its own button. */
export const notes = (due: bigint): bigint[] => {
  if (due <= 0n) return []
  const all = NOTES.map((n) => ((due + n - 1n) / n) * n).filter((x) => x !== due)
  return [...new Set(all)].sort((a, b) => (a < b ? -1 : 1))
}
