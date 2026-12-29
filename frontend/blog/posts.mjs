/** Reads and checks content/blog: front matter, body and images. Every problem is collected, so one run shows them all. */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { Marked } from 'marked'
import { parse as parseYaml } from 'yaml'

export const LANGS = ['ar', 'en']
export const FIELDS = ['title', 'description', 'slug', 'lang', 'category', 'tags', 'date', 'updated', 'author', 'image', 'image_alt', 'cta', 'draft', 'sources']
const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/
const RESERVED = ['en', 'ar', 'category', 'assets', 'images', 'index', 'rss', '404']   // paths the blog itself uses
const FILE = /^[a-z0-9][a-z0-9_-]*\.(png|jpe?g|webp)$/i
const MAX_IMAGE = 1024 * 1024

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
export const postPath = (lang, slug) => `/blog${lang === 'en' ? '/en' : ''}${slug ? `/${slug}` : ''}`

/** Width and height from the file itself, so the page never jumps while an image loads. */
export function imageSize(buf) {
  if (buf.length > 24 && buf.readUInt32BE(0) === 0x89504e47) return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) }
  if (buf.length > 30 && buf.toString('latin1', 0, 4) === 'RIFF' && buf.toString('latin1', 8, 12) === 'WEBP') {
    const kind = buf.toString('latin1', 12, 16)
    if (kind === 'VP8X') return { width: buf.readUIntLE(24, 3) + 1, height: buf.readUIntLE(27, 3) + 1 }
    if (kind === 'VP8L') { const b = buf.readUInt32LE(21); return { width: (b & 0x3fff) + 1, height: ((b >> 14) & 0x3fff) + 1 } }
    if (kind === 'VP8 ') return { width: buf.readUInt16LE(26) & 0x3fff, height: buf.readUInt16LE(28) & 0x3fff }
  }
  if (buf.length > 4 && buf.readUInt16BE(0) === 0xffd8) {
    for (let i = 2; i + 9 < buf.length;) {
      if (buf[i] !== 0xff) return null
      const m = buf[i + 1]
      if (m === 0xff) { i++; continue }
      if (m >= 0xc0 && m <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(m)) return { width: buf.readUInt16BE(i + 7), height: buf.readUInt16BE(i + 5) }
      i += 2 + buf.readUInt16BE(i + 2)
    }
  }
  return null
}

const isText = (v) => typeof v === 'string' && v.trim() !== ''
const isDate = (v) => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(Date.parse(v)) && new Date(v).toISOString().startsWith(v)
const isWeb = (v) => { try { return ['http:', 'https:'].includes(new URL(v).protocol) } catch { return false } }

function checkMeta(m, { lang, slug, categories, today }) {
  const out = []
  for (const f of FIELDS) if (!(f in m) || m[f] === null) out.push(`missing "${f}"`)
  for (const k of Object.keys(m)) if (!FIELDS.includes(k)) out.push(`unknown field "${k}"`)
  const bad = (f, ok, why) => { if (f in m && m[f] !== null && !ok(m[f])) out.push(`"${f}" ${why}`) }
  for (const f of ['title', 'author', 'image_alt', 'cta']) bad(f, isText, 'must be text')
  bad('title', (v) => String(v).length <= 110, 'must be 110 characters at most')
  bad('description', (v) => isText(v) && v.length >= 50 && v.length <= 200, 'must be 50 to 200 characters')
  bad('slug', (v) => v === slug, `must match the file name (${slug})`)
  bad('lang', (v) => v === lang, `must match the folder (${lang})`)
  bad('category', (v) => v in categories, `must be one of: ${Object.keys(categories).join(', ')} (content/blog/categories.yml)`)
  bad('tags', (v) => Array.isArray(v) && v.length > 0 && v.length <= 8 && v.every(isText), 'must be a list of 1 to 8 words')
  bad('date', isDate, 'must be a date like 2026-12-23')
  bad('updated', isDate, 'must be a date like 2026-12-23')
  bad('image', (v) => FILE.test(v), 'must be a png, jpg or webp file name only, kept in content/blog/images/<slug>/')
  bad('draft', (v) => typeof v === 'boolean', 'must be true or false')
  bad('sources', (v) => Array.isArray(v) && v.every((s) => s && isText(s.title) && isWeb(s.url)), 'must be a list of {title, url}, or []')
  if (isDate(m.date) && isDate(m.updated)) {
    if (m.updated < m.date) out.push('"updated" is before "date"')
    if (m.draft === false && m.updated > today) out.push('dates cannot be in the future')
  }
  if (!SLUG.test(slug) || slug.length > 60 || RESERVED.includes(slug)) out.push(`bad file name "${slug}": short lowercase English words joined by -`)
  return out
}

