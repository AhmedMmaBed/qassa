/** The blog's pages. Everything a reader or a search engine needs is in the HTML; blog.js only adds the WhatsApp button. */
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { esc, postPath } from './posts.mjs'

const T = {
  ar: {
    dir: 'rtl', brand: 'KUW1', team: 'فريق KUW1', blog: 'المدونة', title: 'مدونة KUW1', tag: 'نصائح لإدارة الصالونات والمحلات', home: 'الرئيسية',
    sub: 'أفكار وأدلة عملية لأصحاب المحلات والصالونات في الكويت: الكاشير والمخزون والحجوزات والموظفون والحسابات.',
    features: 'المنتجات', prices: 'الأسعار', login: 'تسجيل الدخول', try: 'احجز عرضًا', other: 'English', all: 'كل المقالات', cats: 'التصنيفات',
    toc: 'محتويات المقال', related: 'مقالات مرتبطة', sources: 'المصادر', by: 'بقلم', published: 'نُشر في', updated: 'آخر تحديث', tags: 'الوسوم',
    mins: (n) => (n === 1 ? 'دقيقة قراءة' : n === 2 ? 'دقيقتا قراءة' : n <= 10 ? `${n} دقائق قراءة` : `${n} دقيقة قراءة`),
    ctaSub: 'اترك بياناتك ويتواصل معك فريقنا ليجهّز حساب نشاطك.', wa: 'راسلنا عبر واتساب', waText: (t) => `مرحبًا، قرأت مقال «${t}» وأريد معرفة المزيد عن KUW1`,
    about: (c) => `عن «${c}»`, listCta: 'جرّب KUW1 في نشاطك', empty: 'المقالات الأولى في الطريق.', emptySub: 'حتى ذلك الوقت، تعرّف على ما يقدّمه KUW1 لنشاطك.', draft: 'مسودة — غير منشورة',
    privacy: 'سياسة الخصوصية', nfTitle: 'الصفحة غير موجودة', nfSub: 'ربما تغيّر رابط المقال أو حُذف.', crumbs: 'مسار الصفحة', skip: 'انتقل إلى المحتوى', nav: 'القائمة الرئيسية',
  },
  en: {
    dir: 'ltr', brand: 'KUW1', team: 'KUW1 team', blog: 'Blog', title: 'KUW1 blog', tag: 'Running a salon or a shop', home: 'Home',
    sub: 'Practical ideas and guides for shop and salon owners in Kuwait: checkout, stock, bookings, staff and accounts.',
    features: 'Products', prices: 'Pricing', login: 'Log in', try: 'Book a demo', other: 'العربية', all: 'All articles', cats: 'Categories',
    toc: 'In this article', related: 'Related articles', sources: 'Sources', by: 'By', published: 'Published', updated: 'Updated', tags: 'Tags',
    mins: (n) => `${n} min read`,
    ctaSub: 'Leave your details and our team will set up your account.', wa: 'WhatsApp us', waText: (t) => `Hello, I read “${t}” and would like to know more about KUW1`,
    about: (c) => `About ${c.toLowerCase()}`, listCta: 'Try KUW1 in your business', empty: 'The first articles are on their way.', emptySub: 'Until then, see what KUW1 can do for your business.', draft: 'Draft — not published',
    privacy: 'Privacy policy', nfTitle: 'Page not found', nfSub: 'The article may have moved or been removed.', crumbs: 'Breadcrumb', skip: 'Skip to content', nav: 'Main menu',
  },
}
const LOGO = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../site/assets/brand/logo.svg'), 'utf8').replace(/<\?xml[^>]*>\s*/, '').replace('<svg', '<svg aria-hidden="true"')
const PIXEL = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../site/meta-pixel.html'), 'utf8')
const other = (lang) => (lang === 'ar' ? 'en' : 'ar')
const day = (d, lang) => `<time datetime="${d}">${new Date(d).toLocaleDateString(lang === 'ar' ? 'ar-u-nu-latn' : 'en-GB', { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' })}</time>`
const stamp = (d) => `${d}T00:00:00+03:00`
const json = (o) => `<script type="application/ld+json">${JSON.stringify(o).replace(/</g, '\\u003c')}</script>`
const homePath = (lang) => (lang === 'en' ? '/en' : '/')
const catPath = (lang, c) => `${postPath(lang)}/category/${c}`
/** The home page's contact form, told which page sent the visitor (Landing adds it to the request). */
const tryUrl = (path, lang) => `${homePath(lang)}?from=${encodeURIComponent(path.slice(1))}#signup`

