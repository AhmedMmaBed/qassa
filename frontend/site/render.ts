import { SLUGS, type Lang } from './config'
import { fill } from './ssi'
import { notFound, page, textFiles, type Assets } from './templates'

/** File name in site-dist → content. nginx serves /barber-pos from barber-pos.html and /en from en.html. */
export function render(a: Assets): Record<string, string> {
  const out: Record<string, string> = { '404.html': fill(notFound(a), 'ar') }
  for (const lang of ['ar', 'en'] as Lang[]) for (const slug of ['', ...SLUGS] as const) {
    const name = lang === 'ar' ? slug || 'index' : slug ? `en/${slug}` : 'en'
    out[`${name}.html`] = fill(page(a, lang, slug), lang)
  }
  for (const [name, body] of Object.entries(textFiles())) out[name] = fill(body, 'en')
  return out
}
