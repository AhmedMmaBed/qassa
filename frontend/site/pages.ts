/** Every public page, by path. The sitemap, the menus and the build all start here. */
import { RELEASED, type Release } from './brand'
import { SLUGS, type L, type Slug, b } from './config'
import { HOME } from './content/home'
import { COMPANY } from './content/pages'
import { PRODUCTS } from './content/products'
import { PAGES as SALONS } from './content/salons'
import { SOLUTIONS } from './content/solutions'
import type { SitePage } from './content/types'

export const SITE_PAGES: Record<string, SitePage> = { ...COMPANY, ...PRODUCTS, ...SOLUTIONS }
export const isSalon = (p: string): p is Slug => (SLUGS as readonly string[]).includes(p)
export const PATHS: string[] = ['', ...Object.keys(SITE_PAGES), ...SLUGS]
export const isSoon = (r?: Release) => !!r && !RELEASED[r]
export const noindex = (path: string) => !!SITE_PAGES[path]?.noindex

/** What a link to a page says. */
export function card(path: string): { name: L; teaser: L; soon?: Release } {
  if (isSalon(path)) return { name: b(SALONS[path].ar.name, SALONS[path].en.name), teaser: b(SALONS[path].ar.teaser, SALONS[path].en.teaser) }
  const p = SITE_PAGES[path]
  if (!p) throw new Error(`no page ${path}`)
  return { name: p.name, teaser: p.teaser, soon: isSoon(p.soon) ? p.soon : undefined }
}
export function meta(path: string): { title: L; desc: L } {
  if (!path) return { title: HOME.title, desc: HOME.desc }
  if (isSalon(path)) return { title: b(SALONS[path].ar.title, SALONS[path].en.title), desc: b(SALONS[path].ar.description, SALONS[path].en.description) }
  return SITE_PAGES[path]
}
