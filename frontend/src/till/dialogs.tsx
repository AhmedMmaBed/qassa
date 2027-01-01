/** Windows of the retail till: held carts, earlier invoices, exchange, manager approval, variants and shortcuts. */
import { cardDigits, cardPin } from './cardRules'
import { useManagerCard } from './ManagerCard'
import { useSalonSettings } from '../pages/Settings'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type Customer, type Invoice } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { Dialog, Icon, nameOf } from '../components/ui'
import { formatKWD, fromFils, toFils } from '../money'
import { useOffline } from '../offline/OfflineProvider'
import type { RProduct } from '../pages/Products'
import { InvoiceDialog } from '../pages/Invoices'
import { SerialInput } from '../stock/common'
import { allowedKey, DEFAULT_KEYS, keyName, type Action, type CartLine } from './cart'

export type HeldCart = { lines: CartLine[]; customer: Customer | null; note: string }
type Held = { id: number; label: string; cart: HeldCart; total: string; created_by_name: string; created_at: string }
const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })

export const useHeld = (branch: number, on: boolean) => useQuery({ queryKey: ['held', branch], enabled: on, refetchInterval: 30000, queryFn: () => api<Held[]>(`/pos/held?branch_id=${branch}`) })

export function HeldDialog({ branch, onResume, onClose }: { branch: number; onResume: (c: HeldCart) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useHeld(branch, true)
  const qc = useQueryClient()
  const [err, setErr] = useState<unknown>(null)
  const card = useManagerCard(branch)
  const act = async (h: Held, action: 'resume' | 'cancel', headers: Record<string, string> = {}) => {
    setErr(null)
    try { const r = await api<Held>(`/pos/held/${h.id}/${action}`, { method: 'POST', headers }); if (action === 'resume') onResume(r.cart) }
    catch (e) { if (Object.keys(headers).length) throw e; setErr(e) }
    finally { qc.invalidateQueries({ queryKey: ['held'] }) }
  }
  return <Dialog open title={t('till.held')} onClose={onClose}>
    <ErrorText error={q.error || err} />
    <div className="list">{q.data?.map((h) => <div className="li" key={h.id}><div className="grow"><b>{h.label || h.cart.customer?.full_name || t('till.cartOf', { n: h.cart.lines.length })}</b>
      <div className="cap muted">{when(h.created_at, lang)} · {h.created_by_name} · {t('till.items', { n: h.cart.lines.length })}</div></div>
      <b className="money">{formatKWD(h.total, lang)}</b>
      <button type="button" className="btn sm primary" onClick={() => act(h, 'resume')}>{t('till.resume')}</button>
      <button type="button" className="btn sm ghost danger" aria-label={t('till.dropHeld')} onClick={() => card.ask('void', (headers) => act(h, 'cancel', headers), h.label || t('till.cartOf', { n: h.cart.lines.length }))}><Icon name="trash" /></button></div>)}</div>
    {q.data?.length === 0 && <div className="empty">{t('till.noHeld')}</div>}
    {card.dialog}
  </Dialog>
}

export type Exchange = { invoice: Invoice; returns: { invoice_line_id: number; amount: string; restock_qty: string; serials: string[] }[]; reason: string; worth: bigint }

/** Find an invoice by number, phone or name: reprint, return, collect or exchange. */
export function InvoiceFinder({ branch, onExchange, onClose }: { branch: number; onExchange?: (inv: Invoice) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<number | null>(null)
  const today = new Date(Date.now() - 4 * 3600e3).toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
  const list = useQuery({ queryKey: ['invoices', branch, 'till', q], queryFn: () => api<Invoice[]>(`/pos/invoices?branch_id=${branch}&date=${today}&q=${encodeURIComponent(q.trim())}`) })
  if (open) return <InvoiceDialog id={open} onClose={() => setOpen(null)} onExchange={onExchange} />
  return <Dialog open title={t('till.invoices')} onClose={onClose}>
    <input className="input" type="search" autoFocus placeholder={t('inv.search')} aria-label={t('inv.search')} value={q} onChange={(e) => setQ(e.target.value)}
      onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (list.data?.length === 1) setOpen(list.data[0].id) } }} />
    <ErrorText error={list.error} />
    <div className="list">{list.data?.slice(0, 20).map((i) => <button type="button" key={i.id} className="li btn ghost" style={{ textAlign: 'start' }} onClick={() => setOpen(i.id)}>
      <span className="grow"><b><bdi>{i.number}</bdi></b><span className="cap muted" style={{ display: 'block' }}>{when(i.issued_at, lang)}{i.customer_name && ` · ${i.customer_name}`}</span></span><b className="money">{formatKWD(i.total, lang)}</b></button>)}</div>
    {list.data?.length === 0 && <div className="empty">{t('common.empty')}</div>}
  </Dialog>
}

