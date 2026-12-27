import type { ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { LogoMark, type Biz } from '../src/components/ui'
import arJson from '../src/i18n/ar.json'
import enJson from '../src/i18n/en.json'
import { formatKWD } from '../src/money'
import { BLOG, BLOG_LIVE, pathOf, SALONS, SHOPS, SITE, SLUGS, type Lang, type Slug } from './config'
import { HOME, PAGES, UI, type Page, type Section } from './content'
import { live } from './ssi'

const asset = (f: string) => `/_q/${f}`   // public files are served under the app's build base
const TRIAL = live('trial', '30')
const FROM = live('from', '—')
const say = (s: string) => s.replaceAll('{from}', FROM).replaceAll('{trial}', TRIAL).replaceAll('{{n}}', TRIAL)
type Tr = (key: string) => string
const translate = (lang: Lang): Tr => (key) => {
  const v = key.split('.').reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], lang === 'ar' ? arJson : enJson)
  if (typeof v !== 'string') throw new Error(`missing text ${lang}:${key}`)
  return say(v)
}
const Icon = ({ name }: { name: string }) => <svg className="icon" aria-hidden="true"><use href={`#i-${name}`} /></svg>
/** Live HTML (not text): the directive must not sit inside an element React escapes, so it goes in raw. */
const Live = ({ part, fallback = '' }: { part: Parameters<typeof live>[0]; fallback?: string }) => <div style={{ display: 'contents' }} dangerouslySetInnerHTML={{ __html: live(part, fallback) }} />

function Header({ lang, slug, t }: { lang: Lang; slug: Slug | ''; t: Tr }) {
  const ui = UI[lang], home = pathOf(lang), other: Lang = lang === 'ar' ? 'en' : 'ar'
  const at = (id: string) => (slug ? `${home}#${id}` : `#${id}`)
  return <header className="sh"><div className="wrap">
    <a className="logo" href={home}><LogoMark biz="kids" /><div><b>{t('app.name')}</b><span>{t('site.tag')}</span></div></a>
    <nav>
      <a href={at('feat')} className="hide">{t('site.features')}</a>
      <a href={at('price')} className="hide">{t('site.prices')}</a>
      {BLOG_LIVE && <a href={BLOG[lang]} className="hide">{ui.blog}</a>}
      <a className="btn sm ghost" href={pathOf(other, slug)} hrefLang={other} lang={other} data-lang={other} aria-label={ui.other}>{ui.otherShort}</a>
      <a href="/login">{t('site.login')}</a>
      <a className="btn brand sm" href="#signup">{t('site.cta')}</a>
    </nav>
  </div></header>
}

function Footer({ lang, slug, t }: { lang: Lang; slug: Slug | ''; t: Tr }) {
  const ui = UI[lang], other: Lang = lang === 'ar' ? 'en' : 'ar'
  return <footer className="sf"><div className="wrap">
    <nav className="links" aria-label={ui.solutions}>
      <a href={pathOf(lang)}>{ui.home}</a>
      {SLUGS.map((s) => <a key={s} href={pathOf(lang, s)}>{PAGES[s][lang].name}</a>)}
      {BLOG_LIVE && <a href={BLOG[lang]}>{ui.blog}</a>}
      <a href="/privacy">{ui.privacy}</a><a href="/delete-account">{ui.del}</a>
      <a href={pathOf(other, slug)} hrefLang={other} lang={other} data-lang={other}>{ui.other}</a>
    </nav>
    <div className="row sb"><span>© {new Date().getFullYear()} {t('app.name')}</span><div><Live part="contact-line" /></div><a href="/login">{t('site.login')}</a></div>
  </div></footer>
}

function Faq({ items }: { items: [string, string][] }) {
  return <div className="faq">{items.map(([q, a]) => <details key={q}><summary>{q}</summary><div className="small muted">{say(a)}</div></details>)}</div>
}

