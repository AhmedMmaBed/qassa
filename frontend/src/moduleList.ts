/** Which page sits in which module of a shop, in the order shown. A page the person may not open is left out, and so is an empty module. */
export type NavItem = { path: string; label: string; icon: string; show: boolean; badge?: number }
export type Page = NavItem & { at?: 'company' | 'branch' }
export type Module = { id: string; icon: string; pages: Page[] }

export const MODULES: [id: string, icon: string, paths: string[]][] = [
  ['sales', 'receipt', ['/invoices', '/orders', '/shop', '/treasury', '/bookings', '/quotations', '/installments']],
  ['till', 'cart', ['/till-settings', '/cash', '/offline-receipts', '/devices']],
  ['stock', 'box', ['/products', '/inventory', '/stock', '/labels', '/services', '/imports']],
  ['buying', 'truck', ['/purchasing', '/supplier-accounts', '/accounting/payables', '/buying-settings']],
  ['customers', 'users', ['/customers', '/promotions', '/marketing', '/social', '/gift-cards', '/loyalty', '/loyalty/programs', '/feedback']],
  ['staff', 'user', ['/staff', '/commissions', '/users']],
  ['books', 'wallet', ['/accounting/expenses', '/accounting/statements', '/accounting/journal', '/accounting/trial-balance', '/accounting/assets', '/accounting/settlements', '/accounting/periods', '/accounting/retail', '/accounting/policies', '/accounting/tax', '/accounting/xbrl']],
  ['reports', 'chart', ['/reports', '/reports/retail', '/insights']],
  ['setup', 'settings', ['/settings', '/org', '/features', '/whatsapp', '/online-payments', '/subscription', '/support']],
]
/** Reached from the bar at the top, not from a module. */
export const OUTSIDE = ['/home', '/company', '/pos']

type Groups = [string, NavItem[]][]
/** here: the menu of where the person is now; there: the other one, for those who may work in both. */
export function gather(here: Groups, there: Groups, company: boolean): { modules: Module[]; till?: Page } {
  const a = here.flatMap(([, x]) => x), b = there.flatMap(([, x]) => x)
  const find = (path: string): Page[] => {
    const one = a.find((x) => x.path === path && x.show)
    if (one) return [b.some((x) => x.path === path) || !b.length ? one : { ...one, at: company ? 'company' : 'branch' }]
    const other = b.find((x) => x.path === path && x.show)
    return other ? [{ ...other, at: company ? 'branch' : 'company' }] : []
  }
  return { modules: MODULES.map(([id, icon, paths]) => ({ id, icon, pages: paths.flatMap(find) })).filter((m) => m.pages.length), till: find('/pos')[0] }
}

/** The page being looked at: the longest address that fits, so /reports/retail is not also /reports and /products/7 is still the products. */
export function closest(modules: Module[], path: string): { module?: Module; page?: Page } {
  let best: { module?: Module; page?: Page } = {}
  for (const module of modules) for (const page of module.pages) if ((path === page.path || path.startsWith(page.path + '/')) && page.path.length > (best.page?.path.length ?? 0)) best = { module, page }
  return best
}