/** alternates: [[lang, path]], every language version of this page, itself included. */
function layout({ site, assets }, { lang, title, description, path, alternates = [], image, type = 'website', extraHead = '', ld = [], noindex, langHref, body, waText }) {
  const t = T[lang]
  const url = site + path
  const img = image ?? { src: `/blog/assets/og-${lang}.png`, width: 1200, height: 630, alt: t.title }
  const cta = tryUrl(path, lang)
  return `<!doctype html>
<html lang="${lang}" dir="${t.dir}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}">
${noindex ? '<meta name="robots" content="noindex">' : `<meta name="robots" content="max-image-preview:large">
<link rel="canonical" href="${url}">
${alternates.map(([l, p]) => `<link rel="alternate" hreflang="${l}" href="${site}${p}">`).join('\n')}
<link rel="alternate" hreflang="x-default" href="${site}${(alternates.find(([l]) => l === 'ar') ?? alternates[0])[1]}">`}
<link rel="alternate" type="application/rss+xml" title="${esc(t.title)}" href="${postPath(lang)}/rss.xml">
<meta property="og:type" content="${type}">
<meta property="og:site_name" content="${t.brand}">
<meta property="og:locale" content="${lang === 'ar' ? 'ar_KW' : 'en_US'}">
<meta property="og:title" content="${esc(title)}">
<meta property="og:description" content="${esc(description)}">
<meta property="og:url" content="${url}">
<meta property="og:image" content="${site}${img.src}">
<meta property="og:image:width" content="${img.width}">
<meta property="og:image:height" content="${img.height}">
<meta property="og:image:alt" content="${esc(img.alt)}">
<meta name="twitter:card" content="summary_large_image">
${extraHead}<meta name="theme-color" content="#09090B">
<link rel="icon" href="/blog/assets/logo.svg" type="image/svg+xml">
<link rel="preload" href="${assets.font[lang === 'ar' ? 'noto-arabic-400.woff2' : 'manrope.woff2']}" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="${assets.css}">
<script src="${assets.js}" defer></script>
${noindex ? '' : ld.map(json).join('\n')}
${PIXEL.slice(0, PIXEL.lastIndexOf('<!--# if'))}</head>
<body data-wa-text="${esc(waText ?? t.waText(title))}">
${PIXEL.slice(PIXEL.lastIndexOf('<!--# if'))}<a class="skip" href="#main">${t.skip}</a>
<header class="top"><div class="wrap">
<a class="logo" href="${homePath(lang)}" aria-label="${t.brand}: ${t.home}">${LOGO}</a>
<nav aria-label="${t.nav}">
<a class="wide" href="/${lang}/products">${t.features}</a><a class="wide" href="/${lang}/pricing">${t.prices}</a>
<a href="${postPath(lang)}">${t.blog}</a>
<a href="${langHref ?? postPath(other(lang))}" lang="${other(lang)}" hreflang="${other(lang)}">${t.other}</a>
<a class="btn brand" href="${cta}" data-try>${t.try}</a>
</nav></div></header>
<main id="main" class="wrap">
${body}
</main>
<footer class="foot"><div class="wrap">
<span>© ${t.brand}</span>
<nav aria-label="${t.blog}"><a href="${homePath(lang)}">${t.home}</a><a href="${postPath(lang)}">${t.blog}</a><a href="${postPath(lang)}/rss.xml">RSS</a><a href="/privacy">${t.privacy}</a><a href="/login">${t.login}</a></nav>
</div></footer>
</body>
</html>
`
}