/** Which goods come back in the exchange. Their worth is what was really paid for them, after discounts. */
export function ExchangeDialog({ invoice, onPick, onClose }: { invoice: Invoice; onPick: (x: Exchange) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [qty, setQty] = useState<Record<number, string>>({})
  const [damaged, setDamaged] = useState<Record<number, boolean>>({})
  const [pieces, setPieces] = useState<Record<number, string[]>>({})
  const [reason, setReason] = useState('')
  const rows = invoice.lines.filter((l) => toFils(l.line_total) > toFils(l.returned))
  const worth = (l: Invoice['lines'][number]) => {
    const want = toFilsSafe(qty[l.id]), all = toFils(String(l.qty)), left = toFils(l.line_total) - toFils(l.returned)
    const v = want >= all ? left : (toFils(l.line_total) * want * 2n + all) / (all * 2n)       // half up, like the server's money
    return v > left ? left : v
  }
  const picked = rows.filter((l) => worth(l) > 0n)
  const total = picked.reduce((a, l) => a + worth(l), 0n)
  const owed = total - toFils(invoice.state.balance)          // an unpaid invoice is settled first
  return <Dialog open title={t('till.exchangeOf', { n: invoice.number })} onClose={onClose} submitLabel={t('till.chooseNew')} busy={!picked.length || !reason.trim() || rows.some((l) => toFilsSafe(qty[l.id]) > toFils(String(l.qty)) || (!!l.serials?.length && !damaged[l.id] && toFilsSafe(qty[l.id]) > 0n && (pieces[l.id]?.length ?? 0) !== Number(qty[l.id])))}
    onSubmit={() => onPick({ invoice, reason: reason.trim(), worth: owed > 0n ? owed : 0n,
      returns: picked.map((l) => ({ invoice_line_id: l.id, amount: fromFils(worth(l)), restock_qty: l.kind === 'product' && !damaged[l.id] ? qty[l.id] : '0', serials: damaged[l.id] ? [] : pieces[l.id] ?? [] })) })}>
    <p className="small muted">{t('till.exchangeHelp')}</p>
    <div className="list">{rows.map((l) => <div className="li" key={l.id}><div className="grow"><b>{nameOf(l, lang)}</b><div className="cap muted"><bdi>{l.qty}</bdi> {l.unit_name} · {formatKWD(l.line_total, lang)}</div>
      {l.kind === 'product' && toFilsSafe(qty[l.id]) > 0n && <label className="cap row"><input type="checkbox" checked={!!damaged[l.id]} onChange={(e) => setDamaged({ ...damaged, [l.id]: e.target.checked })} />{t('till.damaged')}</label>}
      <BoughtBack line={l} />{!!l.serials?.length && !damaged[l.id] && <PieceChoice line={l} value={pieces[l.id] ?? []} onChange={(v) => { setPieces({ ...pieces, [l.id]: v }); setQty({ ...qty, [l.id]: v.length ? String(v.length) : '' }) }} />}</div>
      <label className="field" style={{ width: 90 }}>{t('till.back')}<input className="input" dir="ltr" inputMode="decimal" value={qty[l.id] ?? ''} placeholder="0" onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} /></label></div>)}</div>
    <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></label>
    <div className="tot big"><span>{t('till.worth')}</span><span className="money">{formatKWD(owed > 0n ? owed : 0n, lang)}</span></div>
  </Dialog>
}
const toFilsSafe = (v?: string) => { try { return toFils(v) } catch { return 0n } }