function Mock({ title, big, rows, lang, label }: { title: string; big: string; rows: [string, string][]; lang: Lang; label: string }) {
  return <div className="mock" role="img" aria-label={label}>
    <div className="row sb"><b>{title}</b><span className="pill good">{UI[lang].example}</span></div>
    <div className="big">{big}</div>
    {rows.map(([k, v]) => <div className="mrow" key={k}><span>{k}</span><b><bdi dir={/^[-\d.%]+$/.test(v) ? 'ltr' : 'auto'}>{v}</bdi></b></div>)}
  </div>
}

function Signup({ lang, t, biz, faq }: { lang: Lang; t: Tr; biz: Page['biz']; faq: [string, string][] }) {
  const err = (code: string) => t(`errors.${code}`)
  return <section className="sec" id="signup"><div className="grid g2">
    <div>
      <h2 className="t start">{t('site.contactTitle')}</h2>
      <p className="muted">{t('site.contactSub')}</p>
      <Live part="contact" />
      <h2 className="faqt">{UI[lang].faq}</h2>
      <Faq items={faq} />
    </div>
    <div className="card">
      <div id="sent" className="grid" hidden role="status"><div className="tick">✓</div><h2>{t('site.sentTitle')}</h2><p className="muted">{t('site.sentSub')}</p></div>
      <form className="grid" id="lead" method="post" action="/api/v1/public/leads"
        data-phone_invalid={err('phone_invalid')} data-throttled={err('throttled')} data-network={err('network')} data-unknown={err('unknown')}>
        <label className="field">{t('site.salon')}<input className="input" name="salon_name" maxLength={120} autoComplete="organization" required /></label>
        <label className="field">{t('site.you')}<input className="input" name="contact_name" maxLength={120} autoComplete="name" required /></label>
        <div className="two">
          <label className="field">{t('site.mobile')}<input className="input" name="phone" type="tel" dir="ltr" maxLength={20} autoComplete="tel" placeholder="5xxxxxxx" required /></label>
          <label className="field">{t('auth.email')}<input className="input" name="email" type="email" dir="ltr" autoComplete="email" /></label>
        </div>
        <div className="two">
          <label className="field">{t('site.type')}<select className="input" name="business_type" defaultValue={biz} required><option value="">{t('site.pickType')}</option>
            
            {(['retail', 'kids', 'men', 'women'] as const).map((b) => <option key={b} value={b}>{t(`site.types.${b}`)}</option>)}</select></label>
          <label className="field">{t('org.branches')}<input className="input" name="branches" type="number" min={1} max={99} defaultValue={1} /></label>
        </div>
        <div className="two">
          <label className="field">{t('site.city')}<input className="input" name="city" maxLength={60} /></label>
          <label className="field">{t('platform.plan')}<select className="input" name="plan_code" dangerouslySetInnerHTML={{ __html: `<option value="">${t('site.notSure')}</option>${live('plan-options')}` }} /></label>
        </div>
        <label className="field">{t('site.message')}<textarea className="input" name="message" rows={3} maxLength={2000} /></label>
        <input type="text" name="website" className="hp" tabIndex={-1} autoComplete="off" aria-hidden="true" />
        <div className="notice bad" id="lead-error" role="alert" hidden />
        <button className="btn brand lg">{t('site.send')}</button>
        <div className="cap muted">{t('site.privacy')} <a href="/privacy">{UI[lang].privacy}</a></div>
      </form>
    </div>
  </div></section>
}

