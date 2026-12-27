/** The pages a person has open side by side in a shop. Each keeps what was typed, filtered and scrolled while another is looked at.
 *  Only the order and the addresses are remembered over a reload; an address is asked for again when its page is next opened. */
export type Loc = { pathname: string; search: string; hash: string; state: unknown; key: string }
export type Tab = { path: string; loc: Loc; company: boolean; visits: number; used: number; gen: number }
export type Tabs = { list: Tab[]; at: string }
export const MOST = 10

const same = (a: Loc, b: Loc) => a.pathname === b.pathname && a.search === b.search

/** What is open once the person is at `loc`, which belongs to the page `path` ('' for the home page). The same object when nothing changed. */
export function visit(t: Tabs, path: string, loc: Loc, company: boolean): Tabs {
  const old = t.list.find((x) => x.path === path), back = t.at !== path
  if (!path) return back ? { ...t, at: '' } : t
  if (old && !back && old.loc === loc && old.company === company) return t
  const used = Math.max(0, ...t.list.map((x) => x.used)) + (back ? 1 : 0)
  if (!old) {
    const first = t.list.length < MOST ? undefined : t.list.reduce((a, x) => (x.used < a.used ? x : a))      // the one left alone the longest makes room
    return { at: path, list: [...t.list.filter((x) => x !== first), { path, loc, company, visits: 1, used, gen: 0 }] }
  }
  // sent here from another page with something to show (a quotation, labels for these products): start afresh. Merely coming back: as it was left.
  const sent = back && old.loc.key !== loc.key && (!!loc.state || (!!loc.search && !same(old.loc, loc)))
  const now = { ...old, loc, company, used, visits: old.visits + (back ? 1 : 0), gen: old.gen + (sent ? 1 : 0) }
  return { at: path, list: t.list.map((x) => (x === old ? now : x)) }
}

/** Closes a page. `next` is the one to go to: its neighbour, or none if another page was being looked at or nothing is left. */
export function close(t: Tabs, path: string): { tabs: Tabs; next?: Tab } {
  const i = t.list.findIndex((x) => x.path === path), list = t.list.filter((x) => x.path !== path)
  return { tabs: { list, at: t.at === path ? '' : t.at }, next: t.at === path ? list[Math.min(i, list.length - 1)] : undefined }
}

const KEY = 'qassa.tabs'
export function load(tenant: number | string): Tabs {
  try {
    const s = JSON.parse(sessionStorage.getItem(`${KEY}.${tenant}`) ?? '[]') as { path: string; company: boolean }[]
    return { at: '', list: s.slice(0, MOST).map((x, i) => ({ path: x.path, company: !!x.company, visits: 0, used: i, gen: 0, loc: { pathname: x.path, search: '', hash: '', state: null, key: '' } })) }
  } catch { return { at: '', list: [] } }
}
export function save(tenant: number | string, t: Tabs) {
  try { sessionStorage.setItem(`${KEY}.${tenant}`, JSON.stringify(t.list.map(({ path, company }) => ({ path, company })))) } catch { /* private mode */ }
}