/** Markdown to HTML with heading ids, sized images and safe links. Raw HTML is refused: it would bypass these checks. */
function renderBody(body, { image, error }) {
  const toc = []; const links = []; const seen = new Set()
  const md = new Marked({ gfm: true })
  const plain = (tokens) => tokens.map((t) => (t.tokens ? plain(t.tokens) : (t.text ?? ''))).join('')
  md.use({ renderer: {
    heading(t) {
      if (t.depth === 1) error('no "# heading" in the text: the title is the only h1, start from ##')
      const text = plain(t.tokens)
      const base = text.toLowerCase().normalize('NFC').replace(/[^\p{L}\p{N}\p{M}]+/gu, '-').replace(/^-|-$/g, '') || 'section'
      let id = base
      for (let n = 2; seen.has(id); n++) id = `${base}-${n}`
      seen.add(id)
      if (t.depth === 2 || t.depth === 3) toc.push({ id, text, depth: t.depth })
      return `<h${t.depth} id="${esc(id)}">${this.parser.parseInline(t.tokens)}</h${t.depth}>\n`
    },
    html(t) { error(`raw HTML is not allowed: ${t.text.trim().slice(0, 60)}`); return '' },
    link(t) {
      const text = this.parser.parseInline(t.tokens)
      if (/^(\/(?!\/)|#)/.test(t.href)) { links.push(t.href); return `<a href="${esc(t.href)}">${text}</a>` }
      if (/^mailto:/.test(t.href)) return `<a href="${esc(t.href)}">${text}</a>`
      if (!isWeb(t.href)) error(`bad link "${t.href}": use https://… or a path starting with /`)
      return `<a href="${esc(t.href)}" target="_blank" rel="noopener">${text}</a>`
    },
    image(t) {
      if (!isText(t.text)) error(`image "${t.href}" has no alt text`)
      const img = image(t.href)
      return img ? `<img src="${img.src}" alt="${esc(t.text)}" width="${img.width}" height="${img.height}" loading="lazy" decoding="async">` : ''
    },
  } })
  const html = md.parse(body).replaceAll('<table>', '<div class="tw" tabindex="0"><table>').replaceAll('</table>', '</table></div>')
  return { html, toc, links, words: body.split(/\s+/).filter(Boolean).length }
}

function loadCategories(dir, errors) {
  const file = join(dir, 'categories.yml')
  if (!existsSync(file)) { errors.push('categories.yml: file not found'); return {} }
  const cats = parseYaml(readFileSync(file, 'utf8')) ?? {}
  for (const [k, c] of Object.entries(cats)) {
    if (!SLUG.test(k)) errors.push(`categories.yml: bad key "${k}"`)
    for (const l of LANGS) {
      if (!isText(c?.[l]?.name) || !isText(c?.[l]?.description)) errors.push(`categories.yml: "${k}" needs ${l}.name and ${l}.description`)
      if (c?.[l]?.about !== undefined && !(Array.isArray(c[l].about) && c[l].about.every(isText))) errors.push(`categories.yml: "${k}" ${l}.about must be a list of paragraphs`)
    }
  }
  return cats
}

/** All posts, newest first, drafts included (they are checked too, just not published). */
export function loadPosts(dir, { today, drafts = false }) {
  const errors = []; const posts = []
  const categories = loadCategories(dir, errors)
  for (const lang of LANGS) {
    const folder = join(dir, lang)
    for (const name of existsSync(folder) ? readdirSync(folder).sort() : []) {
      const at = `${lang}/${name}`
      const error = (m) => errors.push(`${at}: ${m}`)
      if (!name.endsWith('.md')) { error('only .md files belong here'); continue }
      const slug = name.slice(0, -3)
      const parts = /^\uFEFF?---\r?\n([\s\S]*?)\r?\n---\r?\n([\s\S]*)$/.exec(readFileSync(join(folder, name), 'utf8'))
      if (!parts) { error('must start with front matter between two --- lines'); continue }
      let m
      try { m = parseYaml(parts[1]) } catch (e) { error(`front matter: ${e.message.split('\n')[0]}`); continue }
      if (!m || typeof m !== 'object' || Array.isArray(m)) { error('front matter is empty'); continue }
      const problems = checkMeta(m, { lang, slug, categories, today })
      problems.forEach(error)
      const images = new Map()
      const image = (file) => {
        if (!FILE.test(file)) { error(`image "${file}": write the file name only (png, jpg, webp)`); return null }
        const path = join(dir, 'images', slug, file)
        if (!existsSync(path)) { error(`image not found: content/blog/images/${slug}/${file}`); return null }
        if (statSync(path).size > MAX_IMAGE) { error(`image "${file}" is over 1 MB`); return null }
        const size = imageSize(readFileSync(path))
        if (!size) { error(`image "${file}" is not a valid png, jpg or webp`); return null }
        images.set(file, path)
        return { ...size, src: `/blog/images/${slug}/${file}` }
      }
      const cover = FILE.test(m.image ?? '') ? image(m.image) : null
      if (cover && (cover.width < 1200 || cover.width <= cover.height)) error('the cover image must be landscape and 1200px wide or more (best: 1200x630)')
      const body = renderBody(parts[2], { image, error })
      if (!parts[2].trim()) error('the article has no text')
      if (problems.length === 0) posts.push({ ...m, at, cover, images, ...body, path: postPath(lang, slug) })
    }
  }
  for (const p of posts) {
    const twin = posts.find((q) => q.slug === p.slug && q.lang !== p.lang)
    if (twin && p.lang === 'ar' && twin.category !== p.category) errors.push(`${p.at}: category differs from ${twin.at}`)
    for (const href of p.links) {   // a link to a missing or draft article would be a 404 for the reader
      const path = href.split(/[?#]/)[0]
      if (href.startsWith('#') ? !p.toc.some((h) => `#${h.id}` === href || `#${encodeURIComponent(h.id)}` === href) : /^\/blog\/(?!category\/|en\/category\/|en$)/.test(path)
        && !posts.some((q) => q.path === path && (!q.draft || p.draft || drafts))) errors.push(`${p.at}: link to ${href}, which is not a published article or heading`)
    }
  }
  posts.sort((a, b) => b.date.localeCompare(a.date) || a.slug.localeCompare(b.slug))
  return { posts, categories, errors }
}