/** Which pieces of the line came back. */
/** Pieces of a line the shop has bought again from the customer: money given back for them now would be paid twice. */
export function BoughtBack({ line }: { line: Invoice['lines'][number] }) {
  const { t } = useTranslation()
  return line.bought_back?.length ? <div className="notice bad small"><Icon name="alert" />{t('inv.boughtBack', { s: line.bought_back.join(', ') })}</div> : null
}

export function PieceChoice({ line, value, onChange }: { line: Invoice['lines'][number]; value: string[]; onChange: (v: string[]) => void }) {
  const { t } = useTranslation()
  return <div><div className="cap muted">{t('stk.whichPieces')}</div><div className="row chips">{line.serials!.filter((s) => !line.bought_back?.includes(s.serial)).map((s) => { const on = value.includes(s.serial); return <button type="button" key={s.id} aria-pressed={on} className={`pill ${on ? 'good' : 'mute'}`}
    onClick={() => onChange(on ? value.filter((x) => x !== s.serial) : [...value, s.serial])}><bdi>{s.serial}</bdi></button> })}</div></div>
}

/** The serial numbers of a cart line: scanned, or picked from what is on the shelf by whoever may see the stock. */
export function PiecesDialog({ line, branch, need, onSave, onClose }: { line: { product: { id: number; name_ar: string; name_en: string; track_serial?: boolean }; serials?: string[] }; branch: number; need?: number; onSave: (v: string[]) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const [v, setV] = useState(line.serials ?? [])
  const q = useQuery({ queryKey: ['serials', 'till', branch, line.product.id], enabled: can('inventory.view') && !!line.product.track_serial, queryFn: () => api<{ results: { serial: string }[] }>(`/stock/serials?branch_id=${branch}&warehouse_id=0&product_id=${line.product.id}&status=in_stock&page_size=200`) })
  return <Dialog open title={`${t('stk.serials')}: ${nameOf(line.product, i18n.language)}`} onClose={onClose} onSubmit={() => onSave(v)} submitLabel={t('till.useThem')} busy={!v.length || (need !== undefined && v.length !== need)}>
    <SerialInput autoFocus value={v} onChange={setV} need={need} known={q.data?.results.map((s) => s.serial)} /></Dialog>
}

/** A manager types their PIN here; the cashier stays signed in. Works only on a registered till. */
export function ApprovalDialog({ branch, cart, kind, total, onApproved, onClose }: { branch: number; cart: object; kind: 'sale' | 'quotation'; total?: string; onApproved: (token: string, by: string, total: string) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const { device } = useOffline()
  const headers: Record<string, string> = device ? { 'X-Device': `${device.id}.${device.secret}` } : {}
  const q = useQuery({ queryKey: ['approvers', device?.id], enabled: !!device, retry: false, queryFn: () => api<{ id: number; name: string }[]>('/pos/approvals', { headers }) })
  const [who, setWho] = useState<number | null>(null)
  const [pin, setPin] = useState('')
  const tillSet = useSalonSettings(branch).data
  const byCard = !!tillSet?.till_card, withPin = byCard && cardPin('discount', tillSet)
  const pinRef = useRef<HTMLInputElement>(null)
  const [mcard, setMcard] = useState('')
  const cardRef = useRef<HTMLInputElement>(null)
  useEffect(() => { const h = window.setTimeout(() => cardRef.current?.focus(), 50); return () => window.clearTimeout(h) }, [byCard])      // after the window has taken the focus
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const id = who ?? q.data?.[0]?.id
  const go = async () => {
    if (busy) return
    if (mcard && withPin && pin.length < 4) { pinRef.current?.focus(); return }
    setBusy(true); setErr(null)
    try { const r = await api<{ approval: string; by: string; total: string }>('/pos/approvals', mcard ? { method: 'POST', headers: { 'X-Manager-Card': mcard, ...(withPin ? { 'X-Manager-Pin': pin } : {}) }, body: { cart, kind } } : { method: 'POST', headers, body: { membership_id: id, pin, cart, kind } }); onApproved(r.approval, r.by, r.total) }
    catch (e) { setErr(e); setPin(''); const again = !!mcard && e instanceof ApiError && ['card_pin_wrong', 'card_pin_needed'].includes(e.code); if (!again) setMcard(''); window.setTimeout(() => (again ? pinRef : cardRef).current?.focus(), 50) } finally { setBusy(false) }
  }
  const ready = !!device && !!q.data?.length
  return <Dialog open title={t('till.approval')} onClose={onClose} onSubmit={ready || byCard ? go : undefined} submitLabel={t('till.approve')} busy={busy || ((!mcard || withPin) && pin.length < 4)}>
    {byCard && <><label className="field">{t('mcard.scan')}<input ref={cardRef} className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" name="manager-card" value={mcard}
      onChange={(e) => setMcard(cardDigits(e.target.value))} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (mcard) void go() } }} /></label>
      {!ready && withPin && <label className="field">{t('till.pin')}<input ref={pinRef} className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" name="manager-pin" maxLength={6} value={pin}
        onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (mcard) void go() } }} /></label>}
      {!ready && total && <div className="tot big"><span>{t('pos.total')}</span><span className="money">{formatKWD(total, i18n.language as 'ar' | 'en')}</span></div>}{!ready && <ErrorText error={err} />}{ready && !mcard && <div className="cap muted">{t('mcard.orPin')}</div>}</>}
    {!byCard && !device && <div className="notice">{t('till.approvalDevice')}</div>}
    {!byCard && q.data?.length === 0 && <div className="notice">{t('till.approvalNobody')}</div>}
    <ErrorText error={q.error} />
    {ready && <><p className="small muted">{t('till.approvalHelp')}</p>
      {total && <div className="tot big"><span>{t('pos.total')}</span><span className="money">{formatKWD(total, i18n.language as 'ar' | 'en')}</span></div>}
      {!mcard && <label className="field">{t('till.manager')}<select className="input" value={id} onChange={(e) => setWho(Number(e.target.value))}>{q.data!.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>}
      <label className="field">{t('till.pin')}<input ref={pinRef} className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" autoFocus={!byCard} maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} /></label>
      <ErrorText error={err} /></>}
  </Dialog>
}

