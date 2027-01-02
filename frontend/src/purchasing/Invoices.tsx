/** A supplier's invoice: written, its goods counted in, then approved for the books by somebody else, then paid.
 *  Shown amounts only: the server works out what is recorded, and the approver sends back the amount they saw. */
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ChangeEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, openFile, upload, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD, fromFils, safeFils } from '../money'
import type { RProduct } from '../pages/Products'
import { batchBody, Pager, PlaceSelect, ProductPick, scanned, TrackIn, useWarehouses, when, type BatchRow, type Page, type Scan, type Tracked } from '../stock/common'
import { receivingPlace } from '../stock/settings'
import { noEnter } from './BuyLines'
import { lineTotal, packed, paperTotal, plus, type Packed } from './buy'
import { costText, PackFields, PackNote, SupplierPick, type FullOrder, type Named, type Unit } from './common'

type Status = 'draft' | 'counting' | 'accounting' | 'partial' | 'approved' | 'closed' | 'cancelled'
type Row = { id: number; number: string; supplier_id: number; supplier: string; status: Status; supplier_ref: string; invoice_date: string | null; due_date: string | null; warehouse_id: number | null; total?: string; cash_to_check?: boolean; cash_problem_open?: boolean
  order: { id: number; number: string } | null }
type Step = { by: string; at: string } | null
type Line = Named & { id: number; unit_name: string; unit_factor: string; received: string
  order_line_id?: number | null; units?: Unit[]; qty?: string; base_qty?: string; unit_cost?: string; discount?: string; net?: string; billed?: string; dropped?: string; open?: string; claim?: string }
type Receipt = { id: number; number: string; received_on: string; total: string }
type PaperFile = { id: number; name: string; kind: string; by: string; at: string }
type Waiting = { amount: string; goods: string; delivery: string; tax: string; difference: string; posted_on: string | null; posting_problem: string | null; today_only: boolean
  receipts: { id: number; number: string; extra: boolean; received_value: string; lines: (Named & { line_id: number | null; kept: string; received_value: string; invoiced_value: string | null; difference: string })[] }[] }
/** What is missing after `lines` is kept from whoever only counts, until the count is done. */
type Full = Row & { version: number; note: string; reason: string; alone: boolean; amount_hidden: boolean; created: Step; sent: Step; counted: Step; approved: Step; lines: Line[]
  ref_note?: string; discount?: string; delivery?: string; tax?: string; balance?: string; far_prices?: { product: string; price: string; last: string }[]; waiting?: Waiting | null
  cash?: { problem: string | null; left: string; branch_left: string } | null; cash_paid?: { by: string; at: string; amount: string; checked: Step; problem: boolean; note: string; settled: Step; settled_note: string } | null
  receipts?: (Receipt & { extra: boolean })[]; files?: PaperFile[]; may_take?: Receipt[]; returns?: { id: number; number: string; returned_on: string; total: string; replaced: boolean; credit: string }[] }

type FormLine = Packed & { key: string; id?: number; order_line_id?: number | null; product_id: number; sku: string; name_ar: string; name_en: string; discount: string }
export type InvoiceForm = { id?: number; order_id?: number; supplier_id: string; warehouse_id?: string; supplier_ref: string; ref_note: string; invoice_date: string; due_date: string; discount: string; delivery: string
  tax: string; total: string; note: string; lines: FormLine[] }

