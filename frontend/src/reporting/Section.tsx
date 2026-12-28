/** The first thing seen in a section of a shop: its figures and short lists. The server sends only what this person may see;
 *  pressing one opens the page it comes from, if that page is in their menu. */
import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon } from '../components/ui'
import type { Module, Page } from '../moduleList'
import { when } from '../stock/common'
import { type Col, DataTable, isNumber, type Lang, type Row, show, title, type Value } from './common'
import { mostOpened } from './opened'

type Item = { code: string; ar: string; en: string; to: string; all_branches: boolean }
type Figure = Item & { type: Col['type']; value: Value; beside: { ar: string; en: string; value: Value } | null }
type Listing = Item & { look: 'table' | 'days' | 'bars' | 'checks'; columns: Col[]; rows: Row[]; count: number }
type Summary = { as_of: string; figures: Figure[]; lists: Listing[] }
type Go = (to: string) => (() => void) | undefined
type Alert = { code: string; level: 'urgent' | 'look' | 'info'; ar: string; en: string; count: number }
type Listed = { code: string; ar: string; en: string }

const LEVEL = { urgent: 'bad', look: 'warn', info: 'mute', block: 'bad', reason: 'warn' } as Record<string, string>

function Panel({ name, note, open, children }: { name: string; note?: string; open?: () => void; children: ReactNode }) {
  const { t } = useTranslation()
  return <section className="card"><div className="row sb" style={{ marginBottom: 6 }}><h2>{name}{note && <> <span className="cap muted">{note}</span></>}</h2>
    {open && <button type="button" className="btn sm ghost" onClick={open} aria-label={`${t('sec.open')}: ${name}`}>{t('sec.open')}</button>}</div>{children}</section>
}

function Days({ x, lang }: { x: Listing; lang: Lang }) {
  const max = Math.max(1, ...x.rows.map((r) => Number(r.net)))
  const net = x.columns.find((c) => c.key === 'net')!
  return <div className="days secdays">{x.rows.map((r) => <div key={String(r.day)}><bdi>{show(net, r.net, lang)}</bdi><span style={{ height: `${Math.max(Number(r.net) / max, 0) * 70}%` }} />
    {new Date(`${r.day}T12:00:00Z`).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'short', timeZone: 'UTC' })}</div>)}</div>
}

function Bars({ x, lang }: { x: Listing; lang: Lang }) {
  const by = x.columns.filter(isNumber).at(-1)!, max = Math.max(1, ...x.rows.map((r) => Number(r[by.key])))
  const label = x.columns[0]
  return <>{x.rows.map((r, i) => <div className="bar secbar" key={i}><span>{show(label, r.name, lang) || '—'}</span><span className="t"><i style={{ width: `${Math.max(Number(r[by.key]) / max, 0) * 100}%` }} /></span><b className="num"><bdi>{show(by, r[by.key], lang)}</bdi></b></div>)}</>
}

