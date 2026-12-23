/** Shared by the page templates, the sitemap and the tests. */
export const SITE = 'https://kuw1.com'   // the one address search engines should show (www and other platform hosts point here)
/** Set to true when /blog and /sitemap-blog.xml are served: adds the blog to the header, footer, sitemap and llms.txt. */
export const BLOG_LIVE: boolean = false
export const BLOG = { ar: '/blog', en: '/blog/en' }

export type Lang = 'ar' | 'en'
export const SLUGS = ['barber-pos', 'ladies-salon-pos', 'kids-salon-pos', 'salon-booking', 'salon-commissions'] as const
export type Slug = (typeof SLUGS)[number]
/** '' is the home page. Arabic at the root, English under /en. */
export const pathOf = (lang: Lang, slug: Slug | '' = '') => (lang === 'en' ? `/en${slug && `/${slug}`}` : `/${slug}`)
