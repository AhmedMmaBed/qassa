/** "السجل": who did what to a record and when. One line places it on a screen: <HistoryButton kind="invoice" id={id} />.
 *  The server decides what may be read (apps/audit/services/history.py); an action without words here is shown as a general sentence. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { Dialog, Icon } from '../components/ui'
import { formatKWD } from '../money'

type Detail = { field: string; type: 'money' | 'text' | 'choice' | 'flag' | 'user'; value: string }
export type HistoryRow = { id: number | null; at: string; action: string; who: { kind: 'person' | 'support' | 'auto'; name: string }; details: Detail[]; reason: string; from_record: boolean; record?: string; branches?: number[] }

const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kuwait' })

/** `place`: the name of a row's branch, where rows of several branches are shown together. */
export function HistoryList({ rows, place }: { rows: HistoryRow[]; place?: (id: number) => string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const words = (key: string, other: string) => (i18n.exists(key) ? t(key) : other)
  const value = (d: Detail) => d.type === 'money' ? formatKWD(d.value, lang) : d.type === 'choice' ? words(`hist.v.${d.field}.${d.value}`, '') : d.value
  const detail = (d: Detail) => {
    if (!i18n.exists(`hist.f.${d.field}`)) return null
    const label = t(`hist.f.${d.field}`), v = d.type === 'flag' ? '' : value(d)
    if (d.type !== 'flag' && !v) return null
    return <span key={d.field}>{label}{v && <>: {d.type === 'money' ? <span className="money">{v}</span> : <bdi>{v}</bdi>}</>}</span>
  }
  return <div className="list">{rows.map((r, n) => <div className="li top" key={r.id ?? `r${n}`}>
    <Icon name={r.who.kind === 'support' ? 'support' : r.who.kind === 'auto' ? 'refresh' : 'user'} />
    <div className="grow small">
      <b>{words(`hist.a.${r.action.replaceAll('.', '_')}`, t('hist.a.other'))}</b>{r.record && <> · <bdi>{r.record}</bdi></>}
      <div>{r.who.kind === 'person' ? <bdi>{r.who.name}</bdi> : t(`hist.who.${r.who.kind}`)} · <span className="muted">{when(r.at, lang)}</span>{place && r.branches?.map(place).filter(Boolean).map((x) => <span className="muted" key={x}> · <bdi>{x}</bdi></span>)}</div>
      {r.details.length > 0 && <div className="muted row" style={{ gap: '2px 14px' }}>{r.details.map(detail)}</div>}
      {r.reason && <div className="muted">{t('hist.reason')}: <bdi>{r.reason}</bdi></div>}
      {r.from_record && <div className="cap muted">{t('hist.fromRecord')}</div>}
    </div></div>)}</div>
}

function HistoryDialog({ kind, id, onClose }: { kind: string; id: number; onClose: () => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['history', kind, id], queryFn: () => api<{ rows: HistoryRow[]; more: boolean }>(`/history/${kind}/${id}`), gcTime: 0 })
  return <Dialog open title={t('hist.title')} onClose={onClose}>
    <ErrorText error={q.error} />
    {q.isPending && <div className="empty">{t('common.loading')}</div>}
    {q.data && (q.data.rows.length ? <HistoryList rows={q.data.rows} /> : <div className="empty">{t('hist.empty')}</div>)}
    {q.data?.more && <div className="notice info"><Icon name="info" /><span>{t('hist.more', { n: q.data.rows.length })}</span></div>}
  </Dialog>
}

export function HistoryButton({ kind, id }: { kind: string; id: number }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const [open, setOpen] = useState(false)
  if (!can('audit.view')) return null
  return <><button type="button" className="btn" onClick={() => setOpen(true)}><Icon name="clock" />{t('hist.title')}</button>
    {open && <HistoryDialog kind={kind} id={id} onClose={() => setOpen(false)} />}</>
}
