/** Which retail reports are opened on this device, so the ones used most can be offered first. Only counts, kept in the browser. */
const START = ['sales_daily', 'sales_by_product', 'stock_low', 'sales_by_payment', 'profit_net', 'supplier_balances']
const key = (tenant: number) => `qassa.reports.${tenant}`
function read(tenant: number): Record<string, number> {
  try { const o: unknown = JSON.parse(localStorage.getItem(key(tenant)) ?? '{}'); return o && typeof o === 'object' ? o as Record<string, number> : {} } catch { return {} }
}
export function opened(tenant: number, code: string) {
  try { const o = read(tenant); localStorage.setItem(key(tenant), JSON.stringify({ ...o, [code]: (Number(o[code]) || 0) + 1 })) } catch { /* private mode */ }
}
/** Up to six of the reports this person may open: the most opened first, then the usual ones. */
export function mostOpened(tenant: number, may: string[]): string[] {
  const o = read(tenant), used = may.filter((c) => Number(o[c]) > 0).sort((a, b) => Number(o[b]) - Number(o[a]))
  return [...new Set([...used, ...START.filter((c) => may.includes(c))])].slice(0, 6)
}