function Calc({ lang, t }: { lang: Lang; t: Tr }) {
  const field = (id: string, v: string, label: string, help?: string) => <label className="field">{label}
    <input className="input" dir="ltr" inputMode="decimal" id={id} defaultValue={v} autoComplete="off" />{help && <small className="muted">{help}</small>}</label>
  const out = (id: string, label: string, v: string, tone = '') => <div><div className="small muted">{label}</div><output className={`money sum ${tone}`} id={id}>{v}</output></div>
  return <div className="card calc" id="calc-box" data-unit={lang === 'ar' ? 'د.ك' : 'KWD'}>
    <div className="cols">{field('c-shows', '5', t('calc.noShows'))}{field('c-ticket', '6', t('calc.ticket'))}{field('c-rate', '30', t('calc.rate'), t('calc.rateHelp'))}</div>
    <div className="cols">{out('c-lost', t('calc.lost'), formatKWD('129.900', lang), 'lost')}{out('c-back', t('calc.back'), formatKWD('38.970', lang), 'back')}
      <div><div className="small muted">{t('calc.plan')}</div><div className="money sum">{FROM}</div></div></div>
    <div className="cap muted">{t('calc.note')}</div>
  </div>
}

const FEATS = ['cart', 'box', 'calendar', 'award', 'percent', 'store', 'whatsapp', 'chart']
const BIZ: [Slug, 'kids' | 'men' | 'women'][] = [['kids-salon-pos', 'kids'], ['barber-pos', 'men'], ['ladies-salon-pos', 'women']]
const homeFaq = (lang: Lang, t: Tr): [string, string][] => [...HOME[lang].faq, ...[0, 1, 2, 3].map((i): [string, string] => [t(`site.q${i}`), t(`site.a${i}`)])]

function Home({ lang, t }: { lang: Lang; t: Tr }) {
  const ui = UI[lang]
  return <>
    <section className="hero">
      <div>
        <span className="eyebrow">{t('site.eyebrow')}</span>
        <h1>{live('headline', t('site.headline'))}</h1>
        <p>{live('sub', t('site.sub'))}</p>
        <div className="row cta"><a className="btn brand lg" href="#signup">{t('site.cta')}</a><a className="btn lg" href="#price">{t('site.seePrices')}</a></div>
      </div>
      <Mock lang={lang} label={t('site.mockLabel')} title={t('site.mockTitle')} big={formatKWD('214.500', lang)}
        rows={[['mockB1', '96.000'], ['mockB2', '71.500'], ['mockB3', '47.000']].map(([k, v]) => [t(`site.${k}`), formatKWD(v, lang)])} />
    </section>
    <section className="sec" id="feat">
      <h2 className="t">{t('site.featTitle')}</h2><p className="st">{t('site.featSub')}</p>
      <div className="feats n4">{FEATS.map((f, i) => <div className="feat" key={f}><div className="fi"><Icon name={f} /></div><h3>{t(`site.f${i}.t`)}</h3><div className="small muted">{t(`site.f${i}.d`)}</div></div>)}</div>
    </section>
    <section className="sec" id="solutions">
      <h2 className="t">{t('site.bizTitle')}</h2><p className="st">{ui.solutionsSub}</p>
      <h3 className="grp">{ui.shops}</h3>
      <div className="bizcards n4">{SHOPS.map((s) => <a className="bizcard b-retail" key={s} href={pathOf(lang, s)}>
        <h3>{PAGES[s][lang].name}</h3><div className="small">{PAGES[s][lang].teaser}</div><span className="small go">{ui.more}</span></a>)}</div>
      <h3 className="grp">{ui.salons}</h3>
      <div className="bizcards">{BIZ.map(([s, b]) => <a className={`bizcard b-${b}`} key={s} href={pathOf(lang, s)}>
        <h3>{PAGES[s][lang].name}</h3><div className="small">{t(`site.biz.${b}`)}</div><span className="small go">{ui.more}</span></a>)}</div>
      <Related lang={lang} slugs={['salon-booking', 'salon-commissions']} />
    </section>
    <section className="sec" id="price">
      <h2 className="t">{t('site.priceTitle')}</h2><p className="st">{t('site.priceSub')}</p>
      <Live part="prices" fallback={ui.pricesDown} />
    </section>
    <section className="sec" id="calc"><h2 className="t">{t('calc.title')}</h2><p className="st">{t('calc.sub')}</p><Calc lang={lang} t={t} /></section>
    <Signup lang={lang} t={t} biz="" faq={homeFaq(lang, t)} />
  </>
}

