/** Work given to the people on the floor; they see it and close it on the handheld app or here. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { Pager, PlaceSelect, useWarehouses, when, type Page } from './common'

type Task = { id: number; kind: string; title: string; note: string; status: 'open' | 'done' | 'cancelled'; due_on: string | null; late: boolean; place: string; assigned_to: number | null; assigned_name: string
  mine: boolean; document: string; by: string; at: string; result: string; closed_by: string; closed_at: string | null }
type Form = { kind: string; title: string; note: string; warehouse: string; assigned_to: string; due_on: string; doc: string }
const KINDS = ['count', 'receive', 'transfer', 'expiry', 'shelf', 'other']
const EMPTY: Form = { kind: 'count', title: '', note: '', warehouse: '', assigned_to: '', due_on: '', doc: '' }
/** Which open documents a task of this kind can point at. */
const DOCS: Record<string, { url: string; field: string; feature: string }> = {
  count: { url: '/stock/counts?status=open', field: 'count_id', feature: 'stocktaking' }, receive: { url: '/purchasing/orders?status=approved,partial', field: 'order_id', feature: 'purchase_orders' },
  transfer: { url: '/stock/transfers?status=open', field: 'transfer_id', feature: 'stock_transfers' } }

export function Tasks({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const { has } = useFeatures(branch.id)
  const toast = useToast()
  const boss = can('inventory.count.approve')
  const [status, setStatus] = useState('open')
  const [page, setPage] = useState(1)
  const [form, setForm] = useState<Form | null>(null)
  const [close, setClose] = useState<{ task: Task; action: 'done' | 'cancel'; result: string } | null>(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const list = useQuery({ queryKey: ['stock-tasks', branch.id, status, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Task>>(`/stock/tasks?all=1&branch_id=${branch.id}&status=${status}&page=${page}`) })
  const warehouses = useWarehouses(branch.id, !!form && has('warehouses'))
  const people = useQuery({ queryKey: ['task-people', branch.id, form?.warehouse], enabled: !!form, queryFn: () => api<{ id: number; name: string }[]>(`/stock/tasks/people?branch_id=${branch.id}&warehouse_id=${form!.warehouse}`) })
  const src = form && DOCS[form.kind] && has(DOCS[form.kind].feature) ? DOCS[form.kind] : null
  const docs = useQuery({ queryKey: ['task-docs', branch.id, src?.url], enabled: !!src, queryFn: () => api<Page<{ id: number; number: string }>>(`${src!.url}&branch_id=${branch.id}`) })
  const done = () => { setIdem(crypto.randomUUID()); setForm(null); setClose(null); toast(t('common.saved')) }
  const save = useSave<Task>([['stock-tasks']], done)
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{['open', 'done', 'cancelled'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => { setStatus(s); setPage(1) }}>{t(`task.st.${s}`)}</button>)}</div><span className="grow" />
      {boss && <button className="btn primary" onClick={() => { save.reset(); setForm(EMPTY) }}><Icon name="plus" />{t('task.new')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="list">{list.data?.results.map((x) => <div className="li" key={x.id}><span className="grow"><b>{x.title}</b> <span className="pill mute">{t(`task.kind.${x.kind}`)}</span>{x.late && <> <span className="pill bad">{t('task.late')}</span></>}
      <div className="small muted">{[x.assigned_name || t('task.anyone'), x.place || t('stk.floor'), x.document, x.due_on && t('task.dueOn', { d: x.due_on })].filter(Boolean).join(' · ')}</div>
      {x.note && <div className="small">{x.note}</div>}
      {x.closed_at && <div className="small muted">{x.closed_by} · {when(x.closed_at, i18n.language)}{x.result && ` · ${x.result}`}</div>}</span>
      {x.status === 'open' && (boss || x.mine || !x.assigned_to) && <button className="btn sm" onClick={() => { save.reset(); setClose({ task: x, action: 'done', result: '' }) }}><Icon name="check" />{t('task.finish')}</button>}
      {x.status === 'open' && boss && <button className="btn ghost sm danger" onClick={() => { save.reset(); setClose({ task: x, action: 'cancel', result: '' }) }}>{t('task.cancel')}</button>}</div>)}
      {!list.data?.results.length && <p className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</p>}</div>
    <Pager page={list.data} onPage={setPage} />

    <Dialog open={!!form} title={t('task.new')} onClose={() => setForm(null)} busy={save.busy || !form?.title.trim()}
      onSubmit={() => save.save({ path: '/stock/tasks', idempotencyKey: idem, body: { branch_id: branch.id, warehouse_id: Number(form!.warehouse) || null, kind: form!.kind, title: form!.title, note: form!.note,
        assigned_to: Number(form!.assigned_to) || null, due_on: form!.due_on || null, ...(src && form!.doc ? { [src.field]: Number(form!.doc) } : {}) } })}>
      {form && <>
        <label className="field">{t('task.what')}<select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value, doc: '' })}>{KINDS.map((k) => <option key={k} value={k}>{t(`task.kind.${k}`)}</option>)}</select></label>
        <label className="field">{t('task.title')}<input className="input" required maxLength={120} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
        {src && !!docs.data?.results.length && <label className="field">{t('task.document')}<select className="input" value={form.doc} onChange={(e) => setForm({ ...form, doc: e.target.value })}><option value="">—</option>
          {docs.data.results.map((d) => <option key={d.id} value={d.id}>{d.number}</option>)}</select></label>}
        {has('warehouses') && <PlaceSelect label={t('stk.place')} value={form.warehouse} warehouses={warehouses.data} onChange={(warehouse) => setForm({ ...form, warehouse, assigned_to: '' })} />}
        <div className="two"><label className="field">{t('task.who')}<select className="input" value={form.assigned_to} onChange={(e) => setForm({ ...form, assigned_to: e.target.value })}><option value="">{t('task.anyone')}</option>
          {people.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="field">{t('task.due')}<input className="input" type="date" value={form.due_on} onChange={(e) => setForm({ ...form, due_on: e.target.value })} /></label></div>
        <label className="field">{t('cust.notes')}<input className="input" maxLength={500} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
        <ErrorText error={save.error} /></>}
    </Dialog>
    <Dialog open={!!close} title={close ? `${t(close.action === 'done' ? 'task.finish' : 'task.cancel')}: ${close.task.title}` : ''} onClose={() => setClose(null)} busy={save.busy}
      onSubmit={() => save.save({ path: `/stock/tasks/${close!.task.id}/${close!.action}`, idempotencyKey: idem, body: { result: close!.result } })}>
      {close && <><label className="field">{t('task.result')}<input className="input" maxLength={300} value={close.result} onChange={(e) => setClose({ ...close, result: e.target.value })} /></label><ErrorText error={save.error} /></>}
    </Dialog>
  </>
}