const crumbs = (lang, items) => `<nav class="crumbs" aria-label="${T[lang].crumbs}"><ol>${items.map(([name, path], i) => `<li>${i === items.length - 1 ? `<span aria-current="page">${esc(name)}</span>` : `<a href="${path}">${esc(name)}</a>`}</li>`).join('')}</ol></nav>`
const crumbsLd = (site, items) => ({ '@context': 'https://schema.org', '@type': 'BreadcrumbList',
  itemListElement: items.map(([name, path], i) => ({ '@type': 'ListItem', position: i + 1, name, item: site + path })) })
const publisher = (site) => ({ '@type': 'Organization', name: 'KUW1', url: `${site}/`, logo: { '@type': 'ImageObject', url: `${site}/blog/assets/logo.png` } })
const ctaBox = (lang, title, path) => `<aside class="cta"><div><h2>${esc(title)}</h2><p>${T[lang].ctaSub}</p></div><div class="acts"><a class="btn brand" href="${tryUrl(path, lang)}" data-try>${T[lang].try}</a><a class="btn line" data-wa hidden target="_blank" rel="noopener">${T[lang].wa}</a></div></aside>`

function card(p, { categories }, eager, h = 'h2') {
  return `<li class="card"><a class="pic" href="${p.path}" tabindex="-1" aria-hidden="true"><img src="${p.cover.src}" alt="" width="${p.cover.width}" height="${p.cover.height}"${eager ? ' fetchpriority="high"' : ' loading="lazy"'} decoding="async"></a>
<div class="in"><a class="cat" href="${catPath(p.lang, p.category)}">${esc(categories[p.category][p.lang].name)}</a>${p.draft ? `<span class="draft">${T[p.lang].draft}</span>` : ''}
<${h}><a href="${p.path}">${esc(p.title)}</a></${h}><p>${esc(p.description)}</p>
<div class="meta">${day(p.date, p.lang)}<span>${T[p.lang].mins(mins(p))}</span></div></div></li>`
}
const mins = (p) => Math.max(1, Math.round(p.words / 200))
const tail = (title, t) => (title.length > 48 ? title : `${title} | ${t.title}`)   // no brand on long titles: search results would cut them

/** /blog, /blog/en and their category pages. */
export function listPage(ctx, { lang, posts, category }) {
  const t = T[lang]
  const cat = category && ctx.categories[category][lang]
  const path = category ? catPath(lang, category) : postPath(lang)
  const has = (l) => ctx.posts.some((p) => p.lang === l && (!category || p.category === category))
  const alternates = ['ar', 'en'].filter(has).map((l) => [l, category ? catPath(l, category) : postPath(l)])
  const used = Object.keys(ctx.categories).filter((c) => ctx.posts.some((p) => p.lang === lang && p.category === c))
  const trail = [[t.home, homePath(lang)], [t.blog, postPath(lang)], ...(cat ? [[cat.name, path]] : [])]
  const chip = (href, name, on) => `<a href="${href}"${on ? ' aria-current="page"' : ''}>${esc(name)}</a>`
  const title = cat ? cat.name : t.title
  const description = cat ? cat.description : t.sub
  return layout(ctx, {
    lang, path, alternates, description, title: cat ? `${cat.name} | ${t.title}` : `${t.title} | ${t.tag}`,
    noindex: posts.length === 0 || posts.every((p) => p.draft), langHref: alternates.find(([l]) => l !== lang)?.[1], waText: t.waText(t.title),
    ld: [{ '@context': 'https://schema.org', '@type': cat ? 'CollectionPage' : 'Blog', name: title, description, url: ctx.site + path, inLanguage: lang, publisher: publisher(ctx.site),
      [cat ? 'hasPart' : 'blogPost']: posts.map((p) => ({ '@type': 'BlogPosting', headline: p.title, url: ctx.site + p.path, datePublished: stamp(p.date) })) }, crumbsLd(ctx.site, trail)],
    body: `${cat ? crumbs(lang, trail) : ''}
<div class="lead"><h1>${esc(title)}</h1><p>${esc(description)}</p></div>
${used.length ? `<nav class="chips" aria-label="${t.cats}">${chip(postPath(lang), t.all, !cat)}${used.map((c) => chip(catPath(lang, c), ctx.categories[c][lang].name, c === category)).join('')}</nav>` : ''}
${posts.length ? `<ul class="cards${cat ? '' : ' first'}">${posts.map((p, i) => card(p, ctx, i === 0)).join('\n')}</ul>` : `<div class="empty"><h2>${t.empty}</h2><p>${t.emptySub}</p><a class="btn line" href="${homePath(lang)}">${t.home}</a></div>`}
${cat?.about ? `<section class="about"><h2>${esc(t.about(cat.name))}</h2>${cat.about.map((x) => `<p>${esc(x)}</p>`).join('')}</section>` : ''}
${ctaBox(lang, t.listCta, path)}`,
  })
}

