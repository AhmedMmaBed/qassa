import { useTranslation } from 'react-i18next'
import { Icon } from '../components/ui'
import type { Check } from './checks'
import type { SeenError } from './errorLog'

export type Details = { page?: string; version?: string; device?: string; checks?: Pick<Check, 'id' | 'level'>[]; errors?: Omit<SeenError, 'page'>[] }
const MARK = { ok: ['good', 'check'], warn: ['warn', 'alert'], bad: ['bad', 'close'] } as const

/** An error code in plain words. Texts that need figures we did not keep fall back to the general one. */
export function useErrorWords() {
  const { t, i18n } = useTranslation()
  return (code: string) => {
    const key = `errors.${code}`, s = i18n.exists(key) ? t(key, { skipInterpolation: true }) : ''
    return s && !s.includes('{{') ? s : t('errors.unknown')
  }
}

export function CheckRow({ level, title, children }: { level: Check['level']; title: string; children?: React.ReactNode }) {
  const [tone, icon] = MARK[level]
  return <div className="ckrow"><span className={`pill ${tone}`}><Icon name={icon} /></span><div><b>{title}</b>{children && <div className="small muted">{children}</div>}</div></div>
}

/** The names the menus use, for the pages asked about most. Any other page shows its address. */
const NAMES: Record<string, string> = { '/pos': 'nav.pos', '/cash': 'nav.cashShort', '/invoices': 'nav.invoices', '/bookings': 'nav.bookingsShort', '/customers': 'nav.customers', '/products': 'ret.title', '/inventory': 'nav.inventory',
  '/stock': 'stk.title', '/purchasing': 'pur.title', '/reports': 'nav.reports', '/home': 'nav.home', '/company': 'nav.overview', '/staff': 'nav.staff', '/services': 'nav.services', '/settings': 'nav.settingsSub', '/devices': 'hw.title', '/treasury': 'nav.treasury' }

/** What came with a ticket from the help button, for our team. */
export function TicketDetails({ d, branch }: { d: Details; branch?: string }) {
  const { t, i18n } = useTranslation()
  const words = useErrorWords()
  if (!d.page && !branch) return null
  const rows = [[t('nav.branch'), branch], [t('help.page'), d.page && (NAMES[d.page] ? t(NAMES[d.page]) : <bdi dir="ltr">{d.page}</bdi>)], [t('help.version'), d.version && <bdi dir="ltr">{d.version}</bdi>], [t('help.device'), d.device && <bdi dir="ltr">{d.device}</bdi>]]
  return <div className="card" style={{ boxShadow: 'none' }}>
    <h3>{t('help.sentWith')}</h3>
    {rows.filter((r) => r[1]).map(([k, v]) => <div key={String(k)} className="small"><span className="muted">{k}:</span> {v}</div>)}
    {d.checks?.map((c) => <CheckRow key={c.id} level={c.level} title={i18n.exists(`help.c.${c.id}.${c.level}`) ? t(`help.c.${c.id}.${c.level}`, { n: '' }).replace(/:\s*$/, '') : c.id} />)}
    {d.errors?.map((e, i) => <CheckRow key={i} level="bad" title={words(e.code)}>
      <bdi>{new Date(e.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'Asia/Kuwait' })}</bdi> · <bdi dir="ltr">{e.method} {e.path} · {e.status} · {e.code}</bdi></CheckRow>)}
  </div>
}
