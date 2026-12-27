/** Shops: instead of one long menu, the pages are gathered in modules. The home page shows the modules, and inside one of them the
 *  menu holds its own pages only. Which pages exist and who may open them is decided in App.tsx, the same as for salons. */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { useBranch } from './branch'
import { Icon } from './components/ui'
import { Falcon, Kuw1Logo, poseOf, poseOfShop, type Pose } from './falcon'
import { useFeatures } from './features'
import { closest, type Module, type Page } from './moduleList'

/** Opens a page where it lives: some belong to one branch (the till, stock), some to the whole company (statements, settings). */
function useOpen() {
  const nav = useNavigate()
  const { company, setCompany } = useBranch()
  return (p: Page) => { if (p.at && (p.at === 'company') !== company) setCompany(p.at === 'company'); nav(p.path) }
}

export function ModuleHome({ modules }: { modules: Module[] }) {
  const { t } = useTranslation()
  const open = useOpen()
  const { company, branch } = useBranch()
  const { activity } = useFeatures(company ? undefined : branch?.id)
  const [q, setQ] = useState('')
  const [over, setOver] = useState<Pose | null>(null)      // it turns to the section being pointed at
  const f = q.trim().toLowerCase()
  const found = f ? modules.flatMap((m) => m.pages.filter((p) => p.label.toLowerCase().includes(f) || t(`mod.${m.id}`).toLowerCase().includes(f)).map((p) => ({ m, p }))) : []
  return <section className="mhome" aria-label={t('mod.all')}>
    <div className="mhero"><div className="grow"><h1>{t('mod.hello')}</h1><p className="muted">{t('mod.pick')}</p>
    <input className="input" type="search" placeholder={t('mod.find')} aria-label={t('mod.find')} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && found[0]) open(found[0].p) }} /></div>
      <Falcon pose={over ?? poseOfShop(activity?.code)} size={190} /></div>
    {f ? <div className="mfound">{found.map(({ m, p }) => <button key={p.path} onClick={() => open(p)}><Icon name={p.icon} /><b>{p.label}</b><span className="small muted">{t(`mod.${m.id}`)}</span></button>)}{!found.length && <p className="muted">{t('mod.none')}</p>}</div>
      : <div className="mgrid">{modules.map((m) => <button key={m.id} onClick={() => open(m.pages[0])} onPointerEnter={(e) => { if (e.pointerType === 'mouse') setOver(poseOf(m.id)) }} onPointerLeave={() => setOver(null)} onFocus={() => setOver(poseOf(m.id))} onBlur={() => setOver(null)}><span className="mic"><Icon name={m.icon} /></span><b>{t(`mod.${m.id}`)}</b>
        <span className="cap muted">{m.pages.slice(0, 2).map((p) => p.label).join(t('mod.comma'))}</span></button>)}</div>}
  </section>
}

export function ModuleShell({ modules, till, title, home, branch, me, banners, children }: {
  modules: Module[]; till?: Page; title: string; home: string; branch: ReactNode; me: { name: string; role: string; actions: ReactNode }; banners: ReactNode; children: ReactNode
}) {
  const { t } = useTranslation()
  const loc = useLocation()
  const nav = useNavigate()
  const open = useOpen()
  const box = useRef<HTMLDetailsElement>(null), strip = useRef<HTMLElement>(null)
  const { module, page } = closest(modules, loc.pathname)
  const selling = loc.pathname === '/pos'
  useEffect(() => { strip.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'center' }); if (box.current) box.current.open = false }, [page?.path])
  useEffect(() => {
    const away = (e: Event) => { if (box.current && !box.current.contains(e.target as Node)) box.current.open = false }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [])
  const side = module && module.pages.length > 1
  return <div className="app mods"><div>
    <header className="mbar">
      <button className="btn" onClick={() => nav(home)} aria-label={t('mod.all')}><Icon name="grid" /><span className="wide">{t('mod.all')}</span></button>
      <Kuw1Logo /><b className="mname">{selling ? till?.label : module ? t(`mod.${module.id}`) : title}</b>
      <div className="mbranch">{branch}</div>
      {till && !selling && <button className="btn primary" onClick={() => open(till)}><Icon name="cart" />{till.label}</button>}
      <details className="mme" ref={box}><summary aria-label={me.name}><span className="av">{me.name[0].toUpperCase()}</span></summary>
        <div className="mpop"><b>{me.name}</b><div className="small muted">{me.role} · {title}</div><div className="mbranch2">{branch}</div><div className="row">{me.actions}</div></div></details>
    </header>
    {banners}
    {side ? <div className="mwrap"><nav className="mside" ref={strip} aria-label={t(`mod.${module.id}`)}>{module.pages.map((p) => <button key={p.path} className={p === page ? 'on' : ''} aria-current={p === page ? 'page' : undefined} onClick={() => open(p)}>
      <Icon name={p.icon} /><span>{p.label}</span>{!!p.badge && <span className="badge">{p.badge}</span>}</button>)}<Falcon pose={poseOf(module.id, page?.path)} size={150} className="mside-f" /></nav><main>{children}</main></div> : <main>{children}</main>}
  </div></div>
}
