import type { Lang } from './config'

/** Values that platform staff edit (Platform > Plans / Settings) are put into the static pages by nginx when a page is
 *  requested, from /api/v1/public/site/<lang>/<part> (cached for a minute). React would escape the directives, so the
 *  templates print a token and `fill` swaps it for the directive afterwards. */
export const PARTS = ['headline', 'sub', 'trial', 'from', 'plans', 'prices', 'plan-options', 'offers', 'contact', 'contact-line', 'plans-text', 'signup'] as const
export type Part = (typeof PARTS)[number]

const TOKEN = /\[\[live:([a-z-]+)(?:\|([^\]]*))?\]\]/g
/** `fallback` is what visitors see when the server has no value (or is down). It must not contain `]`. */
export const live = (part: Part, fallback = '') => `[[live:${part}|${fallback}]]`

export function fill(html: string, lang: Lang): string {
  let n = 0
  return html.replace(TOKEN, (_, part: string, fallback = '') => {
    const id = `f${n++}`
    return `<!--# block name="${id}" -->${fallback}<!--# endblock --><!--# include virtual="/_site/${lang}/${part}" stub="${id}" -->`
  })
}
/** The page as it looks without the server: for tests and text measurements. */
export const plain = (html: string) => html.replace(TOKEN, (_, _part, fallback = '') => fallback)
