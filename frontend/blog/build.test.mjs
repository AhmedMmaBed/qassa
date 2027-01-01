import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { build, CONTENT } from './build.mjs'
import { imageSize } from './posts.mjs'

let dir, content, out
const base = { title: 'Fewer no-shows', description: 'How a salon can cut missed appointments with reminders and small deposits.', slug: 'no-shows', lang: 'en', category: 'bookings', tags: ['bookings'], date: '2026-12-01', updated: '2026-12-10', author: 'KUW1 team', image: 'cover.png', image_alt: 'A calendar', cta: 'Try it', draft: false, sources: [{ title: 'Source', url: 'https://example.com/a?b=1&c=2' }] }
const TEXT = 'Intro.\n\n## First & best\n\nText [out](https://example.com).\n\n### Detail\n\n## Second\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n'
function post(over = {}, body = TEXT, drop = []) {
  const m = { ...base, ...over }
  drop.forEach((k) => delete m[k])
  const slug = over.file ?? m.slug ?? base.slug
  delete m.file
  mkdirSync(join(content, over.folder ?? m.lang ?? 'en'), { recursive: true })
  delete m.folder
  writeFileSync(join(content, over.folder ?? m.lang ?? 'en', `${slug}.md`), `---\n${Object.entries(m).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join('\n')}\n---\n${body}`)
  mkdirSync(join(content, 'images', slug), { recursive: true })
  cpSync(join(CONTENT, 'images/sample-article/cover.png'), join(content, 'images', slug, 'cover.png'))
}
const run = (o = {}) => build({ content, out, today: '2026-12-23', ...o })
const read = (p) => readFileSync(join(out, p), 'utf8')
const ld = (html) => [...html.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/g)].map((m) => JSON.parse(m[1]))

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'blog-')); content = join(dir, 'content'); out = join(dir, 'out')
  mkdirSync(content); cpSync(join(CONTENT, 'categories.yml'), join(content, 'categories.yml'))
})
afterEach(() => rmSync(dir, { recursive: true, force: true }))

describe('the repository’s own content', () => {
  it('is valid, and drafts stay out of the normal build', () => {
    const { posts } = build({ out })
    expect(posts.some((p) => p.draft)).toBe(false)
    expect(existsSync(join(out, 'blog/sample-article'))).toBe(false)
    expect(existsSync(join(out, 'blog/images/sample-article'))).toBe(false)
    for (const f of ['blog/index.html', 'blog/en/index.html', 'blog/rss.xml', 'sitemap-blog.xml']) expect(read(f)).not.toContain('sample-article')
    build({ out, drafts: true })
    expect(read('blog/sample-article/index.html')).toContain('content="noindex"')
    expect(read('sitemap-blog.xml')).not.toContain('sample-article')
  })

  it('fits what Google shows: titles up to 60 characters, category pages with a full description and text', () => {
    const { posts } = build({ out })
    for (const page of ['blog/index.html', 'blog/en/index.html', 'blog/404.html', ...posts.map((p) => `${p.path.slice(1)}/index.html`)]) {
      expect(read(page).match(/<title>.*?<\/title>/s)[0], page).not.toMatch(/undefined|null|NaN/)
    }
    expect(posts.filter((p) => p.title.length > 60).map((p) => `${p.lang}/${p.slug}`)).toEqual([])
    for (const lang of ['', 'en/']) for (const c of new Set(posts.map((p) => p.category))) {
      const html = read(`blog/${lang}category/${c}/index.html`)
      const { length } = html.match(/<meta name="description" content="([^"]*)"/)[1]
      expect(length, `${lang}${c}`).toBeGreaterThanOrEqual(120); expect(length, `${lang}${c}`).toBeLessThanOrEqual(160)
      expect(html).toContain('<section class="about">')
    }
  })
})

describe('article page', () => {
  it('has the full text, search tags, structured data and sized images', () => {
    post(); post({ lang: 'ar', title: 'غياب أقل "للعملاء"' })
    run()
    const en = read('blog/en/no-shows/index.html'); const ar = read('blog/no-shows/index.html')
    expect(ar).toContain('<html lang="ar" dir="rtl">'); expect(en).toContain('<html lang="en" dir="ltr">')
    expect(ar).toContain('<title>غياب أقل &quot;للعملاء&quot; | مدونة KUW1</title>')
    expect(en).toContain('<link rel="canonical" href="https://kuw1.com/blog/en/no-shows">')
    for (const html of [ar, en]) {
      expect(html).toContain('hreflang="ar" href="https://kuw1.com/blog/no-shows"')
      expect(html).toContain('hreflang="en" href="https://kuw1.com/blog/en/no-shows"')
      expect(html).toContain('hreflang="x-default" href="https://kuw1.com/blog/no-shows"')
      expect(html.match(/<h1/g)).toHaveLength(1)
      for (const img of html.match(/<img[^>]*>/g)) { expect(img).toMatch(/width="\d+" height="\d+"/); expect(img).toContain('alt=') }
    }
    expect(en).toContain('property="og:image" content="https://kuw1.com/blog/images/no-shows/cover.png"')
    const [article, crumbs] = ld(en)
    expect(article).toMatchObject({ '@type': 'BlogPosting', headline: 'Fewer no-shows', inLanguage: 'en', datePublished: '2026-12-01T00:00:00+03:00', dateModified: '2026-12-10T00:00:00+03:00', author: { '@type': 'Organization' }, citation: ['https://example.com/a?b=1&c=2'] })
    expect(crumbs).toMatchObject({ '@type': 'BreadcrumbList' }); expect(crumbs.itemListElement).toHaveLength(4)
    expect(en).toContain('<a href="#first-best">First &amp; best</a>'); expect(en).toContain('<h2 id="first-best">First &amp; best</h2>')
    expect(en).toContain('href="/en?from=blog%2Fen%2Fno-shows#signup"'); expect(ar).toContain('href="/?from=blog%2Fno-shows#signup"')
    expect(en).toContain('href="/en/pricing"'); expect(en).not.toMatch(/href="\/(#|")/)
    expect(existsSync(join(out, 'blog/images/no-shows/cover.png'))).toBe(true)
  })
  it('claims no other language when there is none', () => {
    post(); run()
    const html = read('blog/en/no-shows/index.html')
    expect(html).not.toContain('hreflang="ar" href="https'); expect(html).toContain('hreflang="x-default" href="https://kuw1.com/blog/en/no-shows"')
    expect(html).toContain('href="/blog" lang="ar"')
    expect(read('blog/index.html')).toContain('content="noindex"')   // an empty list is not offered to search engines
  })
  it('keeps front matter from breaking out of the page', () => {
    post({ title: '</script><b>x', author: 'Sara "S" <i>' }); run()
    const html = read('blog/en/no-shows/index.html')
    expect(html).not.toContain('</script><b>'); expect(ld(html)[0]).toMatchObject({ headline: '</script><b>x', author: { '@type': 'Person' } })
  })
})

