/** After the goods came in: sending some back, and adding freight, customs … to what they cost. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useBuyingSettings } from '../stock/settings'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import { batchBody, Pager, TrackOut, type BatchRow, type Page } from '../stock/common'
import { SupplierPick, type Named } from './common'

type Grn = { id: number; number: string; supplier_name: string; received_on: string; total: string; bill: { id: number; supplier_ref: string; balance: string } | null }
type Receipt = { id: number; number: string; warehouse_id: number | null; warehouse: string | null; supplier: string; bill: { supplier_ref: string } | null
  lines: (Named & { id: number; qty: string; returned: string; left: string; line_total: string })[] }
type Note = { id: number; number: string; receipt: string; supplier_id: number; supplier: string; returned_on: string; total: string; reason: string; by: string; before_bill: boolean; open: string
  lines: (Named & { qty: string; amount: string })[]; applied: { bill: string; amount: string; on: string }[]; refunds: { method: string; reference: string; amount: string; on: string }[] }
type Landed = { id: number; number: string; kind: string; method: string; supplier: string; supplier_ref: string; amount: string; on: string; bill_id: number; balance: string; receipts: string[]; to_stock: string; lines: (Named & { amount: string; to_stock: string })[] }

function useReceipts(branch: number, q: string) {
  return useQuery({ queryKey: ['receipts', 'find', branch, q], placeholderData: keepPreviousData, queryFn: () => api<Grn[]>(`/inventory/receipts?branch_id=${branch}&q=${encodeURIComponent(q)}`) }).data ?? []
}

export function Returns({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [page, setPage] = useState(1)
  const [make, setMake] = useState(false)
  const [note, setNote] = useState<Note | null>(null)
  const list = useQuery({ queryKey: ['debit-notes', branch.id, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Note>>(`/purchasing/returns?branch_id=${branch.id}&page=${page}`) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><span className="grow small muted">{t('pur.returnHelp')}</span>{can('inventory.purchase') && <button className="btn primary" onClick={() => setMake(true)}><Icon name="truck" />{t('pur.newReturn')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.supplier')}</th><th>{t('pur.receipt')}</th><th>{t('book.reason')}</th><th className="n">{t('inv2.value')}</th><th className="n">{t('pur.openCredit')}</th></tr></thead>
      <tbody>{list.data?.results.map((d) => <tr key={d.id} className="click" onClick={() => setNote(d)}><td className="num">{d.number}</td><td>{d.supplier}</td><td className="num">{d.receipt}</td><td className="small">{d.reason}</td><td className="n money">{formatKWD(d.total, lang)}</td>
        <td className="n money">{Number(d.open) > 0 ? <span className="pill warn">{formatKWD(d.open, lang)}</span> : '—'}</td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {make && <NewReturn branch={branch} onClose={() => setMake(false)} />}
    {note && <DebitNote key={note.id} note={note} branch={branch} onClose={() => setNote(null)} />}
  </>
}

function NewReturn({ branch, onClose }: { branch: Branch; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const [q, setQ] = useState('')
  const [id, setId] = useState<number | null>(null)
  const [got, setGot] = useState<Record<number, { qty?: string; batches?: BatchRow[]; serials?: string[] }>>({})
  const [reason, setReason] = useState('')
  const [idem] = useState(() => crypto.randomUUID())
  const rows = useReceipts(branch.id, q)
  const one = useQuery({ queryKey: ['receipts', 'one', id], enabled: !!id, queryFn: () => api<Receipt>(`/purchasing/receipts/${id}`) })
  const save = useSave<Note>([['debit-notes'], ['receipts'], ['stock-levels'], ['batches'], ['serials'], ['payables']], (d) => { toast(t('pur.returned', { n: d.number })); onClose() })
  const r = one.data, lines = r?.lines.filter((l) => Number(got[l.id]?.qty) > 0) ?? []
  return <Dialog open wide title={t('pur.newReturn')} onClose={onClose} busy={save.busy || !lines.length} submitLabel={r ? t('pur.sendBack') : undefined}
    onSubmit={r ? () => save.save({ path: '/purchasing/returns', idempotencyKey: idem, body: { receipt_id: r.id, warehouse_id: r.warehouse_id, reason, lines: lines.map((l) => { const x = got[l.id]; return { line_id: l.id, qty: x.qty, batches: x.batches?.length ? batchBody(l, x.batches, x.qty!) : [], serials: x.serials ?? [] } }) } }) : undefined}>
    {!r ? <><input className="input" type="search" autoFocus placeholder={t('pur.findReceipt')} aria-label={t('pur.findReceipt')} value={q} onChange={(e) => setQ(e.target.value)} /><ErrorText error={one.error} />
      <div className="list">{rows.map((g) => <button type="button" key={g.id} className="li btn ghost" style={{ textAlign: 'start' }} onClick={() => setId(g.id)}><span className="grow"><b><bdi>{g.number}</bdi></b> · {g.supplier_name} <span className="cap muted">{g.bill?.supplier_ref}</span></span><bdi className="small muted">{g.received_on}</bdi><span className="money">{formatKWD(g.total, lang)}</span></button>)}
        {!rows.length && <p className="empty">{t('common.empty')}</p>}</div></>
      : <><div className="row sb"><b><bdi>{r.number}</bdi> · {r.supplier}</b><button type="button" className="btn sm ghost" onClick={() => { setId(null); setGot({}) }}>{t('common.change')}</button></div>
        <div className="notice info">{t(r.bill ? 'pur.afterBill' : 'pur.beforeBill')}</div>
        <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('pur.arrived')}</th><th className="n">{t('pur.returnedBefore')}</th><th className="n">{t('pur.returnNow')}</th></tr></thead>
          <tbody>{r.lines.map((l) => { const x = got[l.id] ?? {}; return <tr key={l.id}><td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi>
            {Number(x.qty) > 0 && <TrackOut hint={t('pur.ownBatch')} product={l} productId={l.product_id} branch={branch.id} warehouse={String(r.warehouse_id ?? '')} qty={x.qty!} batches={x.batches ?? []} serials={x.serials ?? []} onChange={(v) => setGot((y) => ({ ...y, [l.id]: { ...y[l.id], ...v } }))} />}</td>
            <td className="n"><bdi>{l.qty}</bdi></td><td className="n"><bdi>{l.returned}</bdi></td><td className="n"><input className="input" dir="ltr" inputMode="decimal" placeholder="0" style={{ width: 80 }} disabled={Number(l.left) <= 0} aria-label={t('pur.returnNow')} value={x.qty ?? ''} onChange={(e) => setGot((y) => ({ ...y, [l.id]: { ...y[l.id], qty: e.target.value } }))} /></td></tr> })}</tbody></table></div>
        <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></label><ErrorText error={save.error} /></>}
  </Dialog>
}

function DebitNote({ note, branch, onClose }: { note: Note; branch: Branch; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [d, setD] = useState(note)
  const [how, setHow] = useState('bill')
  const [f, setF] = useState<{ bill: string; amount: string; reference: string; bank_id?: number | null }>({ bill: '', amount: note.open, reference: '' })
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const bills = useReceipts(branch.id, note.supplier).filter((g) => g.supplier_name === note.supplier && g.bill && Number(g.bill.balance) > 0)
  const save = useSave<Note>([['debit-notes'], ['receipts'], ['payables']], (x) => { toast(t('common.saved')); setD(x); setF({ bill: '', amount: x.open, reference: '' }); setIdem(crypto.randomUUID()) })
  const act = Number(d.open) > 0 && can('inventory.purchase')
  return <Dialog open title={d.number} onClose={onClose} busy={save.busy || (how === 'bill' && !f.bill)} submitLabel={act ? t(how === 'bill' ? 'pur.useOnBill' : 'pur.gotBack') : undefined}
    onSubmit={act ? () => save.save(how === 'bill' ? { path: `/purchasing/returns/${d.id}/apply`, idempotencyKey: idem, body: { bill_id: Number(f.bill), amount: f.amount } } : { path: `/purchasing/returns/${d.id}/refund`, idempotencyKey: idem, body: { method: how, amount: f.amount, reference: f.reference, bank_id: f.bank_id } }) : undefined}>
    <div className="row sb"><b>{d.supplier}</b><b className="money">{formatKWD(d.total, lang)}</b></div><div className="small muted">{d.by} · <bdi>{d.returned_on}</bdi> · <bdi>{d.receipt}</bdi> · {d.reason}</div>
    <div className="list">{d.lines.map((l) => <div className="li" key={l.product_id}><span className="grow">{nameOf(l, lang)} ×<bdi>{l.qty}</bdi></span><span className="money">{formatKWD(l.amount, lang)}</span></div>)}
      {d.applied.map((a, i) => <div className="li small muted" key={`a${i}`}><span className="grow">{t('pur.usedOn')} <bdi>{a.bill}</bdi></span><span className="money">{formatKWD(a.amount, lang)}</span></div>)}
      {d.refunds.map((a, i) => <div className="li small muted" key={`r${i}`}><span className="grow">{t(`pur.back.${a.method}`)} <bdi>{a.reference}</bdi></span><span className="money">{formatKWD(a.amount, lang)}</span></div>)}</div>
    {d.before_bill && <div className="notice info">{t('pur.beforeBill')}</div>}
    {act && <><div className="row sb"><b>{t('pur.openCredit')}</b><b className="money">{formatKWD(d.open, lang)}</b></div>
      <div className="seg">{['bill', 'transfer', 'cash'].map((h) => <button type="button" key={h} className={how === h ? 'on' : ''} onClick={() => setHow(h)}>{t(`pur.back.${h}`)}</button>)}</div>
      {how === 'bill' && <label className="field">{t('inv2.bill')}<select className="input" value={f.bill} onChange={(e) => { const b = bills.find((x) => String(x.bill!.id) === e.target.value); setF({ ...f, bill: e.target.value, amount: b && Number(b.bill!.balance) < Number(d.open) ? b.bill!.balance : d.open }) }}><option value="">—</option>{bills.map((g) => <option key={g.id} value={g.bill!.id}>{g.bill!.supplier_ref} · {formatKWD(g.bill!.balance, lang)}</option>)}</select></label>}
      <div className="two"><label className="field">{t('pur.amount')}<input className="input" dir="ltr" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required /></label>
        {how === 'transfer' && <label className="field">{t('pur.reference')}<input className="input" dir="ltr" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} required /></label>}</div>
      {how === 'transfer' && <BankPick entity={branch.legal_entity} value={f.bank_id} onChange={(bank_id) => setF({ ...f, bank_id })} />}</>}
    <ErrorText error={save.error} />
  </Dialog>
}

const KINDS = ['freight', 'customs', 'insurance', 'clearance', 'other']
export function LandedCosts({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [page, setPage] = useState(1)
  const [q, setQ] = useState('')
  const { has } = useFeatures(branch.id)
  const { settings } = useBuyingSettings()
  const papers = settings.invoice_approval && has('purchase_orders')
  const [form, setForm] = useState<{ receipts: Grn[]; supplier: string; ref: string; kind: string; method: string; amount: string; tax: string } | null>(null)
  const [view, setView] = useState<Landed | null>(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const rows = useReceipts(branch.id, q)
  const list = useQuery({ queryKey: ['landed', branch.id, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Landed>>(`/purchasing/landed-costs?branch_id=${branch.id}&page=${page}`) })
  const save = useSave<Landed>([['landed'], ['receipts'], ['stock-levels'], ['payables']], (c) => { toast(t('common.saved')); setForm(null); setIdem(crypto.randomUUID()); setView(c) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><span className="grow small muted">{t('pur.landedHelp')}</span>{can('inventory.purchase') && !papers && <button className="btn primary" onClick={() => { save.reset(); setForm({ receipts: [], supplier: '', ref: '', kind: 'freight', method: 'value', amount: '', tax: '' }) }}><Icon name="plus" />{t('pur.newLanded')}</button>}</div>
    {papers && <div className="notice info"><Icon name="info" />{t('bset.useInvoices')}</div>}
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.kind')}</th><th>{t('inv2.supplier')}</th><th>{t('pur.receipt')}</th><th className="n">{t('pur.amount')}</th><th className="n">{t('pur.toStock')}</th></tr></thead>
      <tbody>{list.data?.results.map((c) => <tr key={c.id} className="click" onClick={() => setView(c)}><td className="num">{c.number}</td><td>{t(`pur.kind.${c.kind}`)}</td><td>{c.supplier} <bdi className="cap muted">{c.supplier_ref}</bdi></td><td className="num">{c.receipts.join(' ')}</td><td className="n money">{formatKWD(c.amount, lang)}</td><td className="n money">{formatKWD(c.to_stock, lang)}</td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    <Dialog open={!!form} wide title={t('pur.newLanded')} onClose={() => setForm(null)} busy={save.busy || !form?.receipts.length}
      onSubmit={() => save.save({ path: '/purchasing/landed-costs', idempotencyKey: idem, body: { receipt_ids: form!.receipts.map((g) => g.id), supplier_id: Number(form!.supplier), supplier_ref: form!.ref, kind: form!.kind, method: form!.method, amount: form!.amount, tax: form!.tax || '0' } })}>
      {form && <><div className="field">{t('pur.whichReceipts')}<div className="row">{form.receipts.map((g) => <button type="button" key={g.id} className="pill good" onClick={() => setForm({ ...form, receipts: form.receipts.filter((x) => x !== g) })}><bdi>{g.number}</bdi> · {g.supplier_name} ×</button>)}</div>
        <input className="input" type="search" placeholder={t('pur.findReceipt')} aria-label={t('pur.findReceipt')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="list" style={{ maxHeight: 200, overflow: 'auto' }}>{rows.filter((g) => !form.receipts.some((x) => x.id === g.id)).slice(0, 20).map((g) => <button type="button" key={g.id} className="li btn ghost" style={{ textAlign: 'start' }} onClick={() => setForm({ ...form, receipts: [...form.receipts, g] })}><span className="grow"><bdi>{g.number}</bdi> · {g.supplier_name}</span><span className="money">{formatKWD(g.total, lang)}</span></button>)}</div>
        <div className="two"><label className="field">{t('inv2.kind')}<select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{KINDS.map((k) => <option key={k} value={k}>{t(`pur.kind.${k}`)}</option>)}</select></label><SupplierPick label={t('pur.carrier')} value={form.supplier} onChange={(v) => setForm({ ...form, supplier: v })} /></div>
        <div className="two"><label className="field">{t('pur.amount')}<input className="input" dir="ltr" inputMode="decimal" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} required /></label><label className="field">{t('inv2.supplierRef')}<input className="input" dir="ltr" value={form.ref} onChange={(e) => setForm({ ...form, ref: e.target.value })} required /></label></div>
        {has('tax') && <label className="field" style={{ maxWidth: 220 }}>{t('tax.inBill')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={form.tax} onChange={(e) => setForm({ ...form, tax: e.target.value })} /></label>}
        <label className="field">{t('pur.shareBy')}<select className="input" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}><option value="value">{t('pur.byValue')}</option><option value="qty">{t('pur.byQty')}</option></select></label><ErrorText error={save.error} /></>}
    </Dialog>
    {view && <LandedView cost={view} entity={branch.legal_entity} onClose={() => setView(null)} />}
  </>
}

function LandedView({ cost, entity, onClose }: { cost: Landed; entity: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [pay, setPay] = useState<{ method: string; reference: string; bank_id?: number | null }>({ method: 'transfer', reference: '' })
  const [idem] = useState(() => crypto.randomUUID())
  const save = useSave([['landed'], ['payables']], () => { toast(t('common.saved')); onClose() })
  const due = Number(cost.balance) > 0 && can('inventory.purchase')
  return <Dialog open title={cost.number} onClose={onClose} busy={save.busy} submitLabel={due ? t('inv2.pay') : undefined} onSubmit={due ? () => save.save({ path: `/inventory/bills/${cost.bill_id}/payments`, idempotencyKey: idem, body: { amount: cost.balance, ...pay } }) : undefined}>
    <div className="row sb"><b>{t(`pur.kind.${cost.kind}`)} · {cost.supplier}</b><b className="money">{formatKWD(cost.amount, lang)}</b></div>
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('pur.amount')}</th><th className="n">{t('pur.toStock')}</th></tr></thead><tbody>{cost.lines.map((l, i) => <tr key={i}><td>{nameOf(l, lang)}</td><td className="n money">{formatKWD(l.amount, lang)}</td><td className="n money">{formatKWD(l.to_stock, lang)}</td></tr>)}</tbody></table></div>
    <p className="small muted">{t('pur.toStockHelp')}</p>
    {due && <><div className="row sb"><span>{t('pur.balance')}</span><b className="money">{formatKWD(cost.balance, lang)}</b></div><div className="two"><label className="field">{t('inv2.howPaid')}<select className="input" value={pay.method} onChange={(e) => setPay({ ...pay, method: e.target.value })}>{['transfer', 'cash'].map((m) => <option key={m} value={m}>{t(`inv2.pay_${m}`)}</option>)}</select></label>
      {pay.method === 'transfer' && <label className="field">{t('pur.reference')}<input className="input" dir="ltr" value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} required /></label>}</div>
      {pay.method === 'transfer' && <BankPick entity={entity} value={pay.bank_id} onChange={(bank_id) => setPay({ ...pay, bank_id })} />}</>}
    <ErrorText error={save.error} />
  </Dialog>
}
