import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { useFeatures } from '../features'
import { ErrorText } from '../components/ErrorText'
import { Dialog, Head, Icon, useToast } from '../components/ui'
import { when } from '../stock/common'
import { type Col, DataTable, type Lang, type Row, show, title } from './common'

type Item = { code: string; level: 'urgent' | 'look' | 'info'; nature?: 'fact' | 'indicator' | 'prediction' | 'suggestion'; ar: string; en: string; why_ar: string; why_en: string; report: string; columns: Col[]; rows: Row[]; count: number }
const FIRST = 5

/** Turn the suggested quantities into a purchase request, which someone else approves as usual. */
function RequestDialog({ item, onClose }: { item: Item; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { branch } = useBranch()
  const toast = useToast()
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(item.rows.map((r) => [String(r._key), String(r.suggested)])))
  const [idem] = useState(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const lines = Object.entries(qty).filter(([, q]) => Number(q) > 0).map(([p, q]) => ({ product_id: Number(p), qty: q }))
  const send = async () => {
    setBusy(true); setErr(null)
    try { await api('/purchasing/requests', { method: 'POST', idempotencyKey: idem, body: { branch_id: branch!.id, needed_on: null, note: t('ins.requestNote'), lines } }); toast(t('ins.requested')); onClose() }
    catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const col = item.columns.find((c) => c.key === 'name')!
  return <Dialog open wide title={t('ins.request')} onClose={onClose} busy={busy || !lines.length} submitLabel={t('stk.sendRequest')} onSubmit={send}>
    <p className="small muted">{t('ins.requestHint')}</p><ErrorText error={err} />
    <div className="list">{item.rows.map((r) => <label key={String(r._key)} className="li"><span className="grow"><b>{show(col, r.name, lang)}</b> <bdi className="cap muted">{r.sku as string}</bdi><div className="cap muted">{r.supplier as string}{r.pack ? <> · <bdi>{r.pack as string}</bdi></> : null}</div></span>
      <input className="input" style={{ width: 110 }} inputMode="decimal" aria-label={t('ins.qty')} value={qty[String(r._key)] ?? ''} onChange={(e) => setQty({ ...qty, [String(r._key)]: e.target.value.replace(/[^\d.]/g, '') })} /></label>)}</div></Dialog>
}

export default function Insights() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { can } = useAuth()
  const { branch, company } = useBranch()
  const { has } = useFeatures(branch?.id)
  const [open, setOpen] = useState<string[]>([])
  const [ask, setAsk] = useState<Item | null>(null)
  const where = company ? '' : `?branch_id=${branch?.id}`
  const q = useQuery({ queryKey: ['insights', where], enabled: company || !!branch, queryFn: () => api<{ as_of: string; items: Item[] }>(`/insights${where}`) })
  return <>
    <Head title={t('ins.title')} sub={t('ins.sub')}>{q.data && <span className="small muted">{t('ins.asOf')} <bdi>{when(q.data.as_of, lang)}</bdi></span>}</Head>
    <ErrorText error={q.error} />
    {q.isPending && !q.error && <div className="card empty">{t('app.loading')}</div>}
    {q.data?.items.length === 0 && <div className="card empty">{t('ins.none')}</div>}
    {q.data?.items.map((x) => {
      const all = open.includes(x.code)
      return <section key={x.code} className="card" style={{ marginBottom: 14 }}>
        <div className="row sb"><h2>{title(x, lang)} <span className={`pill ${x.level === 'urgent' ? 'bad' : x.level === 'look' ? 'warn' : 'mute'}`}>{t(`ins.l.${x.level}`)}</span>{x.nature && <> <span className="pill mute">{t(`ins.n.${x.nature}`)}</span></>}</h2>
          <div className="row">{x.code === 'reorder' && has('purchase_orders') && can('inventory.order') && !company && <button type="button" className="btn sm primary" onClick={() => setAsk(x)}><Icon name="cart-plus" />{t('ins.request')}</button>}
            {x.report && <Link className="btn sm" to={`/reports/retail?r=${x.report}`}>{t('ins.report')}</Link>}</div></div>
        <p className="small muted">{title({ ar: x.why_ar, en: x.why_en }, lang)}</p>
        <DataTable cols={x.columns} rows={all ? x.rows : x.rows.slice(0, FIRST)} />
        {x.rows.length > FIRST && <button type="button" className="btn sm ghost" style={{ marginTop: 8 }} onClick={() => setOpen(all ? open.filter((c) => c !== x.code) : [...open, x.code])}>{all ? t('ins.less') : t('ins.more', { n: x.rows.length })}</button>}
        {all && x.count > x.rows.length && <span className="small muted"> {t('ins.first', { n: x.rows.length, all: x.count })}</span>}
      </section>
    })}
    {ask && <RequestDialog item={ask} onClose={() => setAsk(null)} />}</>
}