/** Size and colour: one row of buttons per attribute, then the variant that has them all. */
export function VariantDialog({ model, branch, onPick, onClose }: { model: RProduct; branch: number; onPick: (p: RProduct) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useQuery({ queryKey: ['till-variants', model.id, branch], queryFn: () => api<{ results: RProduct[] }>(`/retail/products?till=true&parent=${model.id}&branch_id=${branch}&page_size=200`) })
  const [want, setWant] = useState<Record<string, string>>({})
  const rows = q.data?.results ?? []
  const axes = [...new Set(rows.flatMap((v) => Object.keys(v.attributes)))]
  const fits = (v: RProduct, but?: string) => Object.entries(want).every(([a, x]) => a === but || v.attributes[a] === x)
  const hits = rows.filter((v) => fits(v))
  const one = hits.length === 1 && axes.every((a) => want[a]) ? hits[0] : null
  return <Dialog open title={nameOf(model, lang)} onClose={onClose} onSubmit={one ? () => onPick(one) : undefined} submitLabel={t('till.addToCart')}>
    {model.image_url && <img src={model.image_url} alt="" style={{ maxHeight: 180, borderRadius: 14, objectFit: 'cover' }} />}
    <ErrorText error={q.error} />
    {axes.map((a) => <div key={a}><div className="small muted" style={{ marginBottom: 6 }}>{a === 'size' || a === 'color' ? t(`ret.${a}`) : a}</div>
      <div className="row" style={{ flexWrap: 'wrap' }}>{[...new Set(rows.map((v) => String(v.attributes[a] ?? '')))].filter(Boolean).map((x) => {
        const left = rows.some((v) => v.attributes[a] === x && fits(v, a) && (!v.stocked || Number(v.stock ?? 0) > 0))
        return <button type="button" key={x} aria-pressed={want[a] === x} className={`btn ${want[a] === x ? 'primary' : ''}`} style={left ? undefined : { opacity: .45 }}
          onClick={() => setWant(want[a] === x ? Object.fromEntries(Object.entries(want).filter(([k]) => k !== a)) : { ...want, [a]: x })}>{x}</button> })}</div></div>)}
    {one && <div className="tot big"><span>{t('till.inStock', { n: one.stock ?? '—' })}</span><span className="money">{one.sale_price ? formatKWD(one.sale_price, lang) : t('inv2.openPrice')}</span></div>}
    {q.data && rows.length === 0 && <div className="empty">{t('ret.noMatch')}</div>}
  </Dialog>
}

export function KeysDialog({ keys, onSave, onClose }: { keys: Record<Action, string>; onSave: (k: Record<Action, string>) => void; onClose: () => void }) {
  const { t } = useTranslation()
  const [k, setK] = useState(keys)
  const twice = new Set(Object.values(k)).size !== Object.values(k).length
  return <Dialog open title={t('till.keys')} onClose={onClose} onSubmit={() => onSave(k)} busy={twice}>
    <p className="small muted">{t('till.keysHelp')}</p>
    <div className="list">{(Object.keys(DEFAULT_KEYS) as Action[]).map((a) => <label className="li" key={a}><span className="grow">{t(`till.key.${a}`)}</span>
      <input className="input" dir="ltr" readOnly style={{ width: 150, textAlign: 'center' }} value={k[a]} onKeyDown={(e) => {
        if (e.key === 'Tab') return
        e.preventDefault(); e.stopPropagation(); const n = keyName(e); if (n && allowedKey(n)) setK({ ...k, [a]: n }) }} /></label>)}</div>
    {twice && <div className="notice bad">{t('till.keysTwice')}</div>}
    <button type="button" className="btn sm ghost" onClick={() => setK(DEFAULT_KEYS)}>{t('till.keysReset')}</button>
  </Dialog>
}

/** Find a customer or add one with a name and a number. Never needed for a walk-in sale. */
export function CustomerBox({ customer, onChange, inputId, children }: { customer: Customer | null; onChange: (c: Customer | null) => void; inputId: string; children?: React.ReactNode }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const [name, setName] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const found = useQuery({ queryKey: ['customers', q], enabled: q.trim().length >= 2 && !customer, queryFn: () => api<Customer[]>(`/customers?q=${encodeURIComponent(q.trim())}`) })
  const phone = q.replace(/\D/g, '')
  const add = async () => { setErr(null); try { onChange(await api<Customer>('/customers', { method: 'POST', body: { full_name: name.trim(), phone, add_self: false } })); setQ(''); setName('') } catch (e) { setErr(e) } }
  if (customer) return <div className="li"><span className="av">{customer.full_name[0]}</span><div className="grow"><b>{customer.full_name}</b> <bdi className="cap muted">+{customer.phone}</bdi>{children}</div>
    <button type="button" className="btn sm ghost" aria-label={t('till.noCustomer')} onClick={() => onChange(null)}><Icon name="close" /></button></div>
  return <div><input id={inputId} className="input" type="search" placeholder={t('pos.customer')} aria-label={t('pos.customer')} value={q} onChange={(e) => setQ(e.target.value)}
    onKeyDown={(e) => { if (e.key === 'Enter' && found.data?.length === 1) { onChange(found.data[0]); setQ('') } }} />
    {q.trim().length >= 2 && !!found.data?.length && <div className="list">{found.data.slice(0, 5).map((c) => <button type="button" key={c.id} className="li btn ghost" style={{ justifyContent: 'flex-start' }} onClick={() => { onChange(c); setQ('') }}>
      <b>{c.full_name}</b> <bdi className="cap muted">+{c.phone}</bdi></button>)}</div>}
    {found.data?.length === 0 && phone.length >= 8 && can('customers.manage') && <div className="row" style={{ marginTop: 6 }}><input className="input grow" placeholder={t('cust.name')} aria-label={t('cust.name')} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="button" className="btn sm" disabled={!name.trim()} onClick={add}><Icon name="user-plus" />{t('till.newCustomer')}</button></div>}
    <ErrorText error={err || found.error} /></div>
}
