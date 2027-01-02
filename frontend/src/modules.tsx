/** Shops: instead of one long menu, the pages are gathered in modules. The home page shows the modules, and inside one of them the
 *  menu holds its own pages only. Which pages exist and who may open them is decided in App.tsx, the same as for salons. */
import { Activity, startTransition, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { KeepBranch, useBranch } from './branch'
import { Icon } from './components/ui'
import { Entrance, Falcon, Kuw1Logo, poseOf } from './falcon'
import { closest, type Module, type Page } from './moduleList'
import { Section } from './reporting/Section'
import { HelpButton } from './support/Help'
import { close, load, save, visit, type Loc, type Tab } from './tabs'

function ModuleHome({ title, modules, open, enter }: { title: string; modules: Module[]; open: (p: Page) => void; enter: (m: Module) => void }) {
  const { t } = useTranslation()
  const [q, setQ] = useState('')
  const f = q.trim().toLowerCase()
  const found = f ? modules.flatMap((m) => m.pages.filter((p) => p.label.toLowerCase().includes(f) || t(`mod.${m.id}`).toLowerCase().includes(f)).map((p) => ({ m, p }))) : []
  return <section className="mhome" aria-label={t('mod.all')}>
    <div className="mhero">
      <div className="say"><h2>{t('mod.hello')}</h2><p>{title}</p></div><Falcon />
      <div className="find"><Icon name="search" /><input className="input" type="search" placeholder={t('mod.find')} aria-label={t('mod.find')} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && found[0]) open(found[0].p) }} /></div>
    </div>
    {f ? <div className="mfound">{found.map(({ m, p }) => <button key={p.path} onClick={() => open(p)}><Icon name={p.icon} /><b>{p.label}</b><span className="small muted">{t(`mod.${m.id}`)}</span></button>)}{!found.length && <p className="muted">{t('mod.none')}</p>}</div>
      : <div className="mgrid">{modules.map((m) => <button key={m.id} onClick={() => enter(m)}><span className="mic"><Icon name={m.icon} /></span><b>{t(`mod.${m.id}`)}</b>
        <span className="cap muted">{m.pages.slice(0, 2).map((p) => p.label).join(t('mod.comma'))}</span></button>)}</div>}
  </section>
}

