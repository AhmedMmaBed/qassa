/** Dates of the reports screen, as YYYY-MM-DD of the salon's business day. */
export type Range = 'today' | 'yesterday' | 'week' | 'month' | 'lastMonth' | 'custom'
export type Dates = { from: string; to: string }

const DAY = 864e5
const utc = (iso: string) => Date.parse(iso + 'T00:00:00Z')
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10)

export const kwToday = () => new Date(Date.now() - 4 * 3600e3).toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })   // business day starts 04:00

export function rangeOf(r: Exclude<Range, 'custom'>, today = kwToday()): Dates {
  const month = today.slice(0, 8) + '01'
  if (r === 'today') return { from: today, to: today }
  if (r === 'yesterday') { const y = iso(utc(today) - DAY); return { from: y, to: y } }
  if (r === 'week') return { from: iso(utc(today) - 6 * DAY), to: today }
  if (r === 'month') return { from: month, to: today }
  const to = iso(utc(month) - DAY)
  return { from: to.slice(0, 8) + '01', to }
}

/** Why chosen dates cannot be asked for (the server's limits), so nothing is sent while a date is still being typed. */
export function rangeError({ from, to }: Dates, today = kwToday()): 'missing' | 'order' | 'future' | 'long' | null {
  if (!from || !to) return 'missing'
  if (from > to) return 'order'
  if (to > today) return 'future'
  return (utc(to) - utc(from)) / DAY > 366 ? 'long' : null
}

/** Bars of the sales chart: one a day up to 31 days, then one a month, so that no day of the range is left out. */
export function chartBars(days: { date: string; total: string }[]): { key: string; label: string; total: number }[] {
  if (days.length <= 31) return days.map((d) => ({ key: d.date, label: d.date.slice(8), total: Number(d.total) }))
  const fils = new Map<string, number>()
  for (const d of days) fils.set(d.date.slice(0, 7), (fils.get(d.date.slice(0, 7)) ?? 0) + Math.round(Number(d.total) * 1000))
  return [...fils].map(([m, v]) => ({ key: m, label: `${m.slice(5)}/${m.slice(2, 4)}`, total: v / 1000 }))
}
