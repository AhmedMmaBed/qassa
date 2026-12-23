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

/** Colours, fonts and dark mode come from the app's own design file, so the blog cannot drift from the site. */
function css() {
  const design = readFileSync(join(HERE, '../src/styles/design.css'), 'utf8')
  const end = design.indexOf('*{box-sizing')
  if (end < 0 || !design.includes('--brand:')) throw new Error('design.css changed: cannot find the design tokens')
  return design.slice(0, end).replaceAll('url(/fonts/', 'url(/_q/fonts/').replaceAll("format('woff2');", "format('woff2');font-display:swap;")
    + readFileSync(join(HERE, 'assets/blog.css'), 'utf8')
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
  const assets = { css: hashed('blog.css', css()), js: hashed('blog.js', readFileSync(join(HERE, 'assets/blog.js'))) }
  for (const f of ['logo.svg', 'og.png']) write(`/blog/assets/${f}`, readFileSync(join(HERE, 'assets', f)))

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