const Related = ({ lang, slugs }: { lang: Lang; slugs: readonly Slug[] }) => <div className="rel">{slugs.map((s) =>
  <a className="feat" key={s} href={pathOf(lang, s)}><h3>{PAGES[s][lang].name}</h3><div className="small muted">{PAGES[s][lang].teaser}</div></a>)}</div>

function Block({ s }: { s: Section }) {
  return <section className="sec lp"><h2 className="t start">{s.h}</h2>{s.p && <p className="lead">{s.p}</p>}
    {s.steps && <ol className="steps">{s.steps.map((x) => <li key={x}><span>{x}</span></li>)}</ol>}
    {s.table && <><div className="tw"><table className="ex"><thead><tr>{s.table.head.map((h) => <th scope="col" key={h}>{h}</th>)}</tr></thead>
      <tbody>{s.table.rows.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{i ? <bdi dir="ltr">{c}</bdi> : c}</td>)}</tr>)}</tbody></table></div>{s.table.note && <div className="cap muted">{s.table.note}</div>}</>}
    {s.cards && <div className={`feats n${s.cards.length}`}>{s.cards.map((c) => <div className="feat" key={c.t}><div className="fi"><Icon name={c.icon} /></div><h3>{c.t}</h3><div className="small muted">{c.d}</div></div>)}</div>}
  </section>
}

function Landing({ lang, slug, page, t }: { lang: Lang; slug: Slug; page: Page; t: Tr }) {
  const ui = UI[lang]
  return <>
    <nav className="crumbs small" aria-label={ui.home}><a href={pathOf(lang)}>{ui.home}</a><span aria-hidden="true">/</span><span>{page.name}</span></nav>
    <section className="hero">
      <div><h1>{page.h1}</h1><p>{page.sub}</p>
        <div className="row cta"><a className="btn brand lg" href="#signup">{t('site.cta')}</a><a className="btn lg" href={`${pathOf(lang)}#price`}>{t('site.seePrices')}</a></div>
        <div className="small muted from">{say(ui.from)}</div></div>
      <Mock lang={lang} label={`${ui.example}: ${page.mock.title}`} {...page.mock} />
    </section>
    {page.sections.map((s) => <Block key={s.h} s={s} />)}
    <Signup lang={lang} t={t} biz={page.biz} faq={page.faq} />
    <section className="sec lp"><h2 className="t start">{ui.related}</h2><Related lang={lang} slugs={((SHOPS as readonly Slug[]).includes(slug) ? SHOPS : SALONS).filter((s) => s !== slug)} /></section>
  </>
}

/* ---------- structured data ---------- */
const OFFERS = '@@offers@@'
const faqLd = (items: [string, string][]) => ({ '@type': 'FAQPage', mainEntity: items.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: say(a) } })) })
function jsonLd(lang: Lang, slug: Slug | '', faq: [string, string][], description: string) {
  const url = SITE + pathOf(lang, slug)
  const graph: object[] = [
    { '@type': 'Organization', '@id': `${SITE}/#organization`, name: 'Qassa', alternateName: ['قصّة', 'Qassa POS', 'قصّة POS'], url: `${SITE}/`, logo: `${SITE}${asset('brand/icon-512.png')}`, areaServed: { '@type': 'Country', name: 'Kuwait' } },
    { '@type': 'SoftwareApplication', '@id': `${SITE}/#software`, name: 'Qassa POS', alternateName: 'قصّة POS', applicationCategory: 'BusinessApplication', operatingSystem: 'Web, Android',
      description: HOME[lang].description, url: SITE + pathOf(lang), inLanguage: ['ar', 'en'], publisher: { '@id': `${SITE}/#organization` }, offers: OFFERS },
    { '@type': 'WebPage', '@id': url, url, name: slug ? PAGES[slug][lang].title : HOME[lang].title, description, inLanguage: lang, about: { '@id': `${SITE}/#software` } },
    faqLd(faq),
  ]
  if (slug) graph.push({ '@type': 'BreadcrumbList', itemListElement: [{ '@type': 'ListItem', position: 1, name: UI[lang].home, item: SITE + pathOf(lang) }, { '@type': 'ListItem', position: 2, name: PAGES[slug][lang].name, item: url }] })
  return JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replaceAll('<', '\\u003c').replace(`,"offers":"${OFFERS}"`, live('offers'))
}