export function ModuleShell({ modules, till, title, home, branch, me, banners, tenant, blocked, pages }: {
  modules: Module[]; till?: Page; title: string; home: string; branch: ReactNode; me: { name: string; role: string; actions: ReactNode }; banners: ReactNode
  tenant: number; blocked: ReactNode; pages: (at?: Loc) => ReactNode
}) {
  const { t } = useTranslation()
  const loc = useLocation()
  const nav = useNavigate()
  const { company, setCompany } = useBranch()
  const box = useRef<HTMLDetailsElement>(null), strip = useRef<HTMLElement>(null)
  const summary = modules.find((m) => loc.pathname === `/section/${m.id}`)      // the section's own first page
  const { module = summary, page } = closest(modules, loc.pathname)
  const selling = loc.pathname === '/pos'
  useEffect(() => { strip.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'center' }); if (box.current) box.current.open = false }, [page?.path])
  useEffect(() => {
    const away = (e: Event) => { if (box.current && !box.current.contains(e.target as Node)) box.current.open = false }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [])
  // ---- the pages open side by side
  const all = [...(till ? [till] : []), ...modules.flatMap((m) => m.pages)]
  const cur = blocked ? '' : selling ? '/pos' : page?.path ?? ''
  const [saved, setTabs] = useState(() => load(tenant))
  const tabs = visit(saved, cur, loc, company)
  if (tabs !== saved) setTabs(tabs)
  useEffect(() => save(tenant, tabs), [tenant, tabs])
  const scroll = useRef<Record<string, number>>({}), row = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    document.querySelectorAll('dialog[open]').forEach((d) => (d as HTMLDialogElement).close())      // one left open behind would block the whole screen
    window.scrollTo(0, scroll.current[cur] ?? 0)
    const keep = () => { scroll.current[cur] = window.scrollY }
    window.addEventListener('scroll', keep, { passive: true })
    return () => window.removeEventListener('scroll', keep)
  }, [cur])
  useEffect(() => { row.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [cur])
  /** Opens a page where it lives: some belong to one branch (the till, stock), some to the whole company (statements, settings).
   *  One that is open already comes back as it was left. Both changes at once, so the page being left never sees the other's branch. */
  const open = (p: Page, search = '') => {
    const tab = p.path === cur ? undefined : tabs.list.find((x) => x.path === p.path)
    const co = p.at ? p.at === 'company' : tab?.company ?? company
    startTransition(() => { if (co !== company) setCompany(co); nav(search ? p.path + search : tab ? tab.loc.pathname + tab.loc.search : p.path) })
  }
  const shut = (x: Tab) => {
    const { tabs: left, next } = close(tabs, x.path), p = next && all.find((y) => y.path === next.path)
    delete scroll.current[x.path]
    startTransition(() => { setTabs(left); if (x.path === cur) { if (p) open(p); else nav(home) } })
  }
  const shownTabs = tabs.list.flatMap((x) => { const p = all.find((y) => y.path === x.path); return p ? [{ x, p }] : [] })
  const main = <main>
    {blocked}
    {!blocked && !cur && <>{(loc.pathname === '/home' || loc.pathname === '/company') && <ModuleHome title={title} modules={modules} open={open} enter={(m) => nav(`/section/${m.id}`)} />}
      {summary ? <Section key={summary.id} module={summary} pages={all} open={open} /> : pages()}</>}
    {/* the till is not kept: it saves its own cart, and it must not listen to the barcode reader from behind */}
    {tabs.list.filter((x) => x.visits > 0 && (x.path !== '/pos' || cur === '/pos')).map((x) => <Activity key={`${x.path} ${x.gen}`} mode={x.path === cur ? 'visible' : 'hidden'}>
      <KeepBranch live={x.path === cur}>{pages(x.loc)}</KeepBranch></Activity>)}
  </main>
  const side = !!module
  const at = page?.path ?? (selling ? '/pos' : loc.pathname)      // a product opened from the list is still the products
  const shown = selling ? till : page
  return <div className="app mods"><div>
    <header className="mbar">
      <button className="btn" onClick={() => nav(home)} aria-label={t('mod.all')}><Icon name="grid" /><span className="wide">{t('mod.all')}</span></button>
      <Kuw1Logo /><b className="mname">{selling ? till?.label : module ? t(`mod.${module.id}`) : title}</b>
      <div className="mbranch">{branch}</div>
      {till && !selling && <button className="btn primary" onClick={() => open(till)}><Icon name="cart" />{till.label}</button>}
      <HelpButton />
      <details className="mme" ref={box}><summary aria-label={me.name}><span className="av">{me.name[0].toUpperCase()}</span></summary>
        <div className="mpop"><b>{me.name}</b><div className="small muted">{me.role} · {title}</div><div className="mbranch2">{branch}</div><div className="row">{me.actions}</div></div></details>
    </header>
    <Entrance at={at} quiet={(tabs.list.find((x) => x.path === cur)?.visits ?? 0) > 1} pose={poseOf(at, module?.id)} icon={shown?.icon ?? summary?.icon ?? 'grid'} label={shown?.label ?? (summary ? t(`mod.${summary.id}`) : t('mod.all'))} />
    {shownTabs.length > 0 && <nav className="mtabs" ref={row} aria-label={t('mod.open')}>{shownTabs.map(({ x, p }) => <span key={x.path} className={x.path === cur ? 'on' : ''}>
      <button aria-current={x.path === cur ? 'page' : undefined} onClick={() => open(p)}><Icon name={p.icon} />{p.label}</button>
      <button className="x" aria-label={t('mod.close', { name: p.label })} onClick={() => shut(x)}><Icon name="close" /></button></span>)}</nav>}
    {banners}
    {/* one shape for every page: were <main> to move, the pages kept open in it would start again */}
    <div className={side ? 'mwrap' : undefined}>{side && <nav className="mside" ref={strip} aria-label={t(`mod.${module.id}`)}>
      <button className={summary ? 'on' : ''} aria-current={summary ? 'page' : undefined} onClick={() => nav(`/section/${module.id}`)}><Icon name="grid" /><span>{t('sec.summary')}</span></button>
      {module.pages.map((p) => <button key={p.path} className={p === page ? 'on' : ''} aria-current={p === page ? 'page' : undefined} onClick={() => open(p)}>
      <Icon name={p.icon} /><span>{p.label}</span>{!!p.badge && <span className="badge">{p.badge}</span>}</button>)}</nav>}{main}</div>
  </div></div>
}