/** Same category first, then shared tags, then the newest. */
export function related(p, posts, n = 3) {
  const score = (q) => (q.category === p.category ? 2 : 0) + q.tags.filter((x) => p.tags.includes(x)).length
  return posts.filter((q) => q.lang === p.lang && q.slug !== p.slug).sort((a, b) => score(b) - score(a) || b.date.localeCompare(a.date)).slice(0, n)
}

export function articlePage(ctx, p) {
  const { lang } = p
  const t = T[lang]
  const cat = ctx.categories[p.category][lang]
  const alternates = ctx.posts.filter((q) => q.slug === p.slug).sort((a, b) => a.lang.localeCompare(b.lang)).map((q) => [q.lang, q.path])
  const trail = [[t.home, homePath(lang)], [t.blog, postPath(lang)], [cat.name, catPath(lang, p.category)], [p.title, p.path]]
  const more = related(p, ctx.posts)
  const team = [T.ar.team, T.en.team].includes(p.author)
  return layout(ctx, {
    lang, path: p.path, alternates, title: tail(p.title, t), description: p.description, type: 'article', noindex: p.draft, waText: t.waText(p.title),
    image: { ...p.cover, alt: p.image_alt }, langHref: alternates.find(([l]) => l !== lang)?.[1],
    extraHead: `<meta property="article:published_time" content="${stamp(p.date)}">\n<meta property="article:modified_time" content="${stamp(p.updated)}">\n<meta property="article:section" content="${esc(cat.name)}">\n${p.tags.map((x) => `<meta property="article:tag" content="${esc(x)}">\n`).join('')}`,
    ld: [{ '@context': 'https://schema.org', '@type': 'BlogPosting', headline: p.title, description: p.description, inLanguage: lang, url: ctx.site + p.path, mainEntityOfPage: ctx.site + p.path,
      image: { '@type': 'ImageObject', url: ctx.site + p.cover.src, width: p.cover.width, height: p.cover.height }, datePublished: stamp(p.date), dateModified: stamp(p.updated),
      author: team ? { '@type': 'Organization', name: p.author, url: `${ctx.site}/` } : { '@type': 'Person', name: p.author },
      publisher: publisher(ctx.site), articleSection: cat.name, keywords: p.tags, wordCount: p.words, ...(p.sources.length ? { citation: p.sources.map((s) => s.url) } : {}) }, crumbsLd(ctx.site, trail)],
    body: `${crumbs(lang, trail)}
<article>
<header class="art"><a class="cat" href="${catPath(lang, p.category)}">${esc(cat.name)}</a>${p.draft ? `<span class="draft">${t.draft}</span>` : ''}
<h1>${esc(p.title)}</h1><p class="sum">${esc(p.description)}</p>
<div class="meta"><span>${t.by} ${esc(p.author)}</span><span>${t.published} ${day(p.date, lang)}</span>${p.updated !== p.date ? `<span>${t.updated} ${day(p.updated, lang)}</span>` : ''}<span>${t.mins(mins(p))}</span></div></header>
<img class="cover" src="${p.cover.src}" alt="${esc(p.image_alt)}" width="${p.cover.width}" height="${p.cover.height}" fetchpriority="high">
<div class="cols">
${p.toc.length > 1 ? `<details class="toc" open><summary>${t.toc}</summary><nav aria-label="${t.toc}"><ol>${p.toc.map((h) => `<li class="l${h.depth}"><a href="#${encodeURIComponent(h.id)}">${esc(h.text)}</a></li>`).join('')}</ol></nav></details>` : ''}
<div class="body">
${p.html}
${p.sources.length ? `<section class="sources"><h2>${t.sources}</h2><ol>${p.sources.map((s) => `<li dir="auto"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></li>`).join('')}</ol></section>` : ''}
<ul class="tags" aria-label="${t.tags}">${p.tags.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
${ctaBox(lang, p.cta, p.path)}
</div></div>
</article>
${more.length ? `<section class="more"><h2>${t.related}</h2><ul class="cards">${more.map((q) => card(q, ctx, false, 'h3')).join('\n')}</ul></section>` : ''}`,
  })
}