const plain = (v?: string) => (v && Number(v) ? v.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') : '')
const formLine = (l: Omit<Line, 'received'>, order_line_id?: number | null): FormLine => ({ key: String(l.id), product_id: l.product_id, order_line_id, sku: l.sku, name_ar: l.name_ar, name_en: l.name_en, units: l.units ?? [],
  unit_id: String(l.units?.find((u) => l.unit_name && u.name_ar === l.unit_name && u.factor === l.unit_factor)?.id ?? ''), qty: l.qty ?? '', unit_cost: plain(l.unit_cost) || '0', piece_cost: '', discount: plain(l.discount) })
const emptyInvoice = (): InvoiceForm => ({ supplier_id: '', supplier_ref: '', ref_note: '', invoice_date: '', due_date: '', discount: '', delivery: '', tax: '', total: '', note: '', lines: [] })
/** An order's invoice starts as the order; whoever writes it types what the paper says. */
export const fromOrder = (o: FullOrder): InvoiceForm => ({ ...emptyInvoice(), order_id: o.id, supplier_id: String(o.supplier_id), warehouse_id: String(o.warehouse_id ?? ''), discount: plain(o.discount), lines: o.lines.map((l) => formLine(l, l.id)) })
const fromInvoice = (i: Full): InvoiceForm => ({ id: i.id, order_id: i.order?.id, supplier_id: String(i.supplier_id), warehouse_id: String(i.warehouse_id ?? ''), supplier_ref: i.supplier_ref, ref_note: i.ref_note ?? '', invoice_date: i.invoice_date ?? '',
  due_date: i.due_date ?? '', discount: plain(i.discount), delivery: plain(i.delivery), tax: plain(i.tax), total: plain(i.total), note: i.note, lines: i.lines.map((l) => ({ ...formLine(l, l.order_line_id), id: l.id })) })

const FILTER = { open: 'draft,counting,accounting,partial', count: 'counting', approve: 'accounting', cash: '&cash=open', done: 'approved,closed,cancelled' }
const TONE: Record<Status, string> = { draft: 'mute', counting: 'info', accounting: 'info', partial: 'warn', approved: 'good', closed: 'mute', cancelled: 'mute' }

/** Paid at the door is not approved: nobody has looked at it yet. */
function Stands({ i }: { i: Row }) {
  const { t } = useTranslation()
  return <span className="row" style={{ gap: 4 }}>{!((i.cash_to_check || i.cash_problem_open) && i.status === 'approved') && <span className={`pill ${TONE[i.status]}`}>{t(`pinv.st.${i.status}`)}</span>}
    {i.cash_to_check && <span className="pill warn">{t('pinv.cashToCheck')}</span>}{i.cash_problem_open && <span className="pill bad">{t('pinv.cashBad')}</span>}</span>
}

export function Invoices({ branch, start, onStarted }: { branch: Branch; start: InvoiceForm | null; onStarted: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [show, setShow] = useState<keyof typeof FILTER>('open')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [form, setForm] = useState<InvoiceForm | null>(null)
  useEffect(() => { if (start) { setForm(start); onStarted() } }, [start, onStarted])
  const list = useQuery({ queryKey: ['supplier-invoices', branch.id, show, q, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Row>>(`/purchasing/invoices?branch_id=${branch.id}${show === 'cash' ? FILTER.cash : `&status=${FILTER[show]}`}&q=${encodeURIComponent(q)}&page=${page}`) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{(['open', 'count', 'approve', 'cash', 'done'] as const).map((s) => <button key={s} className={show === s ? 'on' : ''} onClick={() => { setShow(s); setPage(1) }}>{t(`pinv.show.${s}`)}</button>)}</div>
      <input className="input grow" type="search" style={{ maxWidth: 260 }} placeholder={t('pinv.find')} aria-label={t('pinv.find')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} /><span className="grow" />
      {(can('inventory.order') || can('inventory.purchase')) && <button className="btn primary" onClick={() => setForm(emptyInvoice())}><Icon name="plus" />{t('pinv.new')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.supplier')}</th><th>{t('inv2.supplierRef')}</th><th>{t('pinv.date')}</th><th className="n">{t('pur.total')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((i) => <tr key={i.id} className="click" onClick={() => setId(i.id)}><td className="num">{i.number}</td><td>{i.supplier}</td><td className="num">{i.supplier_ref || '—'}</td>
        <td>{i.invoice_date ? <bdi>{i.invoice_date}</bdi> : '—'}</td><td className="n money">{i.total === undefined ? '—' : formatKWD(i.total, lang)}</td><td><Stands i={i} /></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {form && <InvoiceEdit branch={branch} form={form} onClose={() => setForm(null)} onSaved={(i) => { setForm(null); setId(i.id) }} />}
    {id && <InvoiceView key={id} id={id} branch={branch} onClose={() => setId(null)} onEdit={(f) => { setId(null); setForm(f) }} />}
  </>
}

function InvoiceEdit({ branch, form, onClose, onSaved }: { branch: Branch; form: InvoiceForm; onClose: () => void; onSaved: (i: Full) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const { has } = useFeatures(branch.id)
  const houses = useWarehouses(branch.id)
  const [f, setF] = useState(form)
  const [idem] = useState(() => crypto.randomUUID())
  const [file, setFile] = useState<File | null>(null)
  // the draft is saved whatever happens to its picture; it can be attached again from the invoice itself
  const save = useSave<Full>([['supplier-invoices']], async (i) => { if (file) await sendPaper(i.id, file).then(() => toast(t('common.saved')), () => toast(t('pinv.attachFailed'))); else toast(t('common.saved')); onSaved(i) })
  const set = (key: string, v: Partial<FormLine>) => setF((x) => ({ ...x, lines: x.lines.map((l) => (l.key === key ? { ...l, ...v } : l)) }))
  const add = (p: RProduct, scan?: Scan) => setF((x) => { const n = packed(p, scan), have = x.lines.find((l) => l.product_id === p.id && l.unit_id === n.unit_id)
    return { ...x, lines: have ? x.lines.map((l) => (l === have ? { ...l, qty: plus(l.qty, n.qty) } : l)) : [...x.lines, { ...n, key: crypto.randomUUID(), product_id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, discount: '' }] } })
  const into = f.warehouse_id ?? receivingPlace(houses.data)
  const sum = paperTotal(f.lines, f), off = f.total.trim() ? safeFils(f.total) - sum : 0n
  const body = { supplier_id: Number(f.supplier_id), warehouse_id: Number(into) || null, supplier_ref: f.supplier_ref, ref_note: f.ref_note, invoice_date: f.invoice_date || null, due_date: f.due_date || null, discount: f.discount || '0', delivery: f.delivery || '0',
    tax: f.tax || '0', total: f.total || '0', note: f.note, lines: f.lines.map((l) => ({ ...(l.id ? { id: l.id } : {}), product_id: l.product_id, order_line_id: l.order_line_id ?? null, unit_id: Number(l.unit_id) || null, qty: l.qty, unit_cost: l.unit_cost, discount: l.discount || '0' })) }
  const cash = (k: 'discount' | 'delivery' | 'tax' | 'total', label: string, must = false) => <label className="field">{label}<input className="input" dir="ltr" inputMode="decimal" pattern="[0-9]+([.][0-9]{1,3})?" placeholder="0.000" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value.trim() })} required={must} /></label>
  return <Dialog open wide title={t(f.id ? 'pinv.edit' : 'pinv.new')} onClose={onClose} busy={save.busy || !f.lines.length} submitLabel={t('pur.saveDraft')}
    onSubmit={() => save.save(f.id ? { path: `/purchasing/invoices/${f.id}`, method: 'PUT', body } : { path: '/purchasing/invoices', idempotencyKey: idem, body: { ...body, branch_id: branch.id, order_id: f.order_id ?? null } })}>
    <div className="two"><SupplierPick value={f.supplier_id} onChange={(v) => setF({ ...f, supplier_id: v })} />
      <label className="field">{t('inv2.supplierRef')}<input className="input" dir="ltr" maxLength={60} value={f.supplier_ref} onChange={(e) => setF({ ...f, supplier_ref: e.target.value })} required /></label></div>
    <div className="two"><label className="field">{t('pinv.date')}<input className="input" type="date" value={f.invoice_date} onChange={(e) => setF({ ...f, invoice_date: e.target.value })} required /></label>
      <label className="field">{t('inv2.due')}<input className="input" type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></label></div>
    {!!houses.data?.length && <PlaceSelect label={t('pur.receiveInto')} value={into} onChange={(v) => setF({ ...f, warehouse_id: v })} warehouses={houses.data} />}
    <ProductPick branch={branch.id} onPick={add} />
    <div className="list" onKeyDown={noEnter}>{f.lines.map((l) => <div className="li pack" key={l.key}>
      <span className="grow" style={{ minWidth: 150 }}><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi><PackNote line={l} /></span>
      <PackFields line={l} onChange={(v) => set(l.key, v)} />
      <label className="cap muted">{t('pur.discount')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0" style={{ width: 80 }} value={l.discount} onChange={(e) => set(l.key, { discount: e.target.value })} /></label>
      <span className="money" style={{ minWidth: 80 }}>{formatKWD(safeFils(lineTotal(l)) - safeFils(l.discount), lang)}</span>
      <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => setF((x) => ({ ...x, lines: x.lines.filter((y) => y.key !== l.key) }))}><Icon name="close" /></button></div>)}
      {!f.lines.length && <p className="small muted">{t('pur.scanFirst')}</p>}</div>
    <div className="two">{cash('discount', t('pinv.discount'))}{cash('delivery', t('pinv.delivery'))}</div>
    <div className="two">{(has('tax') || !!f.tax) && cash('tax', t('pinv.tax'))}{cash('total', t('pinv.printed'), true)}</div>
    <div className="row sb"><b>{t('pinv.computed')}</b><b className="money">{formatKWD(sum, lang)}</b></div>
    {off !== 0n && <div className="notice" role="status">{t('pinv.off', { v: formatKWD(off < 0n ? -off : off, lang) })}</div>}
    <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
    <details open={!!f.ref_note}><summary className="small muted">{t('pinv.refNote')}</summary><label className="field"><span className="cap muted">{t('pinv.refNoteHelp')}</span><input className="input" maxLength={200} aria-label={t('pinv.refNote')} value={f.ref_note} onChange={(e) => setF({ ...f, ref_note: e.target.value })} /></label></details>
    {!f.id && <label className="field">{t('pinv.paper')}<input className="input" type="file" accept={PAPER} onChange={(e) => setFile(e.target.files?.[0] ?? null)} /><span className="cap muted">{t('pinv.paperHelp')}</span></label>}
    <ErrorText error={save.error} />
  </Dialog>
}

type Mode = '' | 'count' | 'approve' | 'pay' | 'send-back' | 'cancel' | 'take-receipt' | 'replacement' | 'drop-claim' | 'cash' | 'cash-problem' | 'cash-settled'
const sendPaper = (id: number, f: File) => { const body = new FormData(); body.append('file', f); return upload<Full>(`/purchasing/invoices/${id}/files`, body) }
const PAPER = 'image/jpeg,image/png,image/webp,application/pdf'

/** The supplier's paper as it is: pictures and PDFs. They open through the signed-in session only. */
function Papers({ i, add, remove }: { i: Full; add: boolean; remove: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const run = async (job: () => Promise<unknown>) => { setBusy(true); setError(null); try { await job(); await qc.invalidateQueries({ queryKey: ['supplier-invoices'] }) } catch (e) { setError(e) } finally { setBusy(false) } }
  const pick = (e: ChangeEvent<HTMLInputElement>) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void run(() => sendPaper(i.id, f)) }
  const files = i.files ?? []
  if (!files.length && !add) return null
  return <div className="row" style={{ flexWrap: 'wrap' }}>
    {files.map((f) => <span className="row" key={f.id} style={{ gap: 2 }}><button type="button" className="btn sm" title={`${f.by} · ${f.name}`} onClick={() => openFile(`/purchasing/invoices/${i.id}/files/${f.id}`).catch(setError)}><Icon name="file" /><bdi style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.name}</bdi></button>
      {remove && <button type="button" className="btn ghost sm danger" disabled={busy} aria-label={`${t('till.remove')} ${f.name}`} onClick={() => void run(() => api(`/purchasing/invoices/${i.id}/files/${f.id}`, { method: 'DELETE' }))}><Icon name="close" /></button>}</span>)}
    {add && <label className="btn sm"><Icon name="plus" />{t(busy ? 'pinv.sending' : 'pinv.attach')}<input type="file" hidden accept={PAPER} disabled={busy} onChange={pick} /></label>}
    <ErrorText error={error} /></div>
}

const PICKS = { 'take-receipt': 'pinv.pickReceipt', replacement: 'pinv.pickReturn', 'drop-claim': 'pinv.pickLine' }

function InvoiceView({ id, branch, onClose, onEdit }: { id: number; branch: Branch; onClose: () => void; onEdit: (f: InvoiceForm) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const q = useQuery({ queryKey: ['supplier-invoices', 'one', id], queryFn: () => api<Full>(`/purchasing/invoices/${id}`) })
  const [mode, setMode] = useState<Mode>('')
  const [reason, setReason] = useState('')
  const [pick, setPick] = useState('')
  const [sure, setSure] = useState(false)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const save = useSave<Full>([['supplier-invoices'], ['orders'], ['stock-levels'], ['receipts'], ['batches'], ['serials'], ['payables']], () => { toast(t('common.saved')); setIdem(crypto.randomUUID()); open('') })
  const open = (m: Mode) => { setMode(m); setReason(''); setPick(''); setSure(false); save.reset() }
  const i = q.data
  if (!i) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  const post = (action: string, body: object = {}) => save.save({ path: `/purchasing/invoices/${id}/${action}`, idempotencyKey: idem, body })
  const part = { i, branch, busy: save.busy, error: save.error, post, onBack: () => open('') }
  if (mode === 'count') return <Count {...part} />
  if (mode === 'approve' && i.waiting) return <Approve key={i.version} {...part} w={i.waiting} />
  if (mode === 'pay') return <PayForm {...part} />
  if (mode === 'cash' && i.cash && i.waiting) return <CashForm {...part} />

  const buys = can('inventory.purchase'), books = can('inventory.bill.approve'), write = !i.amount_hidden && (can('inventory.order') || buys)
  const far = i.far_prices ?? [], missing = i.lines.filter((l) => Number(l.open) > 0), returns = (i.returns ?? []).filter((r) => !r.replaced), takes = i.may_take ?? []
  const options = mode === 'take-receipt' ? takes.map((r) => ({ id: r.id, text: `${r.number} · ${r.received_on} · ${formatKWD(r.total, lang)}` })) : mode === 'replacement' ? returns.map((r) => ({ id: r.id, text: `${r.number} · ${r.returned_on} · ${formatKWD(r.total, lang)}` }))
    : missing.map((l) => ({ id: l.id, text: `${nameOf(l, lang)} · ${l.open} ${l.unit}` }))
  const picks = mode in PICKS, why = mode === 'send-back' || mode === 'cancel' || mode === 'drop-claim' || mode === 'cash-problem' || mode === 'cash-settled'
  const field = { 'take-receipt': 'receipt_id', replacement: 'return_id', 'drop-claim': 'line_id' }[mode as keyof typeof PICKS]
  const sends = i.status === 'draft' && write
  const main = mode ? { label: t(`pinv.do.${mode}`), run: () => post(mode, { ...(why ? { reason } : {}), ...(picks ? { [field]: Number(pick) } : {}) }) } : sends ? { label: t('pinv.do.send'), run: () => post('send', { confirm_prices: sure }) } : null
  return <Dialog open wide title={i.number} onClose={onClose} busy={save.busy} submitLabel={main?.label} onSubmit={main?.run}>
    <div className="row sb"><span><b>{i.supplier}</b> <bdi className="muted">{i.supplier_ref}</bdi> {i.invoice_date && <bdi className="small muted">{i.invoice_date}</bdi>}</span><Stands i={i} /></div>
    <div className="row small muted">{(['created', 'sent', 'counted', 'approved'] as const).filter((s) => i[s]).map((s) => <span key={s}>{t(`pinv.step.${s}`)}: {i[s]!.by} · {when(i[s]!.at, lang)}</span>)}{i.order && <span>{t('pur.order')} <bdi>{i.order.number}</bdi></span>}</div>
    {i.reason && <div className="notice">{i.reason}</div>}{i.note && <div className="small">{i.note}</div>}{i.alone && <div className="notice">{t('pinv.alone')}</div>}
    {i.cash_paid && <div className={`notice ${i.cash_paid.checked ? (i.cash_problem_open ? 'bad' : 'info') : ''}`}><div><b>{t(i.cash_paid.checked ? (i.cash_paid.problem ? 'pinv.cashBad' : 'pinv.cashOk') : 'pinv.cashWaits')}</b>
      <div className="cap"><span className="money">{formatKWD(i.cash_paid.amount, lang)}</span> · {t('pinv.step.cash')}: {i.cash_paid.by} · <bdi>{i.cash_paid.at}</bdi>{i.cash_paid.checked && <> · {i.cash_paid.checked.by} · {when(i.cash_paid.checked.at, lang)}</>}</div>
      {i.cash_paid.note && <div>{i.cash_paid.note}</div>}{i.cash_problem_open && <div className="cap">{t('pinv.cashProblemHelp')}</div>}{i.cash_paid.settled && <div>{t('pinv.cashSettled')}: {i.cash_paid.settled_note} <span className="cap">· {i.cash_paid.settled.by} · {when(i.cash_paid.settled.at, lang)}</span></div>}</div></div>}
    {!i.amount_hidden && !mode && <Papers i={i} add={i.status !== 'cancelled' && (write || books || (buys && !['draft', 'counting'].includes(i.status)))} remove={sends && !i.receipts?.length} />}
    {i.amount_hidden ? <><p className="small muted">{t('pinv.blind')}</p><div className="list">{i.lines.map((l) => <div className="li" key={l.id}><span className="grow"><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi></span></div>)}</div></>
      : <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('pinv.onPaper')}</th><th className="n">{t('inv2.unitCost')}</th><th className="n">{t('pur.net')}</th><th className="n">{t('pinv.came')}</th><th className="n">{t('pinv.billed')}</th></tr></thead>
        <tbody>{i.lines.map((l) => <tr key={l.id}><td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi></td><td className="n"><bdi>{l.qty}</bdi> {l.unit_name || l.unit}{l.unit_name && <div className="cap muted"><bdi>{l.base_qty}</bdi> {l.unit}</div>}</td>
          <td className="n money"><bdi>{costText(l.unit_cost!, lang)}</bdi></td><td className="n money">{formatKWD(l.net!, lang)}</td><td className="n"><bdi>{l.received}</bdi></td><td className="n"><bdi>{l.billed}</bdi></td></tr>)}
          {([['delivery', i.delivery], ['tax', i.tax]] as const).filter(([, v]) => Number(v)).map(([k, v]) => <tr key={k}><td colSpan={3}>{t(`pinv.${k}`)}</td><td className="n money">{formatKWD(v!, lang)}</td><td colSpan={2} /></tr>)}
          <tr><td colSpan={3}><b>{t('pur.total')}</b></td><td className="n money"><b>{formatKWD(i.total!, lang)}</b></td><td colSpan={2} /></tr></tbody></table></div>}
    {missing.length > 0 && i.counted && <div className="notice"><b>{t('pinv.claim')}</b>: {missing.map((l) => `${nameOf(l, lang)} (${l.open})`).join('، ')} · <span className="money">{formatKWD(missing.reduce((s, l) => s + safeFils(l.claim!), 0n), lang)}</span><div className="cap">{t('pinv.claimHelp')}</div></div>}
    {!!i.receipts?.length && <div className="list">{i.receipts.map((r) => <div className="li" key={r.id}><span className="grow"><bdi style={{ whiteSpace: 'nowrap' }}>{r.number}</bdi> · <bdi style={{ whiteSpace: 'nowrap' }}>{r.received_on}</bdi></span>{r.extra && <span className="pill warn">{t('pinv.extraCame')}</span>}<span className="money">{formatKWD(r.total, lang)}</span></div>)}
      {(i.returns ?? []).map((r) => <div className="li" key={`r${r.id}`}><span className="grow">{t('pur.sk.debit_note')} <bdi>{r.number}</bdi></span>{r.replaced && <span className="pill info">{t('pinv.replacing')}</span>}{Number(r.credit) > 0 && <span className="pill warn">{t('pur.openCredit')} {formatKWD(r.credit, lang)}</span>}<span className="money">{formatKWD(r.total, lang)}</span></div>)}</div>}
    {Number(i.balance) > 0 && <div className="row sb"><b>{t('pinv.balance')}</b><b className="money">{formatKWD(i.balance!, lang)}</b></div>}
    {sends && !mode && far.length > 0 && <div className="notice">{far.map((x) => <div key={x.product}>{t('pinv.far', { name: x.product, now: costText(x.price, lang), last: costText(x.last, lang) })}</div>)}
      <label className="chk">{t('pinv.farOk')}<input type="checkbox" className="sw" checked={sure} onChange={(e) => setSure(e.target.checked)} required /></label></div>}
    {picks && <label className="field">{t(PICKS[mode as keyof typeof PICKS])}<select className="input" value={pick} onChange={(e) => setPick(e.target.value)} required><option value="">—</option>{options.map((o) => <option key={o.id} value={o.id}>{o.text}</option>)}</select></label>}
    {why && <label className="field">{t('book.reason')}<input className="input" autoFocus maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
    <ErrorText error={save.error} />
    {mode ? <button type="button" className="btn sm ghost" onClick={() => open('')}>{t('common.back')}</button> : <div className="row">
      {buys && ['counting', 'accounting', 'partial'].includes(i.status) && (i.status === 'counting' || missing.length > 0) && <button type="button" className={`btn ${i.status === 'accounting' ? '' : 'primary'}`} onClick={() => open('count')}><Icon name="truck" />{t(i.status === 'counting' ? 'pinv.do.count' : 'pinv.countRest')}</button>}
      {books && i.status === 'accounting' && <button type="button" className="btn primary" onClick={() => open('approve')}><Icon name="check" />{t('pinv.do.approve')}</button>}
      {buys && i.cash && <button type="button" className="btn" onClick={() => open('cash')}><Icon name="wallet" />{t('pinv.do.cash')}</button>}
      {books && i.cash_to_check && <><button type="button" className="btn primary" disabled={save.busy} onClick={() => post('cash-ok')}><Icon name="check" />{t('pinv.do.cash-ok')}</button><button type="button" className="btn danger" onClick={() => open('cash-problem')}>{t('pinv.do.cash-problem')}</button></>}
      {books && i.cash_problem_open && <button type="button" className="btn primary" onClick={() => open('cash-settled')}>{t('pinv.do.cash-settled')}</button>}
      {buys && Number(i.balance) > 0 && i.status !== 'draft' && <button type="button" className="btn" onClick={() => open('pay')}><Icon name="wallet" />{t('pinv.do.pay')}</button>}
      {sends && <button type="button" className="btn" onClick={() => onEdit(fromInvoice(i))}><Icon name="edit" />{t('common.edit')}</button>}
      {write && takes.length > 0 && <button type="button" className="btn ghost" onClick={() => open('take-receipt')}>{t('pinv.do.take-receipt')}</button>}
      {write && returns.length > 0 && <button type="button" className="btn ghost" onClick={() => open('replacement')}>{t('pinv.do.replacement')}</button>}
      {can('accounting.journal.post') && i.status === 'partial' && missing.length > 0 && <button type="button" className="btn ghost" onClick={() => open('drop-claim')}>{t('pinv.do.drop-claim')}</button>}
      {((i.status === 'counting' && (buys || books)) || (i.status === 'accounting' && books)) && <button type="button" className="btn ghost" onClick={() => open('send-back')}>{t('pinv.do.send-back')}</button>}
      {write && ['draft', 'counting'].includes(i.status) && !i.receipts?.length && <button type="button" className="btn ghost danger" onClick={() => open('cancel')}>{t('pinv.do.cancel')}</button>}</div>}
  </Dialog>
}

type Part = { i: Full; branch: Branch; busy: boolean; error: unknown; post: (action: string, body?: object) => void; onBack: () => void }
type Got = { qty: string; batches: BatchRow[]; serials: string[] }
type Extra = Got & Tracked & { product_id: number; sku: string; name_ar: string; name_en: string; unit_cost: string }
const none: Got = { qty: '', batches: [], serials: [] }
const gotBody = (p: Tracked, x: Got) => ({ qty: x.qty, batches: batchBody(p, x.batches, x.qty), serials: x.serials.map((serial) => ({ serial })) })

/** What really came, typed from the goods and not from the paper: nothing is filled in beforehand. */
function Count({ i, branch, busy, error, post, onBack }: Part) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const houses = useWarehouses(branch.id)
  const [got, setGot] = useState<Record<number, Got>>({})
  const [extras, setExtras] = useState<Extra[]>([])
  const [place, setPlace] = useState(String(i.warehouse_id ?? ''))
  const lines = i.lines.filter((l) => i.status === 'counting' || Number(l.open) > 0), came = lines.filter((l) => Number(got[l.id]?.qty) > 0), more = extras.filter((x) => Number(x.qty) > 0)
  const set = (id: number, v: Partial<Got>) => setGot((x) => ({ ...x, [id]: { ...none, ...x[id], ...v } }))
  const scan = (p: RProduct, s?: Scan) => {
    const n = scanned(s), serials = s?.serial ? [s.serial] : [], on = lines.find((l) => l.product_id === p.id)
    const added = (x: Got): Got => ({ ...x, qty: plus(x.qty || '0', n), serials: [...new Set([...x.serials, ...serials])] })
    if (on) setGot((x) => ({ ...x, [on.id]: added(x[on.id] ?? none) }))
    else setExtras((all) => (all.some((x) => x.product_id === p.id) ? all.map((x) => (x.product_id === p.id ? { ...x, ...added(x) } : x))
      : [...all, { ...added(none), product_id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, track_batch: p.track_batch, track_serial: p.track_serial, unit_cost: p.purchase_price ?? '' }]))
  }
  const qty = (value: string, onChange: (v: string) => void, label: string) => <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90 }} placeholder="0" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />
  const send = () => post('count', { warehouse_id: Number(place) || null, lines: came.map((l) => ({ line_id: l.id, ...gotBody(l, got[l.id]) })), extras: more.map((x) => ({ product_id: x.product_id, unit_cost: x.unit_cost, ...gotBody(x, x) })) })
  return <Dialog open wide title={`${t('pinv.do.count')} · ${i.number}`} onClose={onBack} busy={busy || !(came.length + more.length)} submitLabel={t('pinv.do.count')} onSubmit={send}>
    <p><b>{i.supplier}</b> <bdi className="muted">{i.supplier_ref}</bdi></p><p className="small muted">{t('pinv.blind')}</p>
    <ProductPick branch={branch.id} onPick={scan} />
    <div className="list" onKeyDown={noEnter}>{lines.map((l) => { const x = got[l.id] ?? none; return <div className="li pack" key={l.id}><span className="grow"><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi></span>
      {qty(x.qty, (v) => set(l.id, { qty: v }), `${nameOf(l, lang)} ${t('pinv.came')}`)}<span className="small muted">{l.unit}</span>
      {(l.track_batch || l.track_serial) && Number(x.qty) > 0 && <div style={{ flexBasis: '100%' }}><TrackIn product={l} qty={x.qty} batches={x.batches} serials={x.serials} onChange={(v) => set(l.id, v)} /></div>}</div> })}</div>
    {extras.length > 0 && <><b className="small">{t('pinv.extra')}</b><div className="list" onKeyDown={noEnter}>{extras.map((x) => { const upd = (v: Partial<Extra>) => setExtras((all) => all.map((y) => (y.product_id === x.product_id ? { ...y, ...v } : y))); return <div className="li pack" key={x.product_id}>
      <span className="grow"><b>{nameOf(x, lang)}</b> <bdi className="cap muted">{x.sku}</bdi></span>{qty(x.qty, (v) => upd({ qty: v }), `${nameOf(x, lang)} ${t('pinv.came')}`)}
      <label className="cap muted">{t('pinv.extraCost')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" style={{ width: 100 }} value={x.unit_cost} onChange={(e) => upd({ unit_cost: e.target.value })} required /></label>
      <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => setExtras((all) => all.filter((y) => y.product_id !== x.product_id))}><Icon name="close" /></button>
      {(x.track_batch || x.track_serial) && Number(x.qty) > 0 && <div style={{ flexBasis: '100%' }}><TrackIn product={x} qty={x.qty} batches={x.batches} serials={x.serials} onChange={upd} /></div>}</div> })}</div></>}
    {!!houses.data?.length && <PlaceSelect label={t('pur.receiveInto')} value={place} onChange={setPlace} warehouses={houses.data} />}
    <ErrorText error={error} />
  </Dialog>
}

/** What the approval records, line by line. The version and the amount on the screen go back with it, so nobody approves what they did not see. */
function Approve({ i, w, busy, error, post, onBack }: Part & { w: Waiting }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [reason, setReason] = useState('')
  const [on, setOn] = useState(w.posted_on ?? '')
  const [extra, setExtra] = useState<Record<number, 'free' | 'later'>>({})
  const extras = w.receipts.filter((r) => r.extra && r.lines.some((l) => Number(l.kept) > 0)), differs = Number(w.difference) > 0
  const free = extras.some((r) => extra[r.id] === 'free'), accepts = differs || free, today = w.today_only || free, may = can('accounting.journal.post')
  const send = () => post('approve', { version: i.version, amount: w.amount, reason, ...(today || !on ? {} : { posted_on: on }), extras: extras.map((r) => ({ receipt_id: r.id, action: extra[r.id] })) })
  return <Dialog open wide title={`${t('pinv.do.approve')} · ${i.number}`} onClose={onBack} busy={busy || !!w.posting_problem || (accepts && !may)} submitLabel={t('pinv.do.approve')} onSubmit={send}>
    <p><b>{i.supplier}</b> <bdi className="muted">{i.supplier_ref}</bdi> <bdi className="small muted">{i.invoice_date}</bdi></p>
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('pinv.came')}</th><th className="n">{t('pinv.stockValue')}</th><th className="n">{t('pinv.invoiceValue')}</th><th className="n">{t('pinv.difference')}</th></tr></thead>
      <tbody>{w.receipts.filter((r) => !r.extra).flatMap((r) => r.lines.map((l, n) => <tr key={`${r.id}-${n}`}><td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{r.number}</bdi></td><td className="n"><bdi>{l.kept}</bdi></td><td className="n money">{formatKWD(l.received_value, lang)}</td>
        <td className="n money">{l.invoiced_value === null ? '—' : formatKWD(l.invoiced_value, lang)}</td><td className="n money">{Number(l.difference) ? <span className="pill warn">{formatKWD(l.difference, lang)}</span> : '—'}</td></tr>))}
        {(['goods', 'delivery', 'tax'] as const).filter((k) => k === 'goods' || Number(w[k])).map((k) => <tr key={k}><td colSpan={3}>{t(`pinv.${k}`)}</td><td className="n money">{formatKWD(w[k], lang)}</td><td /></tr>)}
        <tr><td colSpan={3}><b>{t('pinv.toApprove')}</b></td><td className="n money"><b>{formatKWD(w.amount, lang)}</b></td><td /></tr></tbody></table></div>
    {i.lines.some((l) => Number(l.open) > 0) && <div className="notice"><b>{t('pinv.claim')}</b>: {i.lines.filter((l) => Number(l.open) > 0).map((l) => `${nameOf(l, lang)} (${l.open})`).join('، ')}<div className="cap">{t('pinv.claimHelp')}</div></div>}
    {extras.map((r) => <div className="notice" key={r.id}><span className="grow"><b>{t('pinv.extraCame')}</b>: {r.lines.filter((l) => Number(l.kept) > 0).map((l) => `${nameOf(l, lang)} (${l.kept})`).join('، ')}</span>
      <select className="input" style={{ width: 200 }} aria-label={t('pinv.extraCame')} value={extra[r.id] ?? ''} onChange={(e) => setExtra((x) => ({ ...x, [r.id]: e.target.value as 'free' | 'later' }))} required><option value="">—</option>{(['free', 'later'] as const).map((k) => <option key={k} value={k}>{t(`pinv.${k}`)}</option>)}</select></div>)}
    {differs && <div className="notice">{t('pinv.differs', { v: formatKWD(w.difference, lang) })}</div>}
    {accepts && !may && <div className="notice bad" role="alert">{t('pinv.needRight')}</div>}
    {accepts && may && <label className="field">{t('book.reason')}<input className="input" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
    {w.posting_problem ? <ErrorText error={{ code: w.posting_problem }} /> : today ? <p className="small muted">{t('pinv.todayOnly')}</p>
      : <label className="field" style={{ maxWidth: 220 }}>{t('pinv.postOn')}<input className="input" type="date" value={on} onChange={(e) => setOn(e.target.value)} required /></label>}
    <ErrorText error={error} />
  </Dialog>
}

/** Paid from the open drawer at the door, before the accountant's approval. What stands in the way is said before the button is pressed. */
function CashForm({ i, busy, error, post, onBack }: Part) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const no = i.cash!.problem
  return <Dialog open title={`${t('pinv.do.cash')} · ${i.number}`} onClose={onBack} busy={busy || !!no} submitLabel={t('pinv.do.cash')} onSubmit={() => post('cash', { version: i.version, amount: i.waiting!.amount })}>
    <div className="row sb"><span>{i.supplier}</span><b className="money">{formatKWD(i.waiting!.amount, lang)}</b></div>
    <p className="small muted">{t('pinv.cashAsk')}</p><p className="small">{t('pinv.cashLeft')}: <b className="money">{formatKWD(i.cash!.left, lang)}</b><br />{t('pinv.cashBranchLeft')}: <b className="money">{formatKWD(i.cash!.branch_left, lang)}</b></p>
    {no && <div className="notice bad" role="alert">{t(`errors.${no}`, { left: no === 'invoice_cash_day_limit' ? i.cash!.branch_left : i.cash!.left })}</div>}<ErrorText error={error} />
  </Dialog>
}

function PayForm({ i, branch, busy, error, post, onBack }: Part) {
  const { t, i18n } = useTranslation()
  const [f, setF] = useState<{ amount: string; method: 'transfer' | 'cash'; reference: string; bank_id?: number | null }>({ amount: fromFils(safeFils(i.balance ?? '')), method: 'transfer', reference: '' })
  return <Dialog open title={`${t('pinv.do.pay')} · ${i.number}`} onClose={onBack} busy={busy} submitLabel={t('pinv.do.pay')} onSubmit={() => post('pay', f)}>
    <div className="row sb"><span>{i.supplier}</span><span>{t('pinv.balance')} <b className="money">{formatKWD(i.balance!, i18n.language as 'ar' | 'en')}</b></span></div>
    <div className="two"><label className="field">{t('pur.amount')}<input className="input" dir="ltr" inputMode="decimal" pattern="[0-9]+([.][0-9]{1,3})?" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value.trim() })} required /></label>
      <label className="field">{t('inv2.howPaid')}<select className="input" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value as 'transfer' | 'cash' })}>{(['transfer', 'cash'] as const).map((m) => <option key={m} value={m}>{t(`inv2.pay_${m}`)}</option>)}</select></label></div>
    {f.method === 'transfer' && <><label className="field">{t('pur.reference')}<input className="input" dir="ltr" maxLength={60} value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} required /></label>
      <BankPick entity={branch.legal_entity} value={f.bank_id} onChange={(bank_id) => setF({ ...f, bank_id })} /></>}
    <ErrorText error={error} />
  </Dialog>
}