it('lists, categories, related, RSS and sitemap agree', () => {
  post(); post({ slug: 'deposits', date: '2026-12-05' }); post({ slug: 'payroll', category: 'finance', tags: ['staff'] })
  run()
  const list = read('blog/en/index.html')
  expect(list.indexOf('/blog/en/deposits')).toBeLessThan(list.indexOf('/blog/en/no-shows'))
  const cat = read('blog/en/category/finance/index.html')
  expect(cat).toContain('/blog/en/payroll'); expect(cat).not.toContain('/blog/en/deposits')
  expect(existsSync(join(out, 'blog/en/category/growth'))).toBe(false)
  const more = read('blog/en/no-shows/index.html').split('class="more"')[1]
  expect(more.indexOf('/blog/en/deposits"')).toBeLessThan(more.indexOf('/blog/en/payroll"'))
  expect(read('blog/en/rss.xml').match(/<item>/g)).toHaveLength(3); expect(read('blog/rss.xml')).not.toContain('<item>')
  const map = read('sitemap-blog.xml')
  expect([...map.matchAll(/<loc>(.*?)<\/loc>/g)].map((m) => m[1].replace('https://kuw1.com', '')).sort()).toEqual(['/blog/en', '/blog/en/category/bookings', '/blog/en/category/finance', '/blog/en/deposits', '/blog/en/no-shows', '/blog/en/payroll'])
  expect(map).toContain('<loc>https://kuw1.com/blog/en/no-shows</loc><lastmod>2026-12-10</lastmod>')
})

describe('refuses to build', () => {
  const fails = (why) => { expect(() => run()).toThrow(why); expect(existsSync(out)).toBe(false) }
  it.each(Object.keys(base))('without "%s"', (field) => { post({ file: 'no-shows', folder: 'en' }, TEXT, [field]); fails(`en/no-shows.md: missing "${field}"`) })
  it.each([
    [{ title: ' ' }, '"title" must be text'], [{ description: 'short' }, '"description"'], [{ slug: 'other', file: 'no-shows' }, 'must match the file name'],
    [{ lang: 'ar', folder: 'en' }, 'must match the folder'], [{ category: 'nope' }, 'must be one of'], [{ tags: [] }, '"tags"'], [{ date: '2026-02-31' }, '"date"'],
    [{ updated: '2026-11-01' }, '"updated" is before'], [{ date: '2027-01-01', updated: '2027-01-01' }, 'in the future'], [{ image: '../x.png' }, 'file name only'],
    [{ image: 'none.png' }, 'image not found'], [{ draft: 'no' }, '"draft" must be'], [{ sources: ['x'] }, '"sources"'], [{ sources: [{ title: 'x', url: 'javascript:alert(1)' }] }, '"sources"'],
    [{ autor: 'x' }, 'unknown field "autor"'], [{ slug: 'category' }, 'bad file name'], [{ slug: 'No_Shows' }, 'bad file name'], [{ draft: true, title: '' }, '"title" must be text'],
  ])('for %j', (over, why) => { post(over); fails(why) })
  it.each([['# Big', 'only h1'], ['<script>x</script>', 'raw HTML'], ['a <b>x</b>', 'raw HTML'], ['![](cover.png)', 'no alt text'], ['![x](gone.png)', 'image not found'],
    ['[x](javascript:alert(1))', 'bad link'], ['[x](//evil.example)', 'bad link'], ['[x](/blog/en/gone)', 'not a published article'], ['[x](#gone)', 'not a published article or heading'], ['', 'no text']])('for the text %s', (body, why) => { post({}, body); fails(why) })
  it('for a link to a draft, or two languages in different categories', () => {
    post({ slug: 'later', draft: true }); post({}, '[x](/blog/en/later)'); fails('not a published article')
    post({ slug: 'later', draft: false }); post({ lang: 'ar', category: 'finance' }); fails('category differs')
  })
})

it('reads image sizes', () => {
  expect(imageSize(readFileSync(join(CONTENT, 'images/sample-article/cover.png')))).toEqual({ width: 1200, height: 630 })
  expect(imageSize(Buffer.from('not an image, just text that is long enough'))).toBe(null)
  const vp8x = Buffer.alloc(40); vp8x.write('RIFF', 0); vp8x.write('WEBPVP8X', 8); vp8x.writeUIntLE(1199, 24, 3); vp8x.writeUIntLE(629, 27, 3)
  expect(imageSize(vp8x)).toEqual({ width: 1200, height: 630 })
})