export function notFoundPage(ctx) {
  const half = (lang) => { const t = T[lang]; return `<section lang="${lang}" dir="${t.dir}"><h${lang === 'ar' ? 1 : 2}>${t.nfTitle}</h${lang === 'ar' ? 1 : 2}><p>${t.nfSub}</p><a class="btn ${lang === 'ar' ? 'brand' : 'line'}" href="${postPath(lang)}">${t.all}</a></section>` }
  return layout(ctx, { lang: 'ar', path: '/blog', title: `${T.ar.nfTitle} | ${T.ar.title}`, description: T.ar.nfSub, noindex: true, waText: T.ar.waText(T.ar.title), body: `<div class="nf">${half('ar')}${half('en')}</div>` })
}

export function rss({ site, categories }, lang, posts) {
  const t = T[lang]
  const when = (d) => new Date(stamp(d)).toUTCString()
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
<title>${esc(t.title)}</title><link>${site}${postPath(lang)}</link><description>${esc(t.sub)}</description><language>${lang}</language>
<atom:link href="${site}${postPath(lang)}/rss.xml" rel="self" type="application/rss+xml"/>
${posts.slice(0, 30).map((p) => `<item><title>${esc(p.title)}</title><link>${site}${p.path}</link><guid>${site}${p.path}</guid><pubDate>${when(p.date)}</pubDate><dc:creator>${esc(p.author)}</dc:creator><category>${esc(categories[p.category][lang].name)}</category><description>${esc(p.description)}</description></item>`).join('\n')}
</channel></rss>
`
}

/** Published pages only, each with its language versions. Drafts never appear, even in a drafts build. */
export function sitemap({ site, posts, categories }) {
  const live = posts.filter((p) => !p.draft)
  const newest = (list) => list.map((p) => p.updated).sort().at(-1)
  const groups = [   // one entry per page, with the same page in both languages
    (l) => [postPath(l), live.filter((p) => p.lang === l)],
    ...Object.keys(categories).map((c) => (l) => [catPath(l, c), live.filter((p) => p.lang === l && p.category === c)]),
    ...[...new Set(live.map((p) => p.slug))].map((s) => (l) => [postPath(l, s), live.filter((p) => p.lang === l && p.slug === s)]),
  ]
  const urls = groups.flatMap((g) => {
    const pages = ['ar', 'en'].map((l) => [l, ...g(l)]).filter(([, , list]) => list.length)
    return pages.map(([, path, list]) => `<url><loc>${site}${path}</loc><lastmod>${newest(list)}</lastmod>${pages.map(([l, p]) => `<xhtml:link rel="alternate" hreflang="${l}" href="${site}${p}"/>`).join('')}</url>`)
  })
  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
${urls.join('\n')}
</urlset>
`
}
