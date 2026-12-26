/** Shared by the page templates, the sitemap and the tests. */
export const SITE = 'https://kuw1.com'   // the one address search engines should show (www and other platform hosts point here)
/** Adds the blog to the header, footer, sitemap and llms.txt. Set to false to hide it. */
export const BLOG_LIVE: boolean = true
export const BLOG = { ar: '/blog', en: '/blog/en' }

export type Lang = 'ar' | 'en'
export const SHOPS = ['retail-pos', 'grocery-pos', 'clothing-store-pos', 'electronics-store-pos'] as const
export const SALONS = ['barber-pos', 'ladies-salon-pos', 'kids-salon-pos', 'salon-booking', 'salon-commissions'] as const
export const SLUGS = [...SHOPS, ...SALONS] as const
export type Slug = (typeof SLUGS)[number]
/** '' is the home page. Arabic at the root, English under /en. */
export const pathOf = (lang: Lang, slug: Slug | '' = '') => (lang === 'en' ? `/en${slug && `/${slug}`}` : `/${slug}`)
