/** robots.txt, sitemaps and llms.txt. */
import { BRAND } from './brand'
import { BLOG_LIVE, LANGS, pathOf, SITE, type Lang } from './config'
import { HOME } from './content/home'
import { card, meta, noindex, PATHS } from './pages'
import { live } from './ssi'

export function textFiles(): Record<string, string> {
  const all = PATHS.filter((p) => !noindex(p))
  const alt = (s: string) => LANGS.map((l) => `<xhtml:link rel="alternate" hreflang="${l}" href="${SITE}${pathOf(l, s)}"/>`).join('') + `<xhtml:link rel="alternate" hreflang="x-default" href="${SITE}${pathOf('ar', s)}"/>`
  const urls = all.flatMap((s) => LANGS.map((l) => `<url><loc>${SITE}${pathOf(l, s)}</loc>${alt(s)}</url>`)).concat(['/privacy', '/delete-account'].map((p) => `<url><loc>${SITE}${p}</loc></url>`))
  const list = (l: Lang) => all.filter(Boolean).map((s) => `- [${card(s).name[l]}${card(s).soon ? (l === 'ar' ? ' (قريبًا)' : ' (coming soon)') : ''}](${SITE}${pathOf(l, s)}): ${meta(s).desc[l]}`).join('\n')
  const maps = ['sitemap-pages.xml', ...(BLOG_LIVE ? ['sitemap-blog.xml'] : [])]
  return {
    'robots.txt': `# Cloudflare may add its own block above this one (AI crawler settings): see docs/website/SEO.md\nUser-agent: *\nDisallow: /api/\nDisallow: /admin/\n\nSitemap: ${SITE}/sitemap.xml\n`,
    'sitemap.xml': `<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${maps.map((m) => `<sitemap><loc>${SITE}/${m}</loc></sitemap>`).join('\n')}\n</sitemapindex>\n`,
    'sitemap-pages.xml': `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n${urls.join('\n')}\n</urlset>\n`,
    'llms.txt': `# ${BRAND.NAME} (${BRAND.NAME_EN}, ${BRAND.NAME_AR})\n\n> ${HOME.desc.en}\n\n${HOME.desc.ar}\n\nFormerly known as Qassa (قصّة), the salon system. Pages marked "coming soon" describe editions customers cannot use yet.\n\n## Plans (current prices)\n\n${live('plans-text', `See ${SITE}/en/pricing`)}\n\nThe first ${live('trial', '30')} days are free. Accounts are opened by the ${BRAND.NAME} team after a request on the site; there is no self sign-up.\n\n## Pages in English\n\n- [Home](${SITE}/en)\n${list('en')}\n\n## الصفحات بالعربية\n\n- [الرئيسية](${SITE}/)\n${list('ar')}\n${BLOG_LIVE ? `\n## Blog\n\n- [Blog in English](${SITE}/blog/en)\n- [المدونة بالعربية](${SITE}/blog)\n` : ''}\n## Policies\n\n- [Privacy policy](${SITE}/privacy)\n`,
  }
}
