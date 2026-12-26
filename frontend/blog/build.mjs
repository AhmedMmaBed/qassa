/** Builds the public blog as plain HTML: content/blog → dist-blog (served by nginx on the platform host only).
 *  node blog/build.mjs            published articles (drafts are checked but left out)
 *  node blog/build.mjs --drafts   drafts too, for a local look (or BLOG_DRAFTS=1) */
import { createHash } from 'node:crypto'
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { LANGS, loadPosts, postPath } from './posts.mjs'
import { articlePage, listPage, notFoundPage, rss, sitemap } from './templates.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
export const CONTENT = join(HERE, '../../content/blog')
export const OUT = join(HERE, '../dist-blog')

/** Colours and fonts come from the public site's own stylesheet, so the blog cannot drift from it. */
const SITE = join(HERE, '../site')
function css(font) {
  const site = readFileSync(join(SITE, 'site.css'), 'utf8')
  const end = site.indexOf('*,::before')
  if (end < 0 || !site.includes('--action:')) throw new Error('site.css changed: cannot find the design tokens')
  return site.slice(0, end).replace(/asset\(fonts\/([^)]+)\)/g, (_, f) => `url(${font[f]})`) + readFileSync(join(HERE, 'assets/blog.css'), 'utf8')
}

export function build({ content = CONTENT, out = OUT, drafts = false, site = 'https://kuw1.com', today = new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10) } = {}) {
  const { posts: all, categories, errors } = loadPosts(content, { today, drafts })
  if (errors.length) throw new Error(`Blog content has ${errors.length} problem(s):\n${errors.map((e) => `  - ${e}`).join('\n')}`)
  const posts = all.filter((p) => drafts || !p.draft)

  rmSync(out, { recursive: true, force: true })
  const write = (path, data) => { const f = join(out, path); mkdirSync(dirname(f), { recursive: true }); writeFileSync(f, data) }
  const page = (path, html) => write(`${path}/index.html`, html)
  const hashed = (name, data) => {
    const [base, ext] = name.split('.')
    const path = `/blog/assets/${base}.${createHash('sha256').update(data).digest('hex').slice(0, 10)}.${ext}`
    write(path, data)
    return path
  }
  const font = Object.fromEntries(['manrope.woff2', 'plex-arabic-400.woff2', 'plex-arabic-700.woff2'].map((f) => [f, hashed(f, readFileSync(join(SITE, 'assets/fonts', f)))]))
  const assets = { font, css: hashed('blog.css', css(font)), js: hashed('blog.js', readFileSync(join(HERE, 'assets/blog.js'))) }
  for (const [f, from] of [['logo.svg', 'icon.svg'], ['logo.png', 'icon-512.png'], ['og-ar.png', 'og-ar.png'], ['og-en.png', 'og-en.png']]) write(`/blog/assets/${f}`, readFileSync(join(SITE, 'assets/brand', from)))

  const ctx = { site: site.replace(/\/$/, ''), assets, categories, posts }
  for (const lang of LANGS) {
    const mine = posts.filter((p) => p.lang === lang)
    page(postPath(lang), listPage(ctx, { lang, posts: mine }))
    for (const category of Object.keys(categories)) {
      const inIt = mine.filter((p) => p.category === category)
      if (inIt.length) page(`${postPath(lang)}/category/${category}`, listPage(ctx, { lang, posts: inIt, category }))
    }
    write(`${postPath(lang)}/rss.xml`, rss(ctx, lang, mine))
  }
  for (const p of posts) {
    page(p.path, articlePage(ctx, p))
    for (const [file, from] of p.images) {
      const to = join(out, 'blog/images', p.slug, file)
      mkdirSync(dirname(to), { recursive: true }); copyFileSync(from, to)
    }
  }
  write('/blog/404.html', notFoundPage(ctx))
  write('/sitemap-blog.xml', sitemap(ctx))
  return { posts, skipped: all.length - posts.length }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  try {
    const { posts, skipped } = build({ drafts: process.argv.includes('--drafts') || process.env.BLOG_DRAFTS === '1', site: process.env.BLOG_SITE_URL || undefined })
    console.log(`Blog: ${posts.length} page(s) built, ${skipped} draft(s) left out → dist-blog`)
  } catch (e) { console.error(e.message); process.exit(1) }
}
