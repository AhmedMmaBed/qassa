import { LANGS, pathOf } from './config'
import { PATHS } from './pages'
import { fill } from './ssi'
import { notFound, page, type Assets } from './templates'
import { textFiles } from './textfiles'

/** File name in site-dist → content. nginx serves /ar/pricing from ar/pricing.html and / from index.html. */
export function render(a: Assets): Record<string, string> {
  const out: Record<string, string> = { '404.html': fill(notFound(a), 'ar') }
  for (const lang of LANGS) for (const path of PATHS) out[`${pathOf(lang, path).slice(1) || 'index'}.html`] = fill(page(a, lang, path), lang)
  for (const [name, body] of Object.entries(textFiles())) out[name] = fill(body, 'en')
  return out
}
