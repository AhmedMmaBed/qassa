import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Product, type Receipt, type Supplier } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import { totalOf } from '../purchasing/buy'
import { buyBody, BuyLines, type Bought } from '../purchasing/BuyLines'
import { SupplierNo } from '../purchasing/common'
import { batchBody, PlaceSelect, TrackIn, usable, useWarehouses, type BatchRow } from '../stock/common'
import { receivingPlace, useBuyingSettings } from '../stock/settings'

type Tab = 'products' | 'receipts' | 'suppliers' | 'moves' | 'payables'
type PayablesRow = { supplier_id: number; supplier: string; phone: string; total: string; buckets: Record<string, string>; bills: { number: string; supplier_ref: string; due_date: string | null; balance: string; overdue_days: number }[] }
type Payables = { as_of: string; suppliers: PayablesRow[]; totals: Record<string, string>; grand_total: string }
type PForm = { id?: number; sku: string; name_ar: string; name_en: string; kind: 'retail' | 'supply'; unit: string; sale_price: string; open_price: boolean; is_active: boolean }
type Move = { id: number; product: string; kind: string; qty: string; reason: string; place?: string; ref: string; created_at: string; value?: string }

const ROWS = 300

export default function Inventory() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch } = useBranch()
  const toast = useToast()
  const [tab, setTab] = useState<Tab>('products')
  const [find, setFind] = useState('')
  const products = useQuery({ queryKey: ['products', branch?.id], enabled: !!branch, queryFn: () => api<Product[]>(`/inventory/products?branch_id=${branch!.id}`) })
  const suppliers = useQuery({ queryKey: ['suppliers'], queryFn: () => api<Supplier[]>('/inventory/suppliers') })
  const receipts = useQuery({ queryKey: ['receipts'], enabled: tab === 'receipts', queryFn: () => api<Receipt[]>('/inventory/receipts') })
  const moves = useQuery({ queryKey: ['moves', branch?.id], enabled: tab === 'moves' && !!branch, queryFn: () => api<Move[]>(`/inventory/moves?branch_id=${branch!.id}`) })
  const payables = useQuery({ queryKey: ['payables'], enabled: tab === 'payables', queryFn: () => api<Payables>('/inventory/payables') })
  const [pForm, setPForm] = useState<PForm | null>(null)
  const [adj, setAdj] = useState<{ product: Product; qty: string; reason: string; cause: string } | null>(null)
  type PLine = { name: string; kind: 'retail' | 'supply'; qty: string; unit_cost: string; batches?: BatchRow[]; serials?: string[] }
  const [grn, setGrn] = useState<{ supplier: string; supplier_ref: string; pay: 'later' | 'cash' | 'transfer'; reference: string; bank_id?: number | null; notes: string; tax?: string; warehouse?: string; lines: PLine[]; buy: Bought[] } | null>(null)
  const [grnKey, setGrnKey] = useState(() => crypto.randomUUID())
  const [bill, setBill] = useState<{ receipt: Receipt; supplier_ref: string; amount: string; tax?: string; due_date: string; accept_difference: boolean; note: string } | null>(null)
  const billGap = bill ? (Number(bill.amount) - (Number(bill.tax) || 0) - Number(bill.receipt.total)).toFixed(3).replace('-0.000', '0.000') : '0.000'
  const [pay, setPay] = useState<{ receipt: Receipt; amount: string; method: 'cash' | 'transfer'; reference: string; bank_id?: number | null } | null>(null)
  const [sup, setSup] = useState<{ id?: number; name: string; phone: string; code: string } | null>(null)
  const done = () => { toast(t('common.saved')); setPForm(null); setAdj(null); setGrn(null); setBill(null); setPay(null); setSup(null); setGrnKey(crypto.randomUUID()) }
  const pSave = useSave<Product>([['products']], done)
  const aSave = useSave<unknown>([['products'], ['moves']], done)
  const gSave = useSave<Receipt>([['receipts'], ['products'], ['moves']], done)
  const sSave = useSave<Supplier>([['suppliers']], done)
  const { has } = useFeatures(branch?.id)
  const shop = has('product_catalogue')
  const { settings } = useBuyingSettings()
  const houses = useWarehouses(branch?.id, !!branch && has('warehouses'))
  const showCost = can('report.view.cost_profit')
  const purchase = can('inventory.purchase')
  const papers = settings.invoice_approval && has('purchase_orders')      // bills are written and approved in /purchasing
  const changePrice = can('catalog.price.change')
  const editProduct = purchase && ['inventory.adjust', 'catalog.price.change', 'accounting.setup'].some(can)
  // a browser cannot draw a hundred thousand rows: past ROWS the list is searched
  const all = products.data ?? [], big = all.length > ROWS, hit = (p: Product, term: string) => `${p.name_ar} ${p.name_en} ${p.sku}`.toLowerCase().includes(term)
  const rows = (big && find.trim() ? all.filter((p) => hit(p, find.trim().toLowerCase())) : all).slice(0, ROWS)
  const typed = (grn?.lines ?? []).map((l) => l.name.trim().toLowerCase()).filter(Boolean)
  const names = all.filter((p) => p.is_active && (!big || typed.some((x) => hit(p, x)))).slice(0, ROWS)
  if (!branch) return <p className="muted">{t('common.loading')}</p>
  return (
    <>
      <Head title={t('nav.inventory')} sub={t('inv2.sub')}>
        {tab === 'products' && purchase && <button className="btn primary" onClick={() => { pSave.reset(); setPForm({ sku: '', name_ar: '', name_en: '', kind: 'retail', unit: 'pcs', sale_price: '', open_price: false, is_active: true }) }}><Icon name="plus" />{t('inv2.addProduct')}</button>}
        {(tab === 'receipts' || tab === 'products') && purchase && !papers && <button className={tab === 'receipts' ? 'btn primary' : 'btn'} onClick={() => { gSave.reset(); setGrn({ supplier: '', supplier_ref: '', pay: settings.pay_first, reference: '', notes: '', lines: [{ name: '', kind: 'retail', qty: '1', unit_cost: '' }], buy: [] }) }}><Icon name="truck" />{t('inv2.newPurchase')}</button>}
        {tab === 'suppliers' && purchase && <button className="btn primary" onClick={() => { sSave.reset(); setSup({ name: '', phone: '', code: '' }) }}><Icon name="plus" />{t('inv2.addSupplier')}</button>}
      </Head>
      {papers && tab === 'receipts' && <div className="notice info"><Icon name="info" />{t('bset.useInvoices')}</div>}
      <div className="tabs">{(['products', ...(purchase || showCost ? ['receipts' as Tab] : []), 'suppliers', 'moves', ...(showCost ? ['payables' as Tab] : [])] as Tab[]).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`inv2.tab.${x}`)}</button>)}</div>

      {tab === 'products' && big && <div className="row" style={{ marginBottom: 12 }}><input className="input" style={{ maxWidth: 320 }} type="search" aria-label={t('inv2.find')} placeholder={t('inv2.find')} value={find} onChange={(e) => setFind(e.target.value)} />
        <span className="muted cap">{t('inv2.shownOf', { n: rows.length, all: all.length })}</span></div>}
      {tab === 'products' && <div className="tw"><table><thead><tr><th>{t('inv2.sku')}</th><th>{t('inv2.product')}</th><th>{t('inv2.kind')}</th><th className="n">{t('inv2.qty')}</th>
        {showCost && <th className="n">{t('inv2.avgCost')}</th>}<th className="n">{t('inv2.salePrice')}</th><th /></tr></thead>
        <tbody>{rows.map((p) => { const qty = Number(p.stock.qty); return <tr key={p.id}>
          <td className="num">{p.sku}</td><td><b>{nameOf(p, lang)}</b>{!p.is_active && <> <span className="pill mute">{t('common.inactive')}</span></>}</td>
          <td><span className="pill info">{t(`inv2.k.${p.kind}`)}</span></td>
          <td className="n"><span className={`pill ${qty > 5 ? 'good' : qty > 0 ? 'warn' : 'bad'}`}><bdi>{qty}</bdi> {p.unit}</span></td>
          {showCost && <td className="n money">{p.stock.avg_cost ? formatKWD(Number(p.stock.avg_cost).toFixed(3), lang) : '—'}</td>}
          <td className="n money">{p.open_price ? <span className="pill info">{t('inv2.openPrice')}</span> : p.sale_price ? formatKWD(p.sale_price, lang) : '—'}</td>
          <td className="row" style={{ flexWrap: 'nowrap' }}>
            {can('inventory.adjust') && !p.track_batch && !p.track_serial && <button className="btn sm" onClick={() => { aSave.reset(); setAdj({ product: p, qty: '', reason: '', cause: 'count' }) }}>{t('inv2.adjust')}</button>}
            {editProduct && <button className="btn sm" onClick={() => { pSave.reset(); setPForm({ ...p, sale_price: p.sale_price ?? '', open_price: !!p.open_price }) }}>{t('common.edit')}</button>}</td></tr> })}
          {products.data?.length === 0 && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}

      {tab === 'receipts' && <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.supplier')}</th><th>{t('acc.date')}</th><th>{t('inv.items')}</th><th className="n">{t('pos.total')}</th><th>{t('inv2.bill')}</th><th /></tr></thead>
        <tbody>{receipts.data?.map((r) => <tr key={r.id}>
          <td className="num">{r.number}</td><td>{r.supplier_name}</td><td className="num">{r.received_on}</td>
          <td className="small">{r.lines.map((l) => `${l.name_ar} ×${Number(l.qty)}`).join('، ')}</td>
          <td className="n money">{formatKWD(r.total, lang)}</td>
          <td>{r.bill ? <><span className="code">{r.bill.supplier_ref}</span> {r.bill.balance === '0.000' ? <span className="pill good">{t('inv.paid')}</span> : <span className="pill warn">{formatKWD(r.bill.balance, lang)}</span>}</> : <span className="pill mute">{t('inv2.noBill')}</span>}</td>
          <td>{purchase && !r.bill && !papers && <button className="btn sm" onClick={() => { gSave.reset(); setBill({ receipt: r, supplier_ref: '', amount: r.total, due_date: '', accept_difference: false, note: '' }) }}>{t('inv2.recordBill')}</button>}
            {purchase && r.bill && r.bill.balance !== '0.000' && <button className="btn sm" onClick={() => { gSave.reset(); setPay({ receipt: r, amount: r.bill!.balance, method: 'cash', reference: '' }) }}>{t('inv2.pay')}</button>}</td></tr>)}
          {receipts.data?.length === 0 && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}

      {tab === 'suppliers' && <div className="tw"><table><thead><tr>{shop && <th>{t('inv2.supNo')}</th>}<th>{t('inv2.supplier')}</th><th>{t('org.phone')}</th>{shop && <th />}</tr></thead>
        <tbody>{suppliers.data?.map((s) => <tr key={s.id}>{shop && <td className="num"><bdi>{s.code}</bdi></td>}<td><b>{s.name}</b></td><td className="num">{s.phone || '—'}</td>
          {shop && <td><div className="row" style={{ gap: 6 }}>{(can('inventory.order') || showCost) && <Link className="btn sm" to={`/supplier-accounts?id=${s.id}`}>{t('pur.statement')}</Link>}{can('inventory.order') && <button className="btn sm" onClick={() => { sSave.reset(); setSup({ id: s.id, name: s.name, phone: s.phone, code: s.code }) }}>{t('common.edit')}</button>}</div></td>}</tr>)}
          {suppliers.data?.length === 0 && <tr><td colSpan={shop ? 4 : 2} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}

      {tab === 'moves' && <div className="tw"><table><thead><tr><th>{t('inv.time')}</th><th>{t('inv2.product')}</th><th>{t('inv2.moveKind')}</th><th className="n">{t('inv2.qty')}</th>{showCost && <th className="n">{t('inv2.value')}</th>}<th>{t('book.reason')}</th></tr></thead>
        <tbody>{moves.data?.map((m) => <tr key={m.id}><td className="num">{new Date(m.created_at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })}</td>
          <td>{m.product}{m.place && <span className="cap muted"> · {m.place}</span>}</td><td><span className="pill mute">{t(`inv2.mk.${m.kind}`)}</span></td>
          <td className="n num" style={{ color: Number(m.qty) < 0 ? 'var(--danger)' : 'var(--good-ink)' }}><bdi>{Number(m.qty) > 0 ? '+' : ''}{Number(m.qty)}</bdi></td>
          {showCost && <td className="n money">{m.value ? formatKWD(m.value, lang) : ''}</td>}<td className="small muted">{m.reason}</td></tr>)}</tbody></table></div>}

      {tab === 'payables' && <div className="tw"><table><thead><tr><th>{t('inv2.supplier')}</th>
        <th className="n">{t('inv2.payablesRpt.notDue')}</th><th className="n">{t('inv2.payablesRpt.d0_30')}</th><th className="n">{t('inv2.payablesRpt.d31_60')}</th>
        <th className="n">{t('inv2.payablesRpt.d61_90')}</th><th className="n">{t('inv2.payablesRpt.d90')}</th><th className="n">{t('inv2.payablesRpt.total')}</th></tr></thead>
        <tbody>{payables.data?.suppliers.map((r) => <tr key={r.supplier_id}><td>{r.supplier}{r.phone && <span className="small muted"> · {r.phone}</span>}</td>
          {(['not_due', 'd0_30', 'd31_60', 'd61_90', 'd90_plus'] as const).map((b) => <td key={b} className="n money" style={b !== 'not_due' && Number(r.buckets[b]) > 0 ? { color: 'var(--danger)' } : undefined}>{Number(r.buckets[b]) > 0 ? formatKWD(r.buckets[b], lang) : '—'}</td>)}
          <td className="n money"><b>{formatKWD(r.total, lang)}</b></td></tr>)}
          {payables.data && payables.data.suppliers.length > 0 && <tr><td><b>{t('inv2.payablesRpt.grand')}</b></td>
            {(['not_due', 'd0_30', 'd31_60', 'd61_90', 'd90_plus'] as const).map((b) => <td key={b} className="n money">{formatKWD(payables.data!.totals[b], lang)}</td>)}
            <td className="n money"><b>{formatKWD(payables.data.grand_total, lang)}</b></td></tr>}
          {payables.data?.suppliers.length === 0 && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}

      <Dialog open={!!pForm} title={pForm?.id ? t('common.edit') : t('inv2.addProduct')} onClose={() => setPForm(null)} busy={pSave.busy}
        onSubmit={() => { const { id, ...body } = pForm!; pSave.save({ path: id ? `/inventory/products/${id}` : '/inventory/products', method: id ? 'PATCH' : 'POST', body: { ...body, sale_price: body.sale_price || null } }) }}>
        {pForm && <>
          <div className="two">
            <label className="field">{t('common.nameAr')}<input className="input" value={pForm.name_ar} onChange={(e) => setPForm({ ...pForm, name_ar: e.target.value })} required /></label>
            <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={pForm.name_en} onChange={(e) => setPForm({ ...pForm, name_en: e.target.value })} /></label>
          </div>
          <div className="two">
            <label className="field">{t('inv2.sku')}<input className="input" dir="ltr" value={pForm.sku} onChange={(e) => setPForm({ ...pForm, sku: e.target.value })} required /></label>
            <label className="field">{t('inv2.kind')}<select className="input" value={pForm.kind} onChange={(e) => setPForm({ ...pForm, kind: e.target.value as PForm['kind'] })}>
              <option value="retail">{t('inv2.k.retail')}</option><option value="supply">{t('inv2.k.supply')}</option></select></label>
          </div>
          <div className="two">
            <label className="field">{t('inv2.unit')}<input className="input" value={pForm.unit} onChange={(e) => setPForm({ ...pForm, unit: e.target.value })} /></label>
            {pForm.kind === 'retail' && !pForm.open_price && <label className="field">{t('inv2.salePrice')} (KWD)<input className="input" dir="ltr" inputMode="decimal" disabled={!!pForm.id && !changePrice} value={pForm.sale_price} onChange={(e) => setPForm({ ...pForm, sale_price: e.target.value })} /></label>}
          </div>
          {pForm.kind === 'retail' && <label className="chk"><span>{t('inv2.openPriceQ')}<div className="cap muted">{t('inv2.openPriceHelp')}</div></span>
            <input type="checkbox" className="sw" disabled={!!pForm.id && !changePrice} checked={pForm.open_price} onChange={(e) => setPForm({ ...pForm, open_price: e.target.checked })} /></label>}
          {pForm.id && <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={pForm.is_active} onChange={(e) => setPForm({ ...pForm, is_active: e.target.checked })} /></label>}
          <ErrorText error={pSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!adj} title={adj ? `${t('inv2.adjust')}: ${nameOf(adj.product, lang)}` : ''} onClose={() => setAdj(null)} busy={aSave.busy}
        onSubmit={() => aSave.save({ path: '/inventory/adjust', body: { branch_id: branch.id, product_id: adj!.product.id, qty_delta: adj!.qty, reason: adj!.reason, cause: adj!.cause } })}>
        {adj && <>
          <div className="small muted">{t('inv2.adjustHelp', { qty: Number(adj.product.stock.qty) })}</div>
          <label className="field">{t('inv2.cause')}<select className="input" value={adj.cause} onChange={(e) => setAdj({ ...adj, cause: e.target.value })}>
            {['count', 'consumed', 'damaged', 'shrinkage'].map((c) => <option key={c} value={c}>{t(`inv2.causes.${c}`)}</option>)}</select></label>
          <label className="field">{t('inv2.qtyDelta')}<input className="input" dir="ltr" inputMode="decimal" placeholder="-2 / +3" value={adj.qty} onChange={(e) => setAdj({ ...adj, qty: e.target.value })} required /></label>
          <label className="field">{t('book.reason')}<input className="input" value={adj.reason} onChange={(e) => setAdj({ ...adj, reason: e.target.value })} required /></label>
          <ErrorText error={aSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!grn} wide title={t('inv2.newPurchase')} onClose={() => setGrn(null)} busy={gSave.busy || (shop && !grn?.buy.length)} submitLabel={t('inv2.savePurchase')}
        onSubmit={() => { const g = grn!; const sup = suppliers.data?.find((x) => x.name.trim() === g.supplier.trim())
          gSave.save({ path: '/inventory/purchases', idempotencyKey: grnKey, body: { branch_id: branch.id, supplier_id: sup?.id ?? null, supplier_name: g.supplier,
            supplier_ref: g.supplier_ref, pay: g.pay, reference: g.reference, bank_id: g.bank_id, notes: g.notes, tax: g.tax || '0', warehouse_id: Number(g.warehouse ?? receivingPlace(houses.data)) || null,
            lines: shop ? buyBody(g.buy) : g.lines.filter((l) => l.name.trim() && Number(l.qty) > 0).map((l) => { const p = products.data?.find((x) => x.name_ar === l.name.trim() || x.name_en === l.name.trim())
              return { ...(p ? { product_id: p.id } : { new_product: { name_ar: l.name.trim(), kind: l.kind } }), qty: l.qty, unit_cost: l.unit_cost || '0', ...(p?.track_batch ? { batches: batchBody(p, l.batches ?? [], l.qty) } : {}), ...(p?.track_serial ? { serials: l.serials ?? [] } : {}) } }) } }) }}>
        {grn && (() => { const known = (n: string) => products.data?.some((x) => x.name_ar === n.trim() || x.name_en === n.trim())
          const tracked = (n: string) => products.data?.find((x) => (x.track_batch || x.track_serial) && (x.name_ar === n.trim() || x.name_en === n.trim()))
          const total = shop ? totalOf(grn.buy, grn.tax) : (grn.lines.reduce((a, l) => a + (Number(l.qty) || 0) * (Number(l.unit_cost) || 0), 0) + (Number(grn.tax) || 0)).toFixed(3)
          const upd = (i: number, v: Partial<PLine>) => setGrn({ ...grn, lines: grn.lines.map((x, j) => (j === i ? { ...x, ...v } : x)) })
          return <>
          <div className="two">
            <label className="field">{t('inv2.supplier')}<input className="input" list="sup-list" value={grn.supplier} placeholder={t('inv2.supplierPh')} onChange={(e) => setGrn({ ...grn, supplier: e.target.value })} required />
              <datalist id="sup-list">{suppliers.data?.map((s) => <option key={s.id} value={s.name} />)}</datalist>
              {grn.supplier.trim() && !suppliers.data?.some((x) => x.name.trim() === grn.supplier.trim()) && <span className="cap muted">{t('inv2.newSupplierNote')}</span>}</label>
            <label className="field">{t(settings.ref_required ? 'inv2.supplierRef' : 'inv2.supplierRefOpt')}<input className="input" dir="ltr" value={grn.supplier_ref} onChange={(e) => setGrn({ ...grn, supplier_ref: e.target.value })} required={settings.ref_required} /></label>
          </div>
          {usable(houses.data).length > 0 && <PlaceSelect label={t('stk.receiveInto')} value={grn.warehouse ?? receivingPlace(houses.data)} onChange={(warehouse) => setGrn({ ...grn, warehouse })} warehouses={houses.data} />}
          {shop ? <BuyLines branch={branch.id} lines={grn.buy} catalogue={all} onChange={(f) => setGrn((g) => g && { ...g, buy: f(g.buy) })} /> : <>
          <datalist id="prod-list">{names.map((p) => <option key={p.id} value={nameOf(p, lang)} />)}</datalist>
          <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('inv2.qty')}</th><th className="n">{t('inv2.unitCost')}</th><th className="n">{t('pos.total')}</th><th /></tr></thead>
            <tbody>{grn.lines.map((l, i) => <tr key={i}>
              <td><input className="input" list="prod-list" value={l.name} placeholder={t('inv2.productPh')} onChange={(e) => upd(i, { name: e.target.value })} />
                {l.name.trim() && !known(l.name) && <div className="row" style={{ gap: 6, marginTop: 4 }}><span className="cap muted">{t('inv2.newProductNote')}</span>
                  <select className="input" style={{ width: 'auto', padding: '2px 8px' }} value={l.kind} onChange={(e) => upd(i, { kind: e.target.value as PLine['kind'] })}>
                    <option value="retail">{t('inv2.k.retail')}</option><option value="supply">{t('inv2.k.supply')}</option></select></div>}
                {tracked(l.name) && <TrackIn product={tracked(l.name)!} qty={l.qty} batches={l.batches ?? []} serials={l.serials ?? []} onChange={(v) => upd(i, v)} />}</td>
              <td className="n"><input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} value={l.qty} onChange={(e) => upd(i, { qty: e.target.value })} /></td>
              <td className="n"><input className="input" dir="ltr" inputMode="decimal" style={{ width: 110 }} placeholder="0.000" value={l.unit_cost} onChange={(e) => upd(i, { unit_cost: e.target.value })} /></td>
              <td className="n money">{formatKWD(((Number(l.qty) || 0) * (Number(l.unit_cost) || 0)).toFixed(3), lang)}</td>
              <td>{grn.lines.length > 1 && <button type="button" className="btn ghost sm" onClick={() => setGrn({ ...grn, lines: grn.lines.filter((_, j) => j !== i) })}><Icon name="close" /></button>}</td>
            </tr>)}</tbody></table></div></>}
          <div className="row sb">{shop ? <span /> : <button type="button" className="btn sm" onClick={() => setGrn({ ...grn, lines: [...grn.lines, { name: '', kind: 'retail', qty: '1', unit_cost: '' }] })}><Icon name="plus" />{t('inv2.addLine')}</button>}
            <b className="money" style={{ fontSize: 18 }}>{t('pos.total')}: {formatKWD(total, lang)}</b></div>
          {has('tax') && <label className="field" style={{ maxWidth: 220 }}>{t('tax.onBill')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={grn.tax ?? ''} onChange={(e) => setGrn({ ...grn, tax: e.target.value })} /></label>}
          <div className="field">{t('inv2.howPaid')}<div className="seg">{(['cash', 'transfer', 'later'] as const).map((m) =>
            <button type="button" key={m} className={grn.pay === m ? 'on' : ''} onClick={() => setGrn({ ...grn, pay: m })}>{t(`inv2.pay_${m}`)}</button>)}</div>
            <span className="cap muted">{t(`inv2.pay_${grn.pay}_help`)}</span></div>
          {grn.pay === 'transfer' && <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={grn.reference} onChange={(e) => setGrn({ ...grn, reference: e.target.value })} required /></label>}
          {grn.pay === 'transfer' && <BankPick entity={branch?.legal_entity} value={grn.bank_id} onChange={(bank_id) => setGrn({ ...grn, bank_id })} />}
          <label className="field">{t('cust.notes')}<input className="input" value={grn.notes} onChange={(e) => setGrn({ ...grn, notes: e.target.value })} /></label>
          <ErrorText error={gSave.error} />
        </> })()}
      </Dialog>

      <Dialog open={!!bill} title={t('inv2.recordBill')} onClose={() => setBill(null)} busy={gSave.busy}
        onSubmit={() => gSave.save({ path: `/inventory/receipts/${bill!.receipt.id}/bill`, idempotencyKey: grnKey, body: { supplier_ref: bill!.supplier_ref, amount: bill!.amount, tax: bill!.tax || '0', due_date: bill!.due_date || null, accept_difference: bill!.accept_difference, note: bill!.note } })}>
        {bill && <>
          <div className="small muted">{t('inv2.billHelp', { total: formatKWD(bill.receipt.total, lang) })}</div>
          <label className="field">{t('inv2.supplierRef')}<input className="input" dir="ltr" value={bill.supplier_ref} onChange={(e) => setBill({ ...bill, supplier_ref: e.target.value })} required /></label>
          <div className="two">
            <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={bill.amount} onChange={(e) => setBill({ ...bill, amount: e.target.value })} required /></label>
            <label className="field">{t('inv2.due')}<input className="input" type="date" value={bill.due_date} onChange={(e) => setBill({ ...bill, due_date: e.target.value })} /></label>
          </div>
          {has('tax') && <label className="field" style={{ maxWidth: 220 }}>{t('tax.inBill')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={bill.tax ?? ''} onChange={(e) => setBill({ ...bill, tax: e.target.value })} /></label>}
          {bill.amount && billGap !== '0.000' && <>
            <div className="notice">{t('inv2.billDiff', { v: formatKWD(billGap, lang) })}</div>
            {can('accounting.journal.post') ? <>
              <label className="chk">{t('inv2.acceptDiff')}<input type="checkbox" className="sw" checked={bill.accept_difference} onChange={(e) => setBill({ ...bill, accept_difference: e.target.checked })} /></label>
              {bill.accept_difference && <label className="field">{t('inv2.diffNote')}<input className="input" value={bill.note} onChange={(e) => setBill({ ...bill, note: e.target.value })} required /></label>}
            </> : <div className="cap muted">{t('inv2.diffNeedsAccountant')}</div>}
          </>}
          <ErrorText error={gSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!pay} title={t('inv2.pay')} onClose={() => setPay(null)} busy={gSave.busy}
        onSubmit={() => gSave.save({ path: `/inventory/bills/${pay!.receipt.bill!.id}/payments`, idempotencyKey: grnKey, body: { amount: pay!.amount, method: pay!.method, reference: pay!.reference, bank_id: pay!.bank_id } })}>
        {pay && <>
          <div className="seg">{(['cash', 'transfer'] as const).map((m) => <button type="button" key={m} className={pay.method === m ? 'on' : ''} onClick={() => setPay({ ...pay, method: m })}>{t(`inv2.pay_${m}`)}</button>)}</div>
          <div className="small muted">{t(`inv2.pay_${pay.method}_help`)}</div>
          <div className="two">
            <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} required /></label>
            {pay.method === 'transfer' && <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} required /></label>}
          </div>
          {pay.method === 'transfer' && <BankPick entity={branch?.legal_entity} value={pay.bank_id} onChange={(bank_id) => setPay({ ...pay, bank_id })} />}
          <ErrorText error={gSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!sup} title={sup?.id ? sup.name : t('inv2.addSupplier')} onClose={() => setSup(null)} busy={sSave.busy} onSubmit={() => sup && sSave.save({ path: sup.id ? `/inventory/suppliers/${sup.id}` : '/inventory/suppliers', method: sup.id ? 'PATCH' : 'POST', body: { name: sup.name, phone: sup.phone, ...(shop ? { code: sup.code } : {}) } })}>
        {sup && <>
          <label className="field">{t('inv2.supplier')}<input className="input" value={sup.name} onChange={(e) => setSup({ ...sup, name: e.target.value })} required /></label>
          <label className="field">{t('org.phone')}<input className="input" dir="ltr" value={sup.phone} onChange={(e) => setSup({ ...sup, phone: e.target.value })} /></label>
          {shop && <SupplierNo value={sup.code} onChange={(code) => setSup({ ...sup, code })} />}
          <ErrorText error={sSave.error} />
        </>}
      </Dialog>
    </>
  )
}
