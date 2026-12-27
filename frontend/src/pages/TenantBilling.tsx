import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type BillLine, type Billing, type Extra } from '../api/client'
import { BillLines } from '../components/BillLines'
import { ErrorText } from '../components/ErrorText'
import { Icon, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { useSave } from '../components/hooks'

type Bill = { amount: string; lines: BillLine[] }
const KINDS: Extra[] = ['branches', 'registers', 'pda']

/** How a company pays and what it buys on top of its plan. The server works out every amount; nothing is added up here. */
export function TenantBilling({ tenantId, reason }: { tenantId: number; reason: string }) {
  const q = useQuery({ queryKey: ['tbilling', tenantId], queryFn: () => api<Billing>(`/platform/tenants/${tenantId}/billing`) })
  if (q.isError) return <ErrorText error={q.error} />
  if (!q.data || (!q.data.yearly_months && !KINDS.some((k) => q.data.prices[k] !== null))) return null    // a plan with nothing to choose
  return <Form key={JSON.stringify(q.data)} b={q.data} tenantId={tenantId} reason={reason} />
}

function Form({ b, tenantId, reason }: { b: Billing; tenantId: number; reason: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const [cycle, setCycle] = useState(b.cycle)
  const [n, setN] = useState<Record<Extra, string>>({ branches: String(b.extras.branches), registers: String(b.extras.registers), pda: String(b.extras.pda) })
  const extras = Object.fromEntries(KINDS.filter((k) => b.prices[k] !== null).map((k) => [k, Number(n[k] || 0)]))
  const changed = cycle !== b.cycle || KINDS.some((k) => Number(n[k] || 0) !== b.extras[k])
  const path = `/platform/tenants/${tenantId}/billing`
  const pre = useQuery({ enabled: changed, retry: false, queryKey: ['tbilling-pre', tenantId, cycle, extras],
    queryFn: () => api<{ now: Bill; next: Bill }>(path, { method: 'PUT', body: { cycle, extras, preview: true } }) })
  const s = useSave<Billing>([['tbilling', tenantId], ['pinv'], ['pdash'], ['tenants']], () => toast(t('common.saved')))
  const next = changed ? pre.data?.next : b.next_invoice
  const now = changed ? pre.data?.now : undefined
  return <>
    <h3>{t('bill.title')}</h3>
    {b.yearly_months > 0 && <label className="field">{t('bill.cycle')}<select className="input" value={cycle} onChange={(e) => setCycle(e.target.value as Billing['cycle'])}>
      <option value="monthly">{t('bill.monthly')}</option><option value="yearly">{t('bill.yearly', { n: b.yearly_months })}</option></select>
      {cycle !== b.cycle && <small className="muted">{t('bill.cycleNote')}</small>}</label>}
    <div className="two">{KINDS.map((k) => <label className="field" key={k}>{t(`bill.${k}`)}
      <input className="input" type="number" min={0} disabled={b.prices[k] === null} value={n[k]} onChange={(e) => setN({ ...n, [k]: e.target.value })} />
      <small className="muted">{b.prices[k] === null ? t('bill.included') : t('bill.each', { v: formatKWD(b.prices[k], lang) })}{k === 'pda' && b.prices[k] !== null && <> · {t('bill.pdaNote')}</>}</small></label>)}</div>
    {KINDS.some((k) => Number(n[k] || 0) < b.extras[k]) && <div className="notice"><Icon name="info" />{t('bill.cutNote')}</div>}
    {now && <div className="notice info"><Icon name="info" /><div><b>{Number(now.amount) > 0 ? <>{t('bill.now')}: <bdi>{formatKWD(now.amount, lang)}</bdi></> : t('bill.nothingNow')}</b>
      {now.lines[0]?.days !== undefined && <div className="small">{t('bill.nowNote', { n: now.lines[0].days })}</div>}<BillLines lines={now.lines} /></div></div>}
    {next && <div className="small"><b>{t('bill.next')}: <bdi>{formatKWD(next.amount, lang)}</bdi></b> · <bdi>{b.current_period_end}</bdi><BillLines lines={next.lines} /></div>}
    <ErrorText error={s.error ?? (changed ? pre.error : null)} />
    <button type="button" className="btn" style={{ marginTop: 8 }} disabled={!changed || !reason.trim() || s.busy || !pre.data}
      onClick={() => s.save({ path, method: 'PUT', body: { cycle, extras, reason } })}>{t('bill.save')}</button>
    {changed && <div className="notice"><Icon name="alert" />{t('bill.unsaved')}</div>}
  </>
}