function Checks({ x, lang, go }: { x: Listing; lang: Lang; go: Go }) {
  const { t, i18n } = useTranslation()
  const words = (r: Row) => x.code === 'todo' ? t(`sec.todo.${r.code}`, { n: r.count }) : i18n.exists(`fin.chk.${r.code}`) ? t(`fin.chk.${r.code}`, { n: r.count })
    : t('fin.chk.missing_entry', { n: r.count, d: String(r.code).replace('_without_entry', '').replace(/_/g, ' ') })
  return <div className="list">{x.rows.map((r, i) => { const open = r.to ? go(String(r.to)) : undefined
    return <div className="li" key={i}><div className="grow small">{words(r)}{r.role && <> — {t(`fin.role.${r.role}`)}</>}
      {r.month && <div className="cap muted">{new Date(`${r.month}T12:00:00Z`).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' })}</div>}</div>
      {r.level && <span className={`pill ${LEVEL[String(r.level)]}`}>{t(`fin.lvl.${r.level}`)}</span>}{open && <button type="button" className="btn sm" onClick={open}>{t('sec.fill')}</button>}</div> })}</div>
}

/** Reports have no figures of their own: what needs a look, and the reports this person opens most on this device. */
function ReportsHome({ go, where, ready }: { go: Go; where: string; ready: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { membership } = useAuth()
  const alerts = useQuery({ enabled: ready && !!go('/insights'), queryKey: ['insights', where], queryFn: () => api<{ items: Alert[] }>(`/insights${where}`) })
  const list = useQuery({ enabled: !!go('/reports/retail'), queryKey: ['rrep-list'], queryFn: () => api<Listed[]>('/reports/retail') })
  const best = mostOpened(membership!.tenant_id, (list.data ?? []).map((x) => x.code)).map((c) => list.data!.find((x) => x.code === c)!)
  return <><ErrorText error={alerts.error || list.error} />
    <div className="grid g2">
      {go('/insights') && <Panel name={t('sec.alerts')} open={go('/insights')}>{alerts.isPending ? <p className="muted">{t('app.loading')}</p> : !alerts.data?.items.length ? <p className="small muted">{t('ins.none')}</p>
        : <div className="list">{alerts.data.items.map((x) => <div className="li" key={x.code}><span className="grow small">{title(x, lang)}</span><b className="num">{x.count}</b><span className={`pill ${LEVEL[x.level]}`}>{t(`ins.l.${x.level}`)}</span></div>)}</div>}</Panel>}
      {best.length > 0 && <Panel name={t('sec.often')} open={go('/reports/retail')}><div className="list">{best.map((x) => <button type="button" className="li secgo" key={x.code} onClick={go(`/reports/retail?r=${x.code}`)}><Icon name="chart" /><span className="grow small">{title(x, lang)}</span></button>)}</div></Panel>}
    </div></>
}

export function Section({ module, pages, open }: { module: Module; pages: Page[]; open: (p: Page, search?: string) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { branch, company } = useBranch()
  const where = company ? '' : `?branch_id=${branch?.id}`
  const own = module.id !== 'reports', ready = company || !!branch
  const q = useQuery({ enabled: own && ready, queryKey: ['section', module.id, where], staleTime: 30000, queryFn: () => api<Summary>(`/sections/${module.id}/summary${where}`) })
  const go: Go = (to) => { const [path, search] = to.split('?'), p = pages.find((x) => x.path === path); return p && (() => open(p, search ? `?${search}` : '')) }
  const all = (x: Item) => (!company && x.all_branches ? t('sec.allBranches') : undefined)
  return <div className="sec">
    <Head title={t(`mod.${module.id}`)} sub={t('sec.sub')}>{q.data && <span className="small muted">{t('ins.asOf')} <bdi>{when(q.data.as_of, lang)}</bdi></span>}</Head>
    <ErrorText error={q.error} />
    {own && q.isPending && !q.error && <div className="card empty">{t('app.loading')}</div>}
    {!own && <ReportsHome go={go} where={where} ready={ready} />}
    {q.data && <>
      {q.data.figures.length > 0 && <div className="grid stats">{q.data.figures.map((x) => { const press = go(x.to), c = { ...x, key: x.code }
        const inside = <><span className="small muted">{title(x, lang)}</span><span className="v"><bdi>{show(c, x.value, lang, true)}</bdi></span>
          {(x.beside || all(x)) && <span className="cap muted">{x.beside ? <>{title(x.beside, lang)}: <bdi>{show(c, x.beside.value, lang, true)}</bdi></> : all(x)}</span>}</>
        return press ? <button type="button" className="card stat secgo" key={x.code} onClick={press}>{inside}</button> : <div className="card stat secno" key={x.code}>{inside}</div> })}</div>}
      <div className="grid g2">{q.data.lists.map((x) => <Panel key={x.code} name={title(x, lang)} note={all(x)} open={x.code === 'todo' ? undefined : go(x.to)}>
        {!x.rows.length ? <p className="small muted">{t(x.look === 'checks' ? 'sec.clear' : 'sec.none')}</p>
          : x.look === 'days' ? <Days x={x} lang={lang} /> : x.look === 'bars' ? <Bars x={x} lang={lang} /> : x.look === 'checks' ? <Checks x={x} lang={lang} go={go} /> : <DataTable cols={x.columns} rows={x.rows} />}
        {x.count > x.rows.length && <p className="cap muted">{t('ins.first', { n: x.rows.length, all: x.count })}</p>}</Panel>)}</div>
      {!q.data.figures.length && !q.data.lists.length && <div className="card empty">{t('sec.nothing')}</div>}</>}
  </div>
}
