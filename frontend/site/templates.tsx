import type { CSSProperties, ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import arJson from '../src/i18n/ar.json'
import enJson from '../src/i18n/en.json'
import { formatKWD } from '../src/money'
import { ANALYTICS, BRAND, type Release } from './brand'
import pixel from './meta-pixel.html?raw'
import { BLOG, BLOG_LIVE, b, pathOf, SHOPS, SALONS as SALON_SLUGS, SITE, SLUGS, type L, type Lang, type Slug } from './config'
import { HOME } from './content/home'
import { COMPANY, HOME_FAQ } from './content/pages'
import { PAGES as SALONS, type Page, type Section } from './content/salons'
import type { Block, Item, Shot, SitePage } from './content/types'
import { FORM, INDUSTRIES, METHODS, SHOTS, UI } from './content/ui'
import { CARDS, STAGE, TOUR, TRADES, type Chapter, type Pose } from './content/tour'
import { LOGO } from './logo'
import { card, isSalon, isSoon, meta, noindex, SITE_PAGES } from './pages'
import { live } from './ssi'

export type Assets = { css: string; js: string; sprite: string; files: Record<string, { url: string; w?: number; h?: number }> }
let files: Assets['files'] = {}
const file = (k: string) => { const f = files[k]; if (!f) throw new Error(`no asset ${k}`); return f }

const TRIAL = live('trial', '30'), FROM = live('from', '—')
const say = (s: string) => s.replaceAll('{from}', FROM).replaceAll('{trial}', TRIAL)
type P = { lang: Lang }
const Icon = ({ name }: { name: string }) => <svg className="icon" aria-hidden="true"><use href={`#i-${name}`} /></svg>
/** Live HTML (not text): the directive must not sit inside an element React escapes, so it goes in raw. */
const Live = ({ part, fallback = '' }: { part: Parameters<typeof live>[0]; fallback?: string }) => <div className="live" dangerouslySetInnerHTML={{ __html: live(part, fallback) }} />
const Logo = () => <svg className="logo" viewBox={LOGO.box} role="img" aria-label={BRAND.NAME}><g className="bars" transform={LOGO.turn}>{LOGO.bars.map((r) => <rect key={r.y} {...r} />)}</g><path className="kuw" d={LOGO.kuw} /><path className="one" d={LOGO.one} /></svg>
const Soon = ({ r, lang }: { r?: Release } & P) => (isSoon(r) ? <>{' '}<span className="soon">{UI.soon[lang]}</span></> : null)
const demoPath = (lang: Lang, q: Record<string, string | undefined> = {}) => {
  const s = new URLSearchParams(Object.entries(q).filter((x): x is [string, string] => !!x[1])).toString()
  return pathOf(lang, 'demo') + (s && `?${s}`)
}

function Img({ shot, lang, eager, sizes }: { shot: Shot; eager?: boolean; sizes?: string } & P) {
  const phone = shot.startsWith('mobile'), at = (w: number) => file(`shots/${shot}-${lang}-${w}.webp`), big = at(phone ? 390 : 1440)
  return <img src={(phone ? big : at(720)).url} srcSet={phone ? undefined : `${at(720).url} 720w, ${big.url} 1440w`} sizes={phone ? undefined : sizes ?? '(min-width: 1100px) 680px, 94vw'}
    width={big.w} height={big.h} alt={SHOTS[shot][lang]} loading={eager ? 'eager' : 'lazy'} decoding="async" fetchPriority={eager ? 'high' : undefined} />
}
const Figure = ({ shot, lang, eager, sizes }: { shot: Shot; eager?: boolean; sizes?: string } & P) => <figure className={shot.startsWith('mobile') ? 'shot phone' : 'shot'}>
  <div className="frame"><Img shot={shot} lang={lang} eager={eager} sizes={sizes} /></div><figcaption>{(shot.startsWith('retail') && isSoon('retail') ? UI.preview : UI.sample)[lang]}</figcaption></figure>

/* ---------- header and footer ---------- */
const MENU = {
  products: [[UI.sell, ['products/pos', 'salon-booking']], [UI.manage, ['products/inventory', 'products/accounting', 'products/stock']], [UI.grow, ['products/loyalty']], [UI.monitor, ['products/analytics', 'products/business']]],
  solutions: [[UI.shops, ['solutions/retail', 'solutions/supermarkets', 'solutions/wholesale']], [UI.salons, ['solutions/salons', 'barber-pos', 'salon-booking']], [UI.every, ['solutions/multi-branch']]],
  resources: [[UI.support, ['support', 'faq', 'contact']], [UI.explore, ['features', 'hardware', 'integrations']]],
  company: [[UI.company, ['about', 'security', 'contact']]],
} satisfies Record<string, [L, string[]][]>

function MenuLink({ path, here, lang }: { path: string; here: string } & P) {
  const c = card(path)
  return <a href={pathOf(lang, path)} aria-current={path === here ? 'page' : undefined}><b>{c.name[lang]}<Soon r={c.soon} lang={lang} /></b><span>{c.teaser[lang]}</span></a>
}
function Mega({ id, here, lang }: { id: keyof typeof MENU; here: string } & P) {
  const all = id === 'products' ? UI.allProducts : id === 'solutions' ? UI.allSolutions : null
  return <details className={`mm mm-${id}`} name="menu"><summary>{UI[id][lang]}<Icon name="chevron-down" /></summary>
    <div className="panel"><div className="cols">{MENU[id].map(([h, list]) => <div key={h.en}><p>{h[lang]}</p>{list.map((p) => <MenuLink key={p} path={p} here={here} lang={lang} />)}
      {id === 'resources' && h === UI.support && BLOG_LIVE && <a href={BLOG[lang]}><b>{UI.blog[lang]}</b><span>{b('أدلة عملية لأصحاب الأعمال', 'Practical guides for owners')[lang]}</span></a>}</div>)}</div>
      {all && <a className="all" href={pathOf(lang, id)}>{all[lang]}</a>}</div></details>
}
const LangLink = ({ path, lang, cls }: { path: string; cls?: string } & P) => { const o: Lang = lang === 'ar' ? 'en' : 'ar'
  return <a className={cls} href={pathOf(o, path)} hrefLang={o} lang={o} data-lang={o} data-track="language_changed">{UI.other[lang]}</a> }

function Header({ path, lang }: { path: string } & P) {
  return <header className="top"><div className="wrap bar">
    <a className="brand" href={pathOf(lang)} aria-label={`${BRAND.NAME}: ${UI.home[lang]}`}><Logo /></a>
    <a className="btn primary sm onlym" href={demoPath(lang)} data-track="click_book_demo">{UI.demo[lang]}</a>
    <button type="button" className="burger" id="burger" aria-expanded="false" aria-controls="nav"><span className="vh">{UI.menu[lang]}</span><Icon name="menu" /></button>
    <div id="nav"><nav aria-label={UI.main[lang]}>
      <Mega id="products" here={path} lang={lang} /><Mega id="solutions" here={path} lang={lang} />
      <a className="flat" href={pathOf(lang, 'pricing')} aria-current={path === 'pricing' ? 'page' : undefined}>{UI.pricing[lang]}</a>
      <Mega id="resources" here={path} lang={lang} /><Mega id="company" here={path} lang={lang} /></nav>
      <div className="acts"><LangLink path={path} lang={lang} cls="flat" /><a className="flat" href="/login" data-track="click_login">{UI.login[lang]}</a>
        <a className="btn line sm" href={demoPath(lang)} data-track="click_book_demo">{UI.demo[lang]}</a><a className="btn primary sm" href={pathOf(lang, 'pricing')} data-track="click_get_started">{UI.start[lang]}</a></div></div>
  </div></header>
}

function Footer({ path, lang }: { path: string } & P) {
  const col = (h: L, list: string[], extra?: ReactNode) => <div><h2>{h[lang]}</h2><ul>{list.map((p) => <li key={p}><a href={pathOf(lang, p)}>{card(p).name[lang]}</a></li>)}{extra}</ul></div>
  return <footer className="foot"><div className="wrap">
    <div className="cols"><div className="who"><a className="brand" href={pathOf(lang)} aria-label={`${BRAND.NAME}: ${UI.home[lang]}`}><Logo /></a><p>{lang === 'ar' ? BRAND.TAGLINE_AR : BRAND.TAGLINE}</p><Live part="contact-line" />
      {BRAND.SOCIAL_LINKS.length > 0 && <ul className="social">{BRAND.SOCIAL_LINKS.map((s) => <li key={s.url}><a href={s.url} rel="noopener">{s.name}</a></li>)}</ul>}</div>
      {col(UI.products, ['products/pos', 'products/inventory', 'products/accounting', 'products/loyalty', 'products/analytics', 'products/business', 'products/stock', 'features'])}
      {col(UI.solutions, ['solutions/salons', ...SLUGS, 'solutions/multi-branch', 'solutions/retail', 'solutions/supermarkets', 'solutions/wholesale'])}
      {col(UI.company, ['about', 'security', 'pricing', 'contact', 'demo'], BLOG_LIVE && <li><a href={BLOG[lang]}>{UI.blog[lang]}</a></li>)}
      {col(UI.support, ['support', 'faq', 'hardware', 'integrations'], <li><a href="/login" data-track="click_login">{UI.login[lang]}</a></li>)}
      {col(UI.legal, ['terms', 'trial-terms'], <><li><a href="/privacy">{UI.privacy[lang]}</a></li><li><a href="/delete-account">{UI.del[lang]}</a></li></>)}</div>
    <div className="end"><span>© {new Date().getFullYear()} {BRAND.NAME}. {UI.rights[lang]}.</span><span>{UI.former[lang]}</span><LangLink path={path} lang={lang} /></div>
  </div></footer>
}

/* ---------- request form ---------- */
function Form({ lang, industry, product }: { industry?: string; product?: string } & P) {
  const err = (id: string) => <small className="err" id={`${id}-e`} hidden />
  const label = (t: L, opt = false) => <span>{t[lang]}{opt && <i> ({FORM.optional[lang]})</i>}</span>
  const pick = (name: string, t: L, list: [string, L][], first?: L, value = '') => <label className="field">{label(t)}
    <select name={name} id={`f-${name}`} defaultValue={value} aria-describedby={`f-${name}-e`}>{first && <option value="">{first[lang]}</option>}{list.map(([v, x]) => <option key={v} value={v}>{x[lang]}</option>)}</select>{err(`f-${name}`)}</label>
  const salon = industry === 'salon' || !industry
  if (!BRAND.DEMO_BOOKING_ENABLED) return <div className="formbox"><h2>{UI.sales[lang]}</h2><Live part="contact" /></div>
  return <div className="formbox" id="signup">
    <div id="sent" hidden role="status" tabIndex={-1}><span className="tick"><Icon name="check" /></span><h2>{FORM.sentT[lang]}</h2><p>{FORM.sentD[lang]}</p></div>
    <form id="lead" method="post" action="/api/v1/public/leads" data-required={FORM.required[lang]} data-phone_invalid={FORM.badPhone[lang]} data-email={FORM.badEmail[lang]} data-needemail={FORM.needEmail[lang]} data-branches={FORM.badBranches[lang]}
      data-throttled={FORM.throttled[lang]} data-network={FORM.network[lang]} data-unknown={FORM.unknown[lang]} data-sending={FORM.sending[lang]}>
      <h2>{FORM.title[lang]}</h2><p className="muted">{FORM.sub[lang]}</p>
      <div className="two">
        <label className="field">{label(FORM.name)}<input name="contact_name" id="f-contact_name" maxLength={120} autoComplete="name" required aria-describedby="f-contact_name-e" />{err('f-contact_name')}</label>
        <label className="field">{label(FORM.company)}<input name="salon_name" id="f-salon_name" maxLength={120} autoComplete="organization" required aria-describedby="f-salon_name-e" />{err('f-salon_name')}</label>
        <label className="field">{label(FORM.phone)}<input name="phone" id="f-phone" type="tel" dir="ltr" maxLength={20} autoComplete="tel" required aria-describedby="f-phone-h f-phone-e" /><small id="f-phone-h">{FORM.phoneHelp[lang]}</small>{err('f-phone')}</label>
        <label className="field">{label(FORM.email, true)}<input name="email" id="f-email" type="email" dir="ltr" maxLength={254} autoComplete="email" aria-describedby="f-email-e" />{err('f-email')}</label>
        {pick('industry', FORM.industry, INDUSTRIES, FORM.choose, salon ? '' : industry === 'multi_branch' ? '' : industry)}
        <label className="field">{label(FORM.branches)}<input name="branches" id="f-branches" type="number" inputMode="numeric" min={1} max={999} defaultValue={1} required aria-describedby="f-branches-e" />{err('f-branches')}</label>
        {pick('contact_method', FORM.method, METHODS)}
        {pick('product', FORM.product, ['pos', 'inventory', 'accounting', 'loyalty', 'analytics', 'business', 'stock'].map((p) => [p, card(`products/${p}`).name]), FORM.allOf, product)}
        <label className="field">{label(FORM.plan, true)}<select name="plan_code" dangerouslySetInnerHTML={{ __html: `<option value="">${FORM.notSure[lang]}</option>${live('plan-options')}` }} /></label>
        <label className="field">{label(FORM.system, true)}<input name="current_system" maxLength={80} /></label>
      </div>
      <label className="field">{label(FORM.notes, true)}<textarea name="message" rows={3} maxLength={2000} /></label>
      <input type="text" name="website" className="hp" tabIndex={-1} autoComplete="off" aria-hidden="true" />
      <div className="alert" id="lead-error" role="alert" hidden />
      <button className="btn primary lg">{FORM.send[lang]}</button>
      <p className="muted fine">{FORM.consent[lang]} <a href="/privacy">{UI.privacy[lang]}</a></p>
    </form></div>
}

/* ---------- blocks ---------- */
const Head = ({ h, p, lang }: { h: L; p?: L } & P) => <div className="head"><h2>{h[lang]}</h2>{p && <p>{say(p[lang])}</p>}</div>
const Items = ({ items, lang, cls }: { items: Item[]; cls: string } & P) => <dl className={cls}>{items.map((i) => <div key={i.t.en}><dt>{i.t[lang]}<Soon r={i.needs} lang={lang} /></dt><dd>{i.d[lang]}</dd></div>)}</dl>
const Links = ({ to, lang }: { to: string[] } & P) => <ul className="links">{to.map((p) => { const c = card(p)
  return <li key={p}><a href={pathOf(lang, p)}><b>{c.name[lang]}<Soon r={c.soon} lang={lang} /></b><span>{c.teaser[lang]}</span><Icon name="chevron-right" /></a></li> })}</ul>
const Faq = ({ items, lang }: { items: [L, L][] } & P) => <div className="faq">{items.map(([q, a]) => <details key={q.en}><summary>{q[lang]}</summary><p>{say(a[lang])}</p></details>)}</div>

/** One picture per step, and a short film between two of them that client.ts loads when the section comes near. Without scripts it is a picture and a list. */
function Drawer({ x, lang }: { x: Extract<Block, { k: 'drawer' }> } & P) {
  const at = (n: string) => file(`drawer/${n}`), last = x.steps.length - 1
  const sum = (l: L, v: number, id: string) => <div><dt>{l[lang]}</dt><dd><bdi data-sum={id}>{formatKWD(v.toFixed(3), lang)}</bdi></dd></div>
  return <><Head {...x} lang={lang} /><div className="drawer" data-drawer={x.steps.map((s) => `${s.drawer},${s.safe}`).join(' ')}>
    <div className="film" role="img" aria-label={x.alt[lang]}>{x.steps.map((_, i) => { const p = at(`step${i}-${lang}.webp`)
      return <img key={i} className={i === last ? 'on' : undefined} src={p.url} width={p.w} height={p.h} alt="" loading="lazy" decoding="async" /> })}
      {x.steps.slice(1).map((s, i) => <video key={s.t.en} muted playsInline preload="none" tabIndex={-1} data-mp4={at(`film${i + 1}-${lang}.mp4`).url} data-webm={at(`film${i + 1}-${lang}.webm`).url} />)}</div>
    <div className="tell"><ol aria-live="polite">{x.steps.map((s) => <li key={s.t.en}><h3>{s.t[lang]}</h3><p>{s.d[lang]}</p></li>)}</ol>
      <dl>{sum(UI.inDrawer, x.steps[last].drawer, 'drawer')}{sum(UI.inSafe, x.steps[last].safe, 'safe')}</dl>
      <div className="go" hidden>{x.steps.map((s, i) => <button key={s.t.en} type="button" className={`btn ${i === last ? 'line' : 'primary'} lg`} data-track="drawer_step">{s.go[lang]}</button>)}</div>
      <p className="fine muted">{UI.figures[lang]}</p></div></div></>
}

function Body({ x, lang }: { x: Block } & P) {
  switch (x.k) {
    case 'rows': return <div className="split"><Head {...x} lang={lang} /><Items items={x.items} lang={lang} cls="rows" /></div>
    case 'grid': return <><Head {...x} lang={lang} /><Items items={x.items} lang={lang} cls={`facts n${x.items.length}`} /></>
    case 'steps': return <><Head {...x} lang={lang} /><ol className={`steps n${x.items.length}`}>{x.items.map(([t, d]) => <li key={t.en}><h3>{t[lang]}</h3><p>{say(d[lang])}</p></li>)}</ol></>
    case 'pairs': return <><Head {...x} lang={lang} /><div className="tw" tabIndex={0} role="region" aria-label={x.h[lang]}><table className="pairs"><thead><tr>{x.heads.map((h) => <th scope="col" key={h.en}>{h[lang]}</th>)}</tr></thead>
      <tbody>{x.items.map(([q, a]) => <tr key={q.en}><th scope="row">{q[lang]}</th><td>{a[lang]}</td></tr>)}</tbody></table></div></>
    case 'shot': return <div className={`media${x.flip ? ' flip' : ''}${x.shot.startsWith('mobile') ? ' mob' : ''}`}><div><Head {...x} lang={lang} />{x.points && <ul className="ticks">{x.points.map((p) => <li key={p.en}><Icon name="check" />{p[lang]}</li>)}</ul>}
      {x.link && <a className="more" href={pathOf(lang, x.link[1])}>{x.link[0][lang]}</a>}</div><Figure shot={x.shot} lang={lang} /></div>
    case 'table': { const money = x.head[1].en === 'Debit'
      return <div className={money ? 'split' : undefined}><Head {...x} lang={lang} /><div><div className="tw" tabIndex={0} role="region" aria-label={x.h[lang]}><table className={money ? 'ledger' : 'data stack'}><thead><tr>{x.head.map((h, i) => (h.en ? <th scope="col" key={i}>{h[lang]}</th> : <td key={i} />))}</tr></thead>
        <tbody>{x.rows.map((r) => <tr key={r[0].en}>{r.map((c, i) => (i ? <td key={i}>{money ? <bdi>{c[lang]}</bdi> : c[lang]}</td> : <th scope="row" key={i}>{c[lang]}</th>))}</tr>)}</tbody></table></div>{x.note && <p className="fine muted">{x.note[lang]}</p>}</div></div> }
    case 'links': return <div className="split"><Head {...x} lang={lang} /><Links to={x.to} lang={lang} /></div>
    case 'tiles': return <><Head {...x} lang={lang} /><ul className={`tiles n${x.to.length}`}>{x.to.map((p) => { const c = card(p), s = STAGE[p]
      return <li key={p} style={light(s)}><a href={pathOf(lang, p)}><span className="art"><Falcon pose={s.pose} sizes="260px" /></span><b>{c.name[lang]}<Soon r={c.soon} lang={lang} /></b><span>{c.teaser[lang]}</span></a></li> })}</ul></>
    case 'text': return <div className="split"><Head {...x} lang={lang} /><div className="prose">{x.paras.map((p) => <p key={p.en}>{p[lang]}</p>)}</div></div>
    case 'drawer': return <Drawer x={x} lang={lang} />
    case 'prices': return <><h2 className="vh">{x.h[lang]}</h2><Live part="signup" /><Live part="prices" fallback={UI.pricesDown[lang]} /></>
  }
}
const Sec = ({ tone, id, cls, children }: { tone?: string; id?: string; cls?: string; children: ReactNode }) => <section id={id} className={['sec', tone, cls].filter(Boolean).join(' ')}><div className="wrap">{children}</div></section>
const Crumbs = ({ path, name, parent, lang }: { path: string; name: string; parent?: string } & P) => <nav className="crumbs" aria-label={UI.crumbs[lang]}><ol><li><a href={pathOf(lang)}>{UI.home[lang]}</a></li>
  {parent && <li><a href={pathOf(lang, parent)}>{card(parent).name[lang]}</a></li>}<li><a href={pathOf(lang, path)} aria-current="page">{name}</a></li></ol></nav>

/** The last section of a page: what to do next. */
function Closing({ lang, h, p, href, soon, form, pose = 'till' }: { h: L; p: L; href: string; soon?: boolean; form?: ReactNode; pose?: Pose } & P) {
  return <section className="sec dark closing"><div className={`wrap${form ? ' withform' : ''}`}><div><h2>{h[lang]}</h2><p>{p[lang]}</p>
    <div className="cta">{!form && <a className="btn primary lg" href={href} data-track="click_book_demo">{(soon ? UI.register : UI.bookFree)[lang]}</a>}<a className="btn line lg" href={pathOf(lang, 'contact')}>{UI.sales[lang]}</a><Live part="contact" /></div></div>{form ?? <div className="bird" aria-hidden="true"><Falcon pose={pose} sizes="300px" /></div>}</div></section>
}

function Std({ path, page, lang }: { path: string; page: SitePage } & P) {
  const soon = isSoon(page.soon), stage = STAGE[path], formFirst = path === 'demo' || path === 'contact'
  const href = demoPath(lang, { product: page.product, industry: page.industry })
  const lead = <div className="lead"><h1>{page.h1[lang]}</h1><p>{say(page.sub[lang])}</p>
    {soon && page.soonText && <div className="notice"><b>{UI.soon[lang]}</b><span>{page.soonText[lang]}</span></div>}
    {!page.form && page.parent && <div className="cta"><a className="btn primary lg" href={href} data-track="click_book_demo">{(soon ? UI.register : UI.bookFree)[lang]}</a>{!soon && <a className="btn line lg" href={pathOf(lang, 'pricing')}>{UI.seePrices[lang]}</a>}</div>}</div>
  const crumbs = <Crumbs path={path} name={page.name[lang]} parent={page.parent} lang={lang} />
  return <>
    {!stage ? <section className="hero"><div className="wrap">{crumbs}{lead}</div></section>
      : <section className={`hero dark stage${page.shot ? ' withshot' : ''}${page.parent ? '' : ' low'}`} style={light(stage)}><div className="wrap">{crumbs}
        {formFirst ? <div className="formsplit"><div>{lead}{path === 'contact' ? <Live part="contact" /> : <Live part="signup" />}<Scene path={path} lang={lang} /></div><Form lang={lang} /></div>
          : <div className="duo">{lead}<Scene path={path} lang={lang} /></div>}</div></section>}
    {page.shot && <section className={`peek${page.shot.startsWith('mobile') ? ' mob' : ''}`}><div className="wrap"><Figure shot={page.shot} lang={lang} eager sizes="(min-width: 1100px) 1040px, 94vw" /></div></section>}
    {page.blocks.map((x) => <Sec key={x.h.en} tone={x.tone} id={x.id}><Body x={x} lang={lang} /></Sec>)}
    {page.faq.length > 0 && <Sec cls="qa" tone={formFirst ? 'soft' : undefined}><div className="split"><Head h={path === 'faq' ? COMPANY.faq.name : UI.faq} lang={lang} /><Faq items={page.faq} lang={lang} /></div></Sec>}
    {formFirst || page.legal ? null : <Closing lang={lang} h={page.cta?.h ?? UI.ctaH} p={page.cta?.p ?? UI.ctaP} href={href} soon={soon} pose={stage?.pose === 'till' ? 'success' : 'till'} form={page.form ? <Form lang={lang} /> : undefined} />}
  </>
}

/* ---------- the falcon ---------- */
function Falcon({ pose, eager, sizes = '(min-width: 1000px) 420px, 60vw', alt = '' }: { pose: Pose; eager?: boolean; sizes?: string; alt?: string }) {
  const at = (h: number) => file(`falcon/${pose}-${h}.webp`), small = at(480), big = pose === 'face' ? small : at(880)
  return <img className="falcon" src={small.url} srcSet={big === small ? undefined : `${small.url} ${small.w}w, ${big.url} ${big.w}w`} sizes={sizes} width={big.w} height={big.h} alt={alt}
    loading={eager ? 'eager' : 'lazy'} decoding="async" fetchPriority={eager ? 'high' : undefined} />
}
const light = (s: { accent: string; glow: string }) => ({ '--accent': s.accent, '--glow': s.glow }) as CSSProperties
/** The falcon on its lit disc, for every page but the home page. */
function Scene({ path, lang, children }: { path: string; children?: ReactNode } & P) {
  const s = STAGE[path]
  return <div className={`vis${children || s.prop ? ' withprop' : ''}`} aria-hidden={children ? undefined : true}><div className="ring" /><div className="ring two" /><div className="disc" /><div className="pose"><Falcon pose={s.pose} eager /></div>{children ?? (s.prop && <Prop k={s.prop} lang={lang} />)}</div>
}
function Prop({ k, lang }: { k: Chapter['key'] } & P) {
  const { receipt: r, scan, chart, stamps } = CARDS
  switch (k) {
    case 'pos': return <div className="prop slip"><b>{r.title[lang]}</b>{r.lines.map(([t, v]) => <p key={v}><span>{t[lang]}</span><bdi>{v}</bdi></p>)}<p className="sum"><span>{r.total[lang]}</span><bdi>{r.sum}</bdi></p><small><Icon name="check" />{r.paid[lang]}</small></div>
    case 'stock': return <div className="prop"><b>{scan.title[lang]}</b><div className="bars"><i /></div>{scan.rows.map(([t, v]) => <p key={v}><span>{t[lang]}</span><bdi>{v}</bdi></p>)}<small><Icon name="check" />{scan.ok[lang]}</small></div>
    case 'reports': return <div className="prop"><b>{chart.title[lang]}</b><div className="graph">{chart.bars.map((h, i) => <i key={i} style={{ height: `${h}%` }} />)}</div><small><Icon name="trend" />{chart.best[lang]}</small></div>
    case 'loyalty': return <div className="prop"><b>{stamps.title[lang]}</b><div className="stamps">{Array.from({ length: stamps.of }, (_, i) => <i key={i} className={i < stamps.have ? 'got' : undefined}>{i < stamps.have && <Icon name="star" />}</i>)}</div><small><Icon name="gift" />{stamps.left[lang]}</small></div>
  }
}
/** Four chapters of plain HTML, one under the other. With JavaScript and motion allowed they share one pinned stage (client.ts). */
function Tour({ lang }: P) {
  return <section className="tour" id="tour" aria-label={CARDS.label[lang]}><div className="pin">
    <div className="chapters">{TOUR.map((c, i) => { const H = i ? 'h2' : 'h1', title = c.h.map((x) => x[lang])
      return <article key={c.key} id={`tour-${c.key}`} className={`ch${i ? '' : ' on'}`} style={{ '--accent': c.accent, '--glow': c.glow } as CSSProperties}>
        <div className="wrap"><div className="say"><p className="kick">{c.tab[lang]}</p>
          {i ? <H>{title[0]} <em>{title[1]}</em></H> : <h1 dangerouslySetInnerHTML={{ __html: live('headline', `${title[0]} <em>${title[1]}</em>`) }} />}
          <p>{i ? c.p[lang] : live('sub', c.p[lang])}</p>
          <div className="cta"><a className="btn primary lg" href={demoPath(lang, { product: i ? c.to.split('/')[1] : undefined })} data-track="click_book_demo">{UI.bookFree[lang]}</a><a className="more" href={pathOf(lang, c.to)}>{c.more[lang]}</a></div></div>
          <div className="vis" aria-hidden="true"><div className="ring" /><div className="ring two" /><div className="disc" /><div className="pose"><Falcon pose={c.pose} eager={!i} /></div><Prop k={c.key} lang={lang} /></div></div></article> })}</div>
    <div className="wrap rail"><div className="track" aria-hidden="true"><i /></div>
      <nav aria-label={CARDS.nav[lang]}>{TOUR.map((c, i) => <a key={c.key} href={`#tour-${c.key}`} aria-current={i ? undefined : 'step'} style={{ '--accent': c.accent } as CSSProperties}><Icon name={c.icon} /><span>{c.tab[lang]}</span></a>)}</nav>
      <p className="under"><span>{CARDS.note[lang]}</span><a href="#solutions">{CARDS.skip[lang]}<Icon name="chevron-down" /></a></p></div>
  </div></section>
}
function Trades({ lang }: P) {
  return <div className="trades" data-tabs="v"><div className="tablist" role="tablist" aria-label={HOME.industries.h[lang]}>{TRADES.map((x, i) => <button type="button" key={x.to} role="tab" id={`b${i}`} aria-controls={`q${i}`} aria-selected={i === 0} tabIndex={i ? -1 : 0} style={{ '--c': x.c, '--tint': x.tint } as CSSProperties}>{x.tab[lang]}</button>)}</div>
    {TRADES.map((x, i) => <div key={x.to} className="trade" role="tabpanel" id={`q${i}`} aria-labelledby={`b${i}`} style={{ '--c': x.c, '--tint': x.tint } as CSSProperties}>
      <div className="art"><Falcon pose={x.pose} sizes="(min-width: 900px) 380px, 70vw" /></div>
      <div className="txt"><p className="kick">{x.p[lang]}</p><h3>{x.h[lang]}</h3><ul className="ticks">{x.points.map((p) => <li key={p.en}><Icon name="check" />{p[lang]}</li>)}</ul><a className="btn" href={pathOf(lang, x.to)}>{UI.learn[lang]} {x.tab[lang]}</a></div></div>)}</div>
}

/* ---------- home ---------- */
function Home({ lang }: P) {
  const H = HOME, F = H.flow
  return <>
    <Tour lang={lang} />
    <Sec id="solutions" tone="soft"><Head {...H.industries} lang={lang} /><Trades lang={lang} />
      <div className="pills">{['solutions/multi-branch', 'clothing-store-pos', 'electronics-store-pos', 'salon-booking', 'salon-commissions'].map((p) => <a key={p} href={pathOf(lang, p)}>{card(p).name[lang]}</a>)}<a href={pathOf(lang, 'solutions')}><b>{UI.allSolutions[lang]}</b></a></div></Sec>
    <Sec id="feat"><Head h={F.h} p={F.p} lang={lang} />
      <div className="flow"><div className="receipt" aria-label={F.receipt.title[lang]} role="group"><Logo /><p>{F.receipt.title[lang]} <bdi>INV-2026-000316</bdi></p>
        <table><tbody>{F.receipt.lines.map(([t, v]) => <tr key={t.en}><td>{t[lang]}</td><td><bdi>{v}</bdi></td></tr>)}<tr className="sum"><td>{F.receipt.total[lang]}</td><td>{formatKWD('16.000', lang)}</td></tr></tbody></table><p>{F.receipt.paid[lang]}</p><div className="code" aria-hidden="true" /></div>
        <ol className="trace" data-reveal>{F.steps.map((s) => <li key={s.to}><div><h3><a href={pathOf(lang, s.to)}>{s.t[lang]}</a></h3><p>{s.d[lang]}</p></div><div className="val"><bdi dir="ltr">{s.v}</bdi><span>{s.n[lang]}</span></div></li>)}</ol></div>
      <p className="fine muted">{F.note[lang]}</p></Sec>
    <Sec tone="dark" cls="screens"><Head h={H.tabs.h} lang={lang} />
      <div className="tabs" data-tabs><div className="tablist" role="tablist" aria-label={H.tabs.h[lang]}>{H.tabs.items.map((x, i) => <button type="button" key={x.to} role="tab" id={`t${i}`} aria-controls={`p${i}`} aria-selected={i === 0} tabIndex={i ? -1 : 0}>{x.t[lang]}</button>)}</div>
        {H.tabs.items.map((x, i) => <div key={x.to} className="tabpanel" role="tabpanel" id={`p${i}`} aria-labelledby={`t${i}`}><div><h3>{card(x.to).name[lang]}</h3><p>{x.d[lang]}</p><a className="more" href={pathOf(lang, x.to)}>{UI.learn[lang]} {card(x.to).name[lang]}</a></div><Figure shot={x.shot} lang={lang} sizes="(min-width: 1100px) 860px, 94vw" /></div>)}</div></Sec>
    <Sec tone="soft"><Head h={H.benefits.h} lang={lang} /><Items items={H.benefits.items} lang={lang} cls="facts n6" /></Sec>
    <Sec><Body x={{ k: 'shot', h: H.branches.h, p: H.branches.p, points: H.branches.points, shot: 'retail-company', link: [b('إدارة الفروع في KUW1', 'Branch management in KUW1'), 'solutions/multi-branch'] }} lang={lang} /></Sec>
    <Sec tone="soft"><div className="split"><div><Head h={H.hardware.h} p={H.hardware.p} lang={lang} /><a className="more" href={pathOf(lang, 'hardware')}>{b('تفاصيل الأجهزة', 'Hardware details')[lang]}</a></div><Items items={H.hardware.items} lang={lang} cls="rows tight" /></div></Sec>
    <Sec cls="owner"><div className="media mob"><div><Head h={H.owner.h} p={H.owner.p} lang={lang} /><a className="more" href={pathOf(lang, 'products/business')}>{UI.learn[lang]} KUW1 Business</a></div><div className="phones"><div className="frame"><Img shot="mobile-company" lang={lang} /></div><div className="frame"><Img shot="mobile-reports" lang={lang} /></div></div></div></Sec>
    <Sec tone="soft"><div className="split"><div><Head h={H.security.h} lang={lang} /><a className="more" href={pathOf(lang, 'security')}>{b('كل ضوابط الأمان، وما ينقصنا', 'All controls, and what is missing')[lang]}</a></div><Items items={H.security.items} lang={lang} cls="rows" /></div></Sec>
    <Sec><Head h={H.why.h} lang={lang} /><Items items={H.why.items} lang={lang} cls="facts n5" /></Sec>
    <Sec id="price" tone="soft"><div className="pricehead"><Head {...H.pricing} lang={lang} /><a className="more" href={pathOf(lang, 'pricing')}>{H.pricing.all[lang]}</a></div><Live part="plans" fallback={UI.pricesDown[lang]} /></Sec>
    <Sec cls="qa"><div className="split"><div><Head h={UI.faq} lang={lang} /><a className="more" href={pathOf(lang, 'faq')}>{b('كل الأسئلة', 'All questions')[lang]}</a></div><Faq items={HOME_FAQ} lang={lang} /></div></Sec>
    <Closing lang={lang} h={UI.ctaH} p={UI.ctaP} href="#signup" form={<Form lang={lang} />} />
  </>
}

/* ---------- salon pages (published before KUW1) ---------- */
const calcText = (lang: Lang) => (lang === 'ar' ? arJson : enJson).calc as Record<string, string>
function Calc({ lang }: P) {
  const t = calcText(lang)
  const field = (id: string, v: string, label: string, help?: string) => <label className="field"><span>{label}</span><input dir="ltr" inputMode="decimal" id={id} defaultValue={v} autoComplete="off" />{help && <small>{help}</small>}</label>
  const out = (id: string, label: string, v: string) => <div><span>{label}</span><output id={id}>{v}</output></div>
  return <div className="calc" id="calc-box" data-unit={lang === 'ar' ? 'د.ك' : 'KWD'}><div className="in">{field('c-shows', '5', t.noShows)}{field('c-ticket', '6', t.ticket)}{field('c-rate', '30', t.rate, t.rateHelp)}</div>
    <div className="out">{out('c-lost', t.lost, formatKWD('129.900', lang))}{out('c-back', t.back, formatKWD('38.970', lang))}<div><span>{t.plan}</span><output>{FROM}</output></div></div><p className="fine muted">{t.note}</p></div>
}
function Mock({ title, big, rows, lang }: Page['mock'] & P) {
  return <div className="prop mock" role="img" aria-label={`${UI.example[lang]}: ${title}`}><div className="mh"><b>{title}</b><span>{UI.example[lang]}</span></div><div className="mb">{big}</div>
    {rows.map(([k, v]) => <div className="mr" key={k}><span>{k}</span><b><bdi dir={/^[-\d.%]+$/.test(v) ? 'ltr' : 'auto'}>{v}</bdi></b></div>)}</div>
}
function OldBlock({ s }: { s: Section }) {
  return <><div className="head"><h2>{s.h}</h2>{s.p && <p>{s.p}</p>}</div>
    {s.steps && <ol className={`steps n${s.steps.length}`}>{s.steps.map((x) => <li key={x}><p>{x}</p></li>)}</ol>}
    {s.table && <><div className="tw" tabIndex={0} role="region" aria-label={s.h}><table className="data"><thead><tr>{s.table.head.map((h) => <th scope="col" key={h}>{h}</th>)}</tr></thead><tbody>{s.table.rows.map((r) => <tr key={r[0]}>{r.map((c, i) => (i ? <td key={i}><bdi dir="ltr">{c}</bdi></td> : <th scope="row" key={i}>{c}</th>))}</tr>)}</tbody></table></div>{s.table.note && <p className="fine muted">{s.table.note}</p>}</>}
    {s.cards && <dl className={`facts n${s.cards.length}`}>{s.cards.map((c) => <div key={c.t}><dt>{c.t}</dt><dd>{c.d}</dd></div>)}</dl>}</>
}
const SALON_INDUSTRY: Record<string, string> = { retail: 'retail', men: 'salon_men', women: 'salon_women', kids: 'salon_kids' }
const SHOP_SHOTS: Partial<Record<Slug, Shot>> = { 'clothing-store-pos': 'retail-variants', 'electronics-store-pos': 'retail-warranty' }
function Salon({ slug, page, lang }: { slug: Slug; page: Page } & P) {
  const faq = page.faq.map(([q, a]): [L, L] => [{ ar: q, en: q }, { ar: a, en: a }]), href = demoPath(lang, { industry: SALON_INDUSTRY[page.biz] })
  return <>
    <section className="hero dark stage" style={light(STAGE[slug])}><div className="wrap"><Crumbs path={slug} name={page.name} parent="solutions" lang={lang} />
      <div className="duo"><div className="lead"><h1>{page.h1}</h1><p>{page.sub}</p><div className="cta"><a className="btn primary lg" href={href} data-track="click_book_demo">{UI.bookFree[lang]}</a><a className="btn line lg" href={pathOf(lang, 'pricing')}>{UI.seePrices[lang]}</a></div><p className="fine">{say(UI.from[lang])}</p></div><Scene path={slug} lang={lang}><Mock {...page.mock} lang={lang} /></Scene></div></div></section>
    {page.sections.map((s, i) => <Sec key={s.h} tone={i % 2 ? 'soft' : undefined}><OldBlock s={s} /></Sec>)}
    {SHOP_SHOTS[slug] && <Sec tone={page.sections.length % 2 ? 'soft' : undefined}><Figure shot={SHOP_SHOTS[slug]!} lang={lang} sizes="(min-width: 1100px) 1040px, 94vw" /></Sec>}
    {slug === 'salon-booking' && <Sec tone="soft" id="calc"><div className="head"><h2>{calcText(lang).title}</h2><p>{calcText(lang).sub}</p></div><Calc lang={lang} /></Sec>}
    <Sec cls="qa"><div className="split"><Head h={UI.faq} lang={lang} /><Faq items={faq} lang={lang} /></div></Sec>
    <Sec tone="soft"><div className="split"><Head h={UI.related} lang={lang} /><Links to={page.biz === 'retail' ? ['solutions/retail', ...SHOPS.filter((s) => s !== slug), 'solutions/supermarkets', 'products/pos', 'products/inventory'] : ['solutions/salons', ...SALON_SLUGS.filter((s) => s !== slug)]} lang={lang} /></div></Sec>
    <Closing lang={lang} h={UI.ctaH} p={UI.ctaP} href={href} pose={STAGE[slug].pose === 'till' ? 'success' : 'till'} />
  </>
}

/* ---------- structured data ---------- */
const OFFERS = '@@offers@@'
function jsonLd(lang: Lang, path: string, faq: [L, L][]) {
  const url = SITE + pathOf(lang, path), m = meta(path), p = SITE_PAGES[path], software = !isSoon(p?.soon) && !p?.legal
  const graph: object[] = [
    { '@type': 'Organization', '@id': `${SITE}/#organization`, name: BRAND.NAME, alternateName: [BRAND.NAME_EN, BRAND.NAME_AR], url: `${SITE}/`, logo: SITE + file('brand/icon-512.png').url, areaServed: { '@type': 'Country', name: 'Kuwait' }, ...(BRAND.SOCIAL_LINKS.length ? { sameAs: BRAND.SOCIAL_LINKS.map((s) => s.url) } : {}) },
    { '@type': 'WebPage', '@id': url, url, name: m.title[lang], description: m.desc[lang], inLanguage: lang, isPartOf: { '@type': 'WebSite', '@id': `${SITE}/#website`, url: `${SITE}/`, name: BRAND.NAME }, ...(software ? { about: { '@id': `${SITE}/#software` } } : {}) }]
  if (software) graph.push({ '@type': 'SoftwareApplication', '@id': `${SITE}/#software`, name: BRAND.NAME, alternateName: ['Qassa POS', 'قصّة POS'], applicationCategory: 'BusinessApplication', operatingSystem: 'Web, Android', description: HOME.desc[lang], url: SITE + pathOf(lang), inLanguage: ['ar', 'en'], publisher: { '@id': `${SITE}/#organization` }, offers: OFFERS })
  if (faq.length) graph.push({ '@type': 'FAQPage', mainEntity: faq.map(([q, a]) => ({ '@type': 'Question', name: q[lang], acceptedAnswer: { '@type': 'Answer', text: say(a[lang]) } })) })
  const parent = isSalon(path) ? 'solutions' : p?.parent
  if (path) graph.push({ '@type': 'BreadcrumbList', itemListElement: [[UI.home[lang], ''], ...(parent ? [[card(parent).name[lang], parent]] : []), [card(path).name[lang], path]].map(([name, x], i) => ({ '@type': 'ListItem', position: i + 1, name, item: SITE + pathOf(lang, x) })) })
  return JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replaceAll('<', '\\u003c').replace(`,"offers":"${OFFERS}"`, live('offers'))
}

/* ---------- the document ---------- */
function doc(a: Assets, o: { lang: Lang; title: string; head: ReactNode; ld?: string; body: ReactNode }) {
  const body = renderToStaticMarkup(o.body)
  const names = new Set([...body.matchAll(/#i-([a-z-]+)/g)].map((m) => m[1]).concat('check', 'whatsapp'))   // the last two are used by the live pieces
  const symbols = [...names].map((n) => {
    const m = new RegExp(`<symbol id="i-${n}"[\\s\\S]*?</symbol>`).exec(a.sprite)
    if (!m) throw new Error(`no icon ${n}`)
    return m[0]
  }).join('')
  const font = (k: string) => <link rel="preload" href={file(`fonts/${k}.woff2`).url} as="font" type="font/woff2" crossOrigin="anonymous" />
  const head = renderToStaticMarkup(<>
    <meta charSet="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1" /><title>{o.title}</title>{o.head}
    <meta name="theme-color" content={BRAND.THEME_COLOR} />{ANALYTICS.SCRIPT_URL && <meta name="kuw1-analytics" content={ANALYTICS.SCRIPT_URL} />}
    <link rel="icon" href={file(BRAND.FAVICON).url} type="image/svg+xml" /><link rel="icon" href={file('brand/icon-48.png').url} sizes="48x48" type="image/png" /><link rel="apple-touch-icon" href={file('brand/apple-touch-icon.png').url} />
    {o.lang === 'ar' ? <>{font('noto-arabic-700')}{font('noto-arabic-400')}</> : font('manrope')}
  </>)
  return `<!doctype html>\n<html lang="${o.lang}" dir="${o.lang === 'ar' ? 'rtl' : 'ltr'}"><head>${head}<style>${a.css}</style><script>document.documentElement.className='js'</script>${o.ld ? `<script type="application/ld+json">${o.ld}</script>` : ''}${PIXEL[0]}</head>`
    + `<body>${PIXEL[1]}<svg xmlns="http://www.w3.org/2000/svg" style="display:none">${symbols}</svg>${body}<script>${a.js}</script></body></html>\n`
}

/** The owner's Meta Pixel: the script in the head, its picture for no-JavaScript at the top of the body.
 *  nginx leaves both out for someone signed in: the dashboard is on this address too. Only the page view is sent. The blog reads the same file. */
const PIXEL = [pixel.slice(0, pixel.lastIndexOf('<!--# if')), pixel.slice(pixel.lastIndexOf('<!--# if'))]
const viewOf = (path: string) => (path === 'pricing' ? 'view_pricing' : path.startsWith('products') ? 'view_product' : path.startsWith('solutions') || isSalon(path) ? 'view_solution' : undefined)

export function page(a: Assets, lang: Lang, path: string): string {
  files = a.files
  const m = meta(path), p = SITE_PAGES[path], url = SITE + pathOf(lang, path), image = SITE + file(`brand/og-${lang}.png`).url
  const alt = (l: Lang) => SITE + pathOf(l, path)
  const head = <>
    <meta name="description" content={m.desc[lang]} />{noindex(path) && <meta name="robots" content="noindex, follow" />}<link rel="canonical" href={url} />
    <link rel="alternate" hrefLang="ar" href={alt('ar')} /><link rel="alternate" hrefLang="en" href={alt('en')} /><link rel="alternate" hrefLang="x-default" href={alt('ar')} />
    <meta property="og:type" content="website" /><meta property="og:site_name" content={BRAND.NAME} /><meta property="og:title" content={m.title[lang]} /><meta property="og:description" content={m.desc[lang]} /><meta property="og:url" content={url} />
    <meta property="og:image" content={image} /><meta property="og:image:width" content="1200" /><meta property="og:image:height" content="630" /><meta property="og:image:alt" content={`${BRAND.NAME}. ${lang === 'ar' ? BRAND.TAGLINE_AR : BRAND.TAGLINE}`} />
    <meta property="og:locale" content={lang === 'ar' ? 'ar_KW' : 'en_US'} /><meta property="og:locale:alternate" content={lang === 'ar' ? 'en_US' : 'ar_KW'} /><meta name="twitter:card" content="summary_large_image" />
  </>
  const salon = isSalon(path) ? SALONS[path][lang] : null
  const faq: [L, L][] = !path ? HOME_FAQ : salon ? salon.faq.map(([q, x]) => [{ ar: q, en: q }, { ar: x, en: x }]) : p.faq
  return doc(a, { lang, title: m.title[lang], head, ld: jsonLd(lang, path, faq),
    body: <><a className="skip" href="#main">{UI.skip[lang]}</a><Header path={path} lang={lang} />
      <main id="main" tabIndex={-1} data-view={viewOf(path)} data-item={path ? card(path).name.en : undefined} data-wa={path && (path.startsWith('products/') || path.startsWith('solutions/') || salon) ? card(path).name[lang] : undefined}>
        {salon && isSalon(path) ? <Salon slug={path} page={salon} lang={lang} /> : path ? <Std path={path} page={p} lang={lang} /> : <Home lang={lang} />}</main>
      <Footer path={path} lang={lang} /></> })
}

export function notFound(a: Assets): string {
  files = a.files
  const half = (l: Lang) => <div lang={l} dir={l === 'ar' ? 'rtl' : 'ltr'}>{l === 'ar' ? <h1>{UI.nfTitle[l]}</h1> : <h2>{UI.nfTitle[l]}</h2>}<p>{UI.nfSub[l]}</p><a className="btn primary" href={pathOf(l)}>{UI.home[l]}</a></div>
  return doc(a, { lang: 'ar', title: `${UI.nfTitle.ar} | ${BRAND.NAME}`, head: <meta name="robots" content="noindex" />,
    body: <><a className="skip" href="#main">{UI.skip.ar}</a><Header path="" lang="ar" /><main id="main" tabIndex={-1}><section className="hero dark stage low" style={light({ accent: '#FFD77D', glow: '#C98A1E' })}><div className="wrap duo"><div className="nf">{half('ar')}{half('en')}</div>
      <div className="vis" aria-hidden="true"><div className="ring" /><div className="ring two" /><div className="disc" /><div className="pose"><Falcon pose="warning" eager /></div></div></div></section></main><Footer path="" lang="ar" /></> })
}
