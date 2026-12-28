/** Where a contact request came from, sent with the form and described in the privacy policy (public/legal/privacy.html).
 *  No cookies and no visitor id: the first page of the visit is remembered in this tab only (sessionStorage), and
 *  nothing is sent unless the visitor submits the form. */
export type Visit = { page: string; referrer: string; campaign: string; landing?: string }   // landing: the first page of the visit

const cut = (s: string, n: number) => s.replace(/\s+/g, ' ').trim().slice(0, n)

/** `page` is filled only when a blog article sent the visitor (/?from=blog/<article>). Of the other site only its name
 *  is kept, never the full address, which can hold what the person was reading or searching for. */
export function readVisit(search: string, referrer: string, host: string): Visit {
  const q = new URLSearchParams(search), from = q.get('from') ?? ''
  let ref = ''
  try { ref = new URL(referrer).hostname.replace(/^www\./, '') } catch { /* opened directly */ }
  return {
    page: /^blog(\/[a-z0-9-]{1,60}){0,3}$/.test(from) ? `/${from}` : '',
    referrer: ref === host.replace(/^www\./, '') ? '' : cut(ref, 100),
    campaign: cut(['utm_source', 'utm_medium', 'utm_campaign'].map((k) => cut(q.get(k) ?? '', 50)).filter(Boolean).join(' / '), 160),
  }
}

/** The first visit in this tab wins, except that a new article or campaign link replaces it. */
export const mergeVisit = (saved: Visit | null, now: Visit, landing = ''): Visit => (!saved || now.page || now.campaign ? { ...now, landing: cut(landing, 200) } : saved)

export const leadSource = (v: Visit, path: string) => ({ source_page: v.page || cut(path, 200), source_referrer: v.referrer, source_campaign: v.campaign, source_landing: v.landing ?? '' })
