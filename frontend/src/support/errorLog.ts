/** The last failed requests, so that the help button can explain them and send them along. Held in memory only: codes and our own addresses,
 *  never what was typed or what the server answered. Empty again for another person or company (client.ts, setTenant). */
import { here } from '../base'

export type SeenError = { at: string; page: string; method: string; path: string; status: number; code: string }
const MOST = 20
let seen: SeenError[] = []

/** An address as words only: numbers, names and tokens in it become ":x", and what follows "?" is dropped. */
export const plain = (path: string) => (path.split(/[?#]/)[0].split('/').map((s) => (s === '' || /^[a-z][a-z_-]{0,39}$/.test(s) ? s : ':x')).join('/') || '/').slice(0, 120)
const code = (c: string) => (/^[a-z0-9_.-]{1,60}$/.test(c) ? c : 'unknown')

export function remember(method: string, path: string, status: number, c: string) {
  if (/^\/(version|auth)(\/|$|\?)/.test(path)) return      // the connection test, and signing in
  const e = { at: new Date().toISOString(), page: plain(here()), method, path: plain(path), status, code: code(c) }
  seen = [e, ...seen.filter((x) => !(x.page === e.page && x.method === e.method && x.path === e.path && x.status === status && x.code === e.code))].slice(0, MOST)
}
export const forget = () => { seen = [] }
/** Newest first, of this page, in the last half hour. */
export const seenOn = (page: string, now = Date.now()) => seen.filter((e) => e.page === page && now - Date.parse(e.at) < 30 * 60_000)
