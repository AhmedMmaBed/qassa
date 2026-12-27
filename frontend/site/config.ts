/** Addresses shared by the page templates, the sitemap and the tests. */
export const SITE = 'https://kuw1.com'   // the one address search engines should show (www and other platform hosts point here)
/** Adds the blog to the header, footer, sitemap and llms.txt. Set to false to hide it. */
export const BLOG_LIVE: boolean = true
export const BLOG = { ar: '/blog', en: '/blog/en' }

export type Lang = 'ar' | 'en'
export const LANGS: Lang[] = ['ar', 'en']
export type L = Record<Lang, string>
export const b = (ar: string, en: string): L => ({ ar, en })

/** Pages for one kind of shop. All shops and groceries have theirs under solutions/. */
export const SHOPS = ['clothing-store-pos', 'electronics-store-pos'] as const
/** Salon pages published before KUW1. Their addresses are indexed, so they never change: /barber-pos and /en/barber-pos. */
export const SALONS = ['barber-pos', 'ladies-salon-pos', 'kids-salon-pos', 'salon-booking', 'salon-commissions'] as const
export const SLUGS = [...SHOPS, ...SALONS] as const
export type Slug = (typeof SLUGS)[number]
/** '' is the home page: Arabic at the root, English at /en. Every other page: /ar/<path> and /en/<path>. */
export const pathOf = (lang: Lang, path = '') =>
  !path ? (lang === 'en' ? '/en' : '/') : lang === 'ar' && (SLUGS as readonly string[]).includes(path) ? `/${path}` : `/${lang}/${path}`