/* ---------- the document ---------- */
export type Assets = { css: string; js: string; sprite: string }
const FONT = { ar: 'alexandria-arabic.woff2', en: 'alexandria-latin.woff2' }

function doc(a: Assets, o: { lang: Lang; biz: Biz; title: string; head: ReactNode; ld?: string; body: ReactNode }) {
  const body = renderToStaticMarkup(o.body)
  const names = new Set([...body.matchAll(/#i-([a-z-]+)/g)].map((m) => m[1]).concat('check', 'whatsapp'))   // the last two are used by the live pieces
  const symbols = [...names].map((n) => {
    const m = new RegExp(`<symbol id="i-${n}"[\\s\\S]*?</symbol>`).exec(a.sprite)
    if (!m) throw new Error(`no icon ${n}`)
    return m[0]
  }).join('')
  const head = renderToStaticMarkup(<>
    <meta charSet="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1" /><title>{o.title}</title>{o.head}
    <meta name="theme-color" content="#0CD273" />
    <link rel="icon" href={asset('brand/icon.svg')} type="image/svg+xml" /><link rel="icon" href={asset('brand/icon-192.png')} sizes="192x192" type="image/png" /><link rel="apple-touch-icon" href={asset('brand/icon-192.png')} />
    <link rel="preload" href={asset(`fonts/${FONT[o.lang]}`)} as="font" type="font/woff2" crossOrigin="anonymous" />
  </>)
  return `<!doctype html>\n<html lang="${o.lang}" dir="${o.lang === 'ar' ? 'rtl' : 'ltr'}"${o.biz ? ` data-biz="${o.biz}"` : ''}><head>${head}<style>${a.css}</style>${o.ld ? `<script type="application/ld+json">${o.ld}</script>` : ''}</head>`
    + `<body><svg xmlns="http://www.w3.org/2000/svg" style="display:none">${symbols}</svg>${body}<script>${a.js}</script></body></html>\n`
}

export function page(a: Assets, lang: Lang, slug: Slug | ''): string {
  const t = translate(lang), p = slug ? PAGES[slug][lang] : null
  const { title, description } = p ?? HOME[lang]
  const url = SITE + pathOf(lang, slug), image = `${SITE}${asset(`brand/og-${lang}.png`)}`
  const head = <>
    <meta name="description" content={description} /><link rel="canonical" href={url} />
    <link rel="alternate" hrefLang="ar" href={SITE + pathOf('ar', slug)} /><link rel="alternate" hrefLang="en" href={SITE + pathOf('en', slug)} /><link rel="alternate" hrefLang="x-default" href={SITE + pathOf('ar', slug)} />
    <meta property="og:type" content="website" /><meta property="og:site_name" content={t('app.name')} /><meta property="og:title" content={title} /><meta property="og:description" content={description} /><meta property="og:url" content={url} />
    <meta property="og:image" content={image} /><meta property="og:image:width" content="1200" /><meta property="og:image:height" content="630" /><meta property="og:image:alt" content={HOME[lang].title} />
    <meta property="og:locale" content={lang === 'ar' ? 'ar_KW' : 'en_US'} /><meta property="og:locale:alternate" content={lang === 'ar' ? 'en_US' : 'ar_KW'} /><meta name="twitter:card" content="summary_large_image" />
  </>
  return doc(a, { lang, biz: p?.biz ?? '', title, head, ld: jsonLd(lang, slug, p?.faq ?? homeFaq(lang, t), description),
    body: <div className="site"><a className="skip" href="#main">{UI[lang].skip}</a><Header lang={lang} slug={slug} t={t} />
      <main className="wrap" id="main">{p && slug ? <Landing lang={lang} slug={slug} page={p} t={t} /> : <Home lang={lang} t={t} />}</main>
      <Footer lang={lang} slug={slug} t={t} /></div> })
}

export function notFound(a: Assets): string {
  const t = translate('ar')
  return doc(a, { lang: 'ar', biz: '', title: `${UI.ar.nfTitle} | ${t('app.name')}`, head: <meta name="robots" content="noindex" />,
    body: <div className="site"><Header lang="ar" slug="" t={t} /><main className="wrap nf">
      <h1>{UI.ar.nfTitle}</h1><p className="muted">{UI.ar.nfSub}</p><a className="btn brand" href="/">{UI.ar.home}</a>
      <div lang="en" dir="ltr"><h2>{UI.en.nfTitle}</h2><p className="muted">{UI.en.nfSub}</p><a className="btn" href="/en">{UI.en.home}</a></div></main></div> }).replaceAll('href="#', 'href="/#')
    .replaceAll('<use href="/#', '<use href="#')
}

/* ---------- robots, sitemaps, llms.txt ---------- */
export function textFiles(): Record<string, string> {
  const all: (Slug | '')[] = ['', ...SLUGS]
  const alt = (s: Slug | '') => (['ar', 'en'] as const).map((l) => `<xhtml:link rel="alternate" hreflang="${l}" href="${SITE}${pathOf(l, s)}"/>`).join('') + `<xhtml:link rel="alternate" hreflang="x-default" href="${SITE}${pathOf('ar', s)}"/>`
  const urls = all.flatMap((s) => (['ar', 'en'] as const).map((l) => `<url><loc>${SITE}${pathOf(l, s)}</loc>${alt(s)}</url>`)).concat(['/privacy', '/delete-account'].map((p) => `<url><loc>${SITE}${p}</loc></url>`))
  const list = (l: Lang) => SLUGS.map((s) => `- [${PAGES[s][l].name}](${SITE}${pathOf(l, s)}): ${PAGES[s][l].description}`).join('\n')
  const maps = ['sitemap-pages.xml', ...(BLOG_LIVE ? ['sitemap-blog.xml'] : [])]
  return {
    'robots.txt': `# Cloudflare may add its own block above this one (AI crawler settings): see docs/website/SEO.md\nUser-agent: *\nDisallow: /api/\nDisallow: /admin/\n\nSitemap: ${SITE}/sitemap.xml\n`,
    'sitemap.xml': `<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${maps.map((m) => `<sitemap><loc>${SITE}/${m}</loc></sitemap>`).join('\n')}\n</sitemapindex>\n`,
    'sitemap-pages.xml': `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n${urls.join('\n')}\n</urlset>\n`,
    'llms.txt': `# Qassa POS (قصّة POS)\n\n> ${HOME.en.description}\n\n${HOME.ar.description}\n\n## Plans (current prices)\n\n${live('plans-text', `See ${SITE}/en#price`)}\n\nThe first ${TRIAL} days are free. Accounts are opened by the Qassa team after a request on the site; there is no self sign-up.\n\n## Pages in English\n\n- [Home and pricing](${SITE}/en)\n${list('en')}\n\n## الصفحات بالعربية\n\n- [الرئيسية والأسعار](${SITE}/)\n${list('ar')}\n${BLOG_LIVE ? `\n## Blog\n\n- [Blog in English](${SITE}/blog/en)\n- [المدونة بالعربية](${SITE}/blog)\n` : ''}\n## Policies\n\n- [Privacy policy](${SITE}/privacy)\n`,
  }
}
