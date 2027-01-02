import { cashProblem } from '../cashLimit'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { Head, Icon, nameOf, useToast } from '../components/ui'
import { NOTHING, useDisplay, type Shown } from '../display/publish'
import { direct, openDrawer, useHardware } from '../hardware/hardware'
import { weighs, WeighButton } from '../hardware/WeighButton'
import { formatKWD, fromFils, toFils } from '../money'
import { Rounding } from '../till/Rounding'
import { cashExtra, roundCash } from '../till/rounding'
import { changeBundle, getBundle, saveSale, type Bundle, type Device } from '../offline/engine'
import { useOffline } from '../offline/OfflineProvider'
import { bill, cartProduct, index, receiptLines, scan as read, search, takeStock, type ShopProduct } from '../offline/retail'
import { inApp, printReceipt } from '../print'
import { fillReceipt } from '../receiptText'
import { addProduct, badAmount, addQty, balanced, paymentsBody, settle, trimQty, type CartLine, type Payment } from '../till/cart'
import { OnePress } from '../till/OnePress'
import { asksNumber, askNumber, knetNumber, oneRow, type Quick } from '../till/onePress'
import { useTraining } from './Settings'

const fils = (v: string) => { try { return v.trim() ? toFils(v) : 0n } catch { return -1n } }
const inCash = (rows: { method: string; fils: bigint }[]) => rows.filter((p) => p.method === 'cash').reduce((a, p) => a + p.fils, 0n)
const cash = (): Payment[] => [{ key: 'first', method: 'cash', amount: null, reference: '' }]
type Done = { ref: string; at: string; lines: { name: string; qty: string; unit: string; gross: string; off: string }[]; discount: string; total: string; tax: string | null; pays: { name: string; amount: string }[]; rounding: bigint; change: string; customer: string; cash: boolean }

/** The shop till without internet: scan, weigh, sell and print from the saved snapshot. The cart is the one the online till was
 *  holding, and goes back to it when the connection returns. What needs the server (serial numbers, gift cards, store credit,
 *  sales on account, returns) waits for it. */
export default function OfflineRetailPOS({ device, bundle: b, onBundle, onBusy }: { device: Device; bundle: Bundle; onBundle: (b: Bundle | undefined) => void; onBusy?: (x: boolean) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can, membership } = useAuth()
  const { branch } = useBranch()
  const { pendingCount, refresh } = useOffline()
  const training = useTraining()
  const toast = useToast()
  const hw = useHardware()
  const shop = b.retail!
  const x = useMemo(() => index(shop), [shop])
  const [lines, setLines] = useState<CartLine[]>([])
  const [custId, setCustId] = useState<number | null>(null)
  const [cq, setCq] = useState('')
  const [text, setText] = useState('')
  const [coupon, setCoupon] = useState('')
  const [points, setPoints] = useState('')
  const [pays, setPays] = useState<Payment[]>(cash)
  const [tendered, setTendered] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<Done | null>(null)
  const box = useRef<HTMLInputElement>(null)
  const focus = () => setTimeout(() => box.current?.focus(), 30)

  // the same place the online till keeps its cart
  const key = `qassa.till.${membership?.tenant_id}.${branch?.id}`
  const loaded = useRef('')
  useEffect(() => {
    if (loaded.current === key) return
    loaded.current = key
    try { const c = JSON.parse(localStorage.getItem(key) ?? 'null') as { lines: CartLine[]; customer: { id: number } | null } | null; if (c?.lines?.length) { setLines(c.lines); if (c.customer && b.customers.some((y) => y.id === c.customer!.id)) setCustId(c.customer.id) } } catch { /* nothing saved */ }
  }, [key, b])
  const customer = b.customers.find((c) => c.id === custId) ?? null
  useEffect(() => {
    if (loaded.current !== key) return
    try { if (lines.length) localStorage.setItem(key, JSON.stringify({ lines, customer: customer && { id: customer.id, full_name: customer.full_name, phone: customer.phone }, note: '' })); else localStorage.removeItem(key) } catch { /* private mode */ }
  }, [lines, customer, key])
  useEffect(() => { onBusy?.(!!done); return () => onBusy?.(false) }, [done, onBusy])
  useEffect(() => { document.body.classList.add('till'); return () => document.body.classList.remove('till') }, [])

  const boss = can('pos.discount.override')
  const got = bill(lines, b, x, { group: customer?.group, coupon, points: Number(points) || 0, customerPoints: customer?.points ?? 0, boss })
  const rows = settle(pays, got.total)
  const cashDue = inCash(rows)
  const extra = cashExtra(paymentsBody(pays, got.total), got.total, b.cash_rounding)
  const back = tendered ? fils(tendered) - cashDue - extra : null
  const own = shop.methods
  const refNeeded = (m: string) => m === 'transfer' || (m === 'knet' && b.knet_reference !== false) || own.some((y) => m === `custom:${y.id}` && y.needs_reference)
  const cashBad = cashProblem(b.cash_rules, got.total, cashDue)
  const oneCashBad = cashProblem(b.cash_rules, got.total, got.total)
  // what stops the sale whatever it is paid with, and what stops this way of paying
  const stops = [...(b.shift_open === false ? ['no_open_session'] : []), ...got.problems]
  const problems = [...(cashBad ? [cashBad.code] : []), ...stops, ...(rows.some((p) => p.fils > 0n && refNeeded(p.method) && !p.reference.trim()) ? ['payment_reference_required'] : []), ...(back !== null && back < 0n ? ['tendered_short'] : [])]
  const maySell = lines.length > 0 && !stops.length && !busy
  const canSell = lines.length > 0 && !problems.length && !busy && balanced(pays, got.total)

  const shown: Shown = done ? { ...NOTHING, status: 'paid', total: done.total, change: done.change } : lines.length ? { ...NOTHING, status: 'cart', subtotal: fromFils(got.subtotal), discount: fromFils(got.discount), total: fromFils(got.total),
    lines: got.lines.map((l, i) => ({ name: nameOf(lines[i].product, lang), qty: l.qty || '0', unit: l.unit || lines[i].product.unit_name, price: fromFils(l.price), total: fromFils(l.total) })), offers: got.lines.flatMap((l) => (l.offer ? [{ name: nameOf(l.offer.offer, lang), amount: fromFils(l.offer.amount) }] : [])) } : NOTHING
  useDisplay(shown, false)

  const put = (p: ShopProduct, o: { unit_id?: number | null; qty?: string; label?: string } = {}) => { setLines((l) => addProduct(l, cartProduct(p), o)); setErr(''); setText(''); focus() }
  const enter = () => {
    const code = text.trim()
    if (!code) return
    const hit = read(shop, x, code)
    if (hit) { put(hit.product, { unit_id: hit.unit_id, qty: hit.qty ?? '1', label: hit.label ?? undefined }); return }
    const some = search(shop, code, 2)
    if (some.length === 1) put(some[0]); else if (!some.length) { setErr('barcode_unknown'); setText('') }
  }
  const set = (k: string, p: Partial<CartLine>) => setLines((all) => all.map((l) => (l.key === k ? { ...l, ...p } : l)))
  const drop = (k: string) => setLines((all) => all.filter((l) => l.key !== k))
  const reset = () => { setLines([]); setCustId(null); setCq(''); setText(''); setCoupon(''); setPoints(''); setPays(cash()); setTendered(''); setErr(''); focus() }
  const methods: [string, string][] = [['cash', t('pos.m.cash')], ['knet', t('pos.m.knet')], ['transfer', t('pos.m.transfer')], ...own.map((m): [string, string] => [`custom:${m.id}`, nameOf(m, lang)])]

  const sell = async () => { if (canSell) await keep(pays, tendered ? fils(tendered) : null) }
  const onePress = (m: Quick) => {
    if (!maySell) return
    const number = m === 'knet' ? knetNumber(pays[0].method, pays[0].reference) : '', row = oneRow(m, number)
    setPays(row); setTendered('')
    if (asksNumber(m, refNeeded('knet'), number)) askNumber(); else keep(row, null)
  }
  const keep = async (pays: Payment[], given: bigint | null) => {
    const rows = settle(pays, got.total), cashDue = inCash(rows), body = paymentsBody(pays, got.total), extra = cashExtra(body, got.total, b.cash_rounding), sent = roundCash(body, got.total, b.cash_rounding)
    const back = given === null ? null : given - cashDue - extra
    setBusy(true); setErr('')
    try {
      const at = new Date().toISOString()
      const print: Omit<Done, 'ref'> = { at, lines: got.lines.map((l, i) => ({ name: nameOf(lines[i].product, lang), qty: l.qty, unit: l.unit || lines[i].product.unit_name, gross: fromFils(l.gross - l.label), off: fromFils(l.gross - l.label - l.total) })),
        discount: fromFils(got.discount - got.lines.reduce((a, l) => a + l.label, 0n)), total: fromFils(got.total), tax: got.tax === null ? null : fromFils(got.tax), change: back !== null && back > 0n ? fromFils(back) : '0.000', customer: customer?.full_name ?? '',
        pays: rows.filter((p) => p.fils > 0n).map((p, i) => ({ name: methods.find(([m]) => m === p.method)?.[1] ?? '', amount: sent[i].amount })), rounding: extra, cash: cashDue > 0n }
      const sale = await saveSale(device, { lines: receiptLines(lines, got), payments: sent, customer_id: custId, beneficiary_id: null, coupon_code: got.coupon > 0n ? coupon.trim().toUpperCase() : '', redeem_points: got.points,
        tip: '0', tip_staff_id: null, total: fromFils(got.total) }, print)
      // the receipt is safe on this computer from here on; the rest only keeps the screen up to date
      const cart = lines, used = got.coupon > 0n ? coupon.trim().toUpperCase() : '', spent = got.points, who = custId
      setDone({ ...print, ref: String(sale.printed.ref) }); reset()
      await changeBundle(membership!.tenant_id, branch!.id, (z) => {
        takeStock(z, cart, got)
        const c = z.coupons.find((y) => y.code.toUpperCase() === used); if (c && c.left !== null) c.left = Math.max(0, c.left - 1)
        const p = z.customers.find((y) => y.id === who); if (p) p.points -= spent
      }).catch(() => undefined)
      onBundle(await getBundle(membership!.tenant_id, branch!.id).catch(() => undefined) ?? b)
      refresh()
    } catch { setErr('offline_save_failed') } finally { setBusy(false) }
  }
  const printed = useRef('')
  useEffect(() => {
    if (!done || printed.current === done.ref) return
    printed.current = done.ref
    const p = hw.receipt
    if (inApp()) return
    if (direct(p) && p.settings.auto) printReceipt(() => window.print(), { drawer: done.cash }).catch(() => undefined)
    else if (direct(p) && p.settings.drawer && done.cash) openDrawer(p).catch(() => undefined)
  }, [done, hw.receipt])

  if (!branch || !membership) return null
  if (done) {
    const rv = { salon: membership.tenant_name, branch: nameOf(branch, lang), customer: done.customer, number: done.ref, date: '', total: formatKWD(done.total, lang), cr: b.commercial_registration ?? '' }
    const some = (v?: string) => fillReceipt(v ?? '', rv).split('\n').filter(Boolean).map((l, i) => <div key={i} className="cap">{l}</div>)
    return <div className="card" style={{ maxWidth: 420, margin: '0 auto' }}>
      <div id="receipt">
        <div className="rc"><b>{membership.tenant_name}</b>{training && <b>{t('train.receipt')}</b>}<div>{nameOf(branch, lang)}</div>{some((lang === 'en' && b.receipt_header_en) || b.receipt_header_ar)}<div className="cap">{done.ref} · {new Date(done.at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { timeZone: 'Asia/Kuwait' })}</div></div>
        <div className="rc cap">{t('off.provisional')}</div><hr />
        {done.lines.map((l, i) => <div key={i}><div className="r"><span>{l.name} <bdi>{l.qty}</bdi> {l.unit}</span><span className="money">{formatKWD(l.gross, lang)}</span></div></div>)}
        <hr />{done.discount !== '0.000' && <div className="r"><span>{t('pos.discount')}</span><span className="money">-{formatKWD(done.discount, lang)}</span></div>}
        <div className="r"><b>{t('pos.total')}</b><b className="money">{formatKWD(done.total, lang)}</b></div>
        {done.tax !== null && <div className="r cap"><span>{t('tax.included')}</span><span className="money">{formatKWD(done.tax, lang)}</span></div>}
        {b.show_payments_on_receipt !== false && done.pays.map((p, i) => <div className="r" key={i}><span>{p.name}</span><span className="money">{formatKWD(p.amount, lang)}</span></div>)}
        {done.rounding !== 0n && <div className="r"><span>{t('till.rounding')}</span><span className="money">{formatKWD(fromFils(done.rounding), lang)}</span></div>}
        {done.change !== '0.000' && <div className="r"><span>{t('pos.change')}</span><span className="money">{formatKWD(done.change, lang)}</span></div>}
        <hr />{shop.tax && <div className="rc cap">{t('tax.number')} <bdi>{shop.tax.number}</bdi></div>}{b.commercial_registration && <div className="rc cap">{t('set.crShort')} <bdi>{b.commercial_registration}</bdi></div>}
        <div className="rc">{some((lang === 'en' && b.receipt_footer_en) || b.receipt_footer_ar)}{!b.receipt_footer_ar && t('inv.thanks')}</div>
      </div>
      <div className="row" style={{ marginTop: 12 }}><button className="btn" onClick={() => printReceipt(() => window.print()).catch(() => undefined)}><Icon name="printer" />{t('inv.print')}</button>
        <button className="btn brand grow" autoFocus onClick={() => { setDone(null); focus() }}>{t('off.next')}</button></div></div>
  }
  const people = cq.trim().length < 2 ? [] : b.customers.filter((c) => c.full_name.toLowerCase().includes(cq.trim().toLowerCase()) || c.phone.includes(cq.trim())).slice(0, 5)
  const term = text.trim()
  const tiles = term.length > 1 ? search(shop, term, 12) : lines.length ? [] : shop.products.filter((p) => p.fav).slice(0, 24)
  const minutes = Math.max(0, Math.round((Date.now() - new Date(b.generated_at).getTime()) / 60000))
  const mayDiscount = can('pos.discount.line') || boss
  return <div className="rpos fast">
    <Head title={t('nav.pos')} sub={`${nameOf(branch, lang)} · ${t('off.mode')}`} />
    <div className="notice bad"><Icon name="alert" />{t('off.banner', { n: pendingCount, age: minutes < 60 ? t('off.minutes', { n: minutes }) : t('off.hours', { n: Math.round(minutes / 60) }) })}</div>
    <div className="pos">
      <div className="tleft">
        <div className="scanbox"><Icon name="search" /><input ref={box} className="input" autoFocus autoComplete="off" placeholder={t('till.scan')} aria-label={t('till.scan')} value={text} onChange={(e) => { setText(e.target.value); setErr('') }}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); enter() } if (e.key === 'Escape') setText('') }} /></div>
        {err && <div className="notice bad" role="alert">{t(`errors.${err}`)}</div>}
        {tiles.length > 0 && <div className="grid items small">{tiles.map((p) => <button type="button" key={p.id} className="item" disabled={!!p.serial || !!p.restricted} title={p.restricted ? t('errors.offline_restricted') : p.serial ? t('errors.offline_serial') : undefined} onClick={() => put(p)}><span className="ic"><Icon name="box" /></span><b>{nameOf(p, lang)}</b>
          {p.stocked && <span className={`stk pill ${fils(p.stock ?? '0') > 0n ? 'mute' : 'warn'}`}><bdi>{p.stock}</bdi></span>}<span className="money">{p.open_price ? t('inv2.openPrice') : p.prices['']?.[0] ? formatKWD(p.prices[''][0][1], lang) : ''}</span></button>)}</div>}
        <div className="tw rtable"><table><thead><tr><th>{t('till.item')}</th><th>{t('pos.qty')}</th><th className="n">{t('svc.price')}</th>{mayDiscount && <th className="n">{t('pos.discount')}</th>}<th className="n">{t('till.lineTotal')}</th><th /></tr></thead><tbody>
          {lines.map((l, i) => { const r = got.lines[i], p = r.product, short = p?.stocked && fils(p.stock ?? '0') * 1000n < fils(r.qty || '0') * fils(p.units.find((u) => u.id === l.unit_id)?.factor ?? '1'); return <tr key={l.key}>
            <td><b>{nameOf(l.product, lang)}</b><div className="cap muted"><bdi>{l.product.sku}</bdi>{r.special && <> · <span className="pill info">{t('till.specialPrice')}</span></>}{r.offer && <> · <span className="pill good" style={{ whiteSpace: 'normal' }}>{nameOf(r.offer.offer, lang)} -{formatKWD(fromFils(r.offer.amount), lang)}</span></>}
              {short && <> · <span className="pill warn">{t('off.short', { n: p.stock })}</span></>}</div>{r.problem && <span className="pill bad" style={{ whiteSpace: 'normal' }}>{t(`errors.${r.problem}`)}</span>}</td>
            <td><div className="qty"><button type="button" aria-label="-" disabled={!!l.barcode} onClick={() => (fils(l.qty) > 1000n ? set(l.key, { qty: trimQty(fromFils(fils(l.qty) - 1000n)) }) : drop(l.key))}>−</button>
              <input className="input" dir="ltr" inputMode="decimal" aria-label={t('pos.qty')} readOnly={!!l.barcode} value={l.barcode ? r.qty : l.qty} onFocus={(e) => e.target.select()} onChange={(e) => set(l.key, { qty: e.target.value.replace(/[^\d.]/g, '') })} onKeyDown={(e) => { if (e.key === 'Enter') box.current?.focus() }} />
              <button type="button" aria-label="+" disabled={!!l.barcode} onClick={() => set(l.key, { qty: addQty(l.qty, '1') })}>+</button></div>
              {weighs(l) && <WeighButton onWeight={(q) => set(l.key, { qty: q })} />}
              {p && p.units.length > 0 && !l.barcode ? <select className="input mini" aria-label={t('till.unit')} value={l.unit_id ?? ''} onChange={(e) => set(l.key, { unit_id: Number(e.target.value) || null })}><option value="">{(lang === 'en' && p.unit_name_en) || p.unit_name}</option>
                {p.units.map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)} ({trimQty(u.factor)})</option>)}</select> : <span className="cap muted">{(lang === 'en' && l.product.unit_name_en) || l.product.unit_name}</span>}</td>
            <td className="n money">{l.unit_price !== undefined ? <input className="input mini" dir="ltr" inputMode="decimal" autoFocus placeholder="0.000" aria-label={t('pos.enterPrice')} value={l.unit_price} onChange={(e) => set(l.key, { unit_price: e.target.value.replace(/[^\d.]/g, '') })} />
              : <>{formatKWD(fromFils(r.price), lang)}{l.override_price !== undefined && <div><button type="button" className="btn ghost sm" onClick={() => set(l.key, { override_price: undefined })}>{t('till.listPrice')}</button></div>}</>}</td>
            {mayDiscount && <td className="n"><input className="input mini" dir="ltr" inputMode="decimal" placeholder="0" aria-label={t('pos.discount')} value={l.discount} onChange={(e) => set(l.key, { discount: e.target.value.replace(/[^\d.]/g, '') })} /></td>}
            <td className="n money"><b>{formatKWD(fromFils(r.total), lang)}</b></td>
            <td><button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => drop(l.key)}><Icon name="close" /></button></td></tr> })}
          {!lines.length && <tr><td colSpan={6} className="empty">{t('till.empty')}</td></tr>}</tbody></table></div>
      </div>
      <div className="card cart">
        <div className="row sb"><h2>{t('pos.invoice')}</h2><button className="btn ghost sm danger" onClick={reset}>{t('pos.clear')}</button></div>
        {customer ? <div className="li"><span className="av">{customer.full_name[0]}</span><div className="grow"><b>{customer.full_name}</b><div className="cap muted">{customer.points > 0 && <>⭐ <bdi>{customer.points}</bdi> {t('pos.pointsUnit')} · </>}{t('off.asOfSnapshot')}</div></div>
          <button className="btn sm ghost" aria-label={t('till.remove')} onClick={() => { setCustId(null); setPoints('') }}><Icon name="close" /></button></div>
          : <><input className="input" placeholder={t('pos.customer')} aria-label={t('pos.customer')} value={cq} onChange={(e) => setCq(e.target.value)} />
            {people.length > 0 && <div className="list">{people.map((c) => <button key={c.id} className="li btn ghost" style={{ justifyContent: 'flex-start' }} onClick={() => { setCustId(c.id); setCq('') }}><b>{c.full_name}</b> <bdi className="cap muted">+{c.phone}</bdi></button>)}</div>}
            <div className="cap muted">{t('off.noNewCustomers')}</div></>}
        <details><summary className="small muted">{t('till.moreOptions')}</summary><div className="two" style={{ marginTop: 8 }}><input className="input" dir="ltr" placeholder={t('pos.coupon')} aria-label={t('pos.coupon')} style={{ textTransform: 'uppercase' }} value={coupon} onChange={(e) => setCoupon(e.target.value)} />
          {customer && customer.points > 0 ? <input className="input" dir="ltr" inputMode="numeric" placeholder={t('pos.redeemPoints', { n: customer.points })} value={points} onChange={(e) => setPoints(e.target.value.replace(/\D/g, ''))} /> : <span />}</div></details>
        {got.discount > 0n && <><div className="tot"><span className="muted">{t('pos.subtotal')}</span><span className="money">{formatKWD(fromFils(got.subtotal), lang)}</span></div><div className="tot"><span className="muted">{t('pos.discount')}</span><span className="money">-{formatKWD(fromFils(got.discount), lang)}</span></div></>}
        {got.tax !== null && got.total > 0n && <div className="cap muted">{t('tax.included')}: <span className="money">{formatKWD(fromFils(got.tax), lang)}</span></div>}
        <div className="tot big" aria-live="polite"><span>{t('pos.total')}</span><span className="money">{formatKWD(fromFils(got.total), lang)}</span></div>
        {b.till_one_press && pays.length === 1 && <OnePress due={got.total} round={b.cash_rounding} ready={maySell} noCash={oneCashBad ? t(`errors.${oneCashBad.code}`, { limit: oneCashBad.limit }) : undefined} onPay={onePress} />}
        <div className="pay">{methods.map(([m, name]) => <button type="button" key={m} className={rows.some((p) => p.method === m) ? 'on' : ''} onClick={() => { if (pays.length === 1) { setPays([{ key: crypto.randomUUID(), method: m, amount: null, reference: '' }]); setTendered('') } else if (!pays.some((p) => p.method === m)) setPays([...pays.filter((p) => p.amount !== null), { key: crypto.randomUUID(), method: m, amount: null, reference: '' }]) }}>{name}</button>)}</div>
        {pays.length > 1 && rows.map((p) => <div className="row" key={p.key} style={{ flexWrap: 'nowrap' }}><span className="grow small">{methods.find(([m]) => m === p.method)?.[1]}</span><input className="input mini" dir="ltr" inputMode="decimal" aria-label={t('inv.amount')} value={p.amount ?? fromFils(p.fils)} onChange={(e) => setPays(pays.map((y) => (y.key === p.key ? { ...y, amount: e.target.value } : y)))} />
        {pays.some((p) => badAmount(p.amount)) && <div className="notice bad" role="alert">{t('errors.invalid_amount')}</div>}
          <button type="button" className="btn ghost sm" aria-label={t('till.remove')} onClick={() => { const left = pays.filter((y) => y.key !== p.key); setPays(left.length === 1 ? [{ ...left[0], amount: null }] : left) }}><Icon name="close" /></button></div>)}
        {rows.filter((p) => p.fils > 0n && refNeeded(p.method)).map((p) => <label className="field" key={p.key}>{t(p.method === 'transfer' ? 'pos.transferRef' : p.method === 'knet' ? 'pos.knetRef' : 'pos.txRef')}<input id={p.method === 'knet' ? 'knet-ref' : undefined} className="input" dir="ltr" value={p.reference} onChange={(e) => setPays(pays.map((y) => (y.key === p.key ? { ...y, reference: e.target.value } : y)))} /></label>)}
        {pays.length === 1 && <button type="button" className="btn sm ghost" onClick={() => setPays([{ ...pays[0], amount: '' }, { key: crypto.randomUUID(), method: pays[0].method === 'cash' ? 'knet' : 'cash', amount: null, reference: '' }])}>{t('till.split')}</button>}
        <Rounding extra={extra} cash={cashDue + extra} />
        {cashDue > 0n && <div className="two"><label className="field">{t('pos.tendered')}<input className="input" dir="ltr" inputMode="decimal" value={tendered} onChange={(e) => setTendered(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') sell() }} /></label><div className="field">{t('pos.change')}<b className="money" style={{ fontSize: 22 }}>{back !== null && back >= 0n ? formatKWD(fromFils(back), lang) : '—'}</b></div></div>}
        {lines.length > 0 && !balanced(pays, got.total) && <div className="notice bad">{t('till.notBalanced')}</div>}
        {lines.length > 0 && problems.map((p) => <div className="notice bad" key={p}>{t(`errors.${p}`, { limit: cashBad?.limit })}</div>)}
        <button id="checkout" className="btn brand lg" disabled={!canSell} onClick={sell}>{busy ? t('common.loading') : t('off.sell')}</button>
        <div className="cap muted">{t('off.shopLimits')}</div>
        {shop.offers_online_only.length > 0 && <details><summary className="cap muted">{t('off.offersLater', { n: shop.offers_online_only.length })}</summary>{shop.offers_online_only.map((o, i) => <div className="cap muted" key={i}>{nameOf(o, lang)}</div>)}</details>}
        {direct(hw.receipt) && hw.receipt.settings.drawer && <button type="button" className="btn sm ghost" onClick={() => openDrawer(hw.receipt!).catch((e: { code?: string }) => toast(t(`errors.${e.code ?? 'device_failed'}`)))}>{t('hw.openDrawer')}</button>}
      </div>
    </div>
  </div>
}
