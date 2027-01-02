/** The shop till. Scanner first, a table of what is bought, and one panel to pay. Tiles for touch shops and fashion.
 *  The salon till (POS.tsx) is a different screen and is not touched by anything here. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, type Customer, type Invoice, type Quote, type Wallet } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { cardBody, cardReady, checkCard, InvoiceCards, NewCardDialog, type NewCard } from '../crm/GiftCards'
import { useDebounced } from '../till/useDebounced'
import { ErrorText } from '../components/ErrorText'
import { NOTHING, useDisplay, type Shown } from '../display/publish'
import { useHardware } from '../hardware/hardware'
import { useManagerCard } from '../till/ManagerCard'
import { sellsLess } from '../till/cardRules'
import { weighs, WeighButton } from '../hardware/WeighButton'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Pop, PopStack, useToast } from '../components/ui'
import { cashProblem } from '../cashLimit'
import { useFeatures } from '../features'
import { formatKWD, fromFils, toFils } from '../money'
import { Rounding } from '../till/Rounding'
import { cashBack, cashExtra, roundCash } from '../till/rounding'
import { OfflineSetup } from '../offline/OfflineSetup'
import { usePayMethods } from '../payMethods'
import { RegisterPicker, useRegister } from '../register'
import { addProduct, addQty, badAmount, balanced, goodQty, keyName, lineBody, lineReady, loadKeys, paymentsBody, piecesMissing, saveKeys, settle, trimQty, withSerials, type Action, type CartLine, type Payment } from '../till/cart'
import { ApprovalDialog, CustomerBox, ExchangeDialog, HeldDialog, InvoiceFinder, KeysDialog, PiecesDialog, useHeld, VariantDialog, type Exchange, type HeldCart } from '../till/dialogs'
import { useAutoPrint } from '../till/autoPrint'
import { OnePress } from '../till/OnePress'
import { asksNumber, askNumber, knetNumber, oneRow, type Quick } from '../till/onePress'
import { QuickCash } from '../till/QuickCash'
import { sentPlace } from '../till/sent'
import { useCheckout } from '../till/useCheckout'
import { Together } from '../till/Together'
import { Receipt } from './Invoices'
import { safeFils, useOpenSession } from './POS'
import { catTree, useCategories, type RProduct } from './Products'
import { useSalonSettings } from './Settings'
import { ShiftDueNotice } from '../till/ShiftDueNotice'
import type { Quotation } from './Quotations'

const NEEDS_BOSS = ['discount_over_limit', 'price_override_forbidden', 'price_below_minimum']
const cashOnly = (): Payment[] => [{ key: 'first', method: 'cash', amount: null, reference: '' }]

/** A short sound, so the cashier hears a bad scan without looking up. */
function beep(good: boolean) {
  try {
    const c = new AudioContext(), o = c.createOscillator(), g = c.createGain()
    o.frequency.value = good ? 1200 : 240; g.gain.value = 0.05; o.connect(g).connect(c.destination); o.start(); o.stop(c.currentTime + (good ? 0.06 : 0.3)); o.onended = () => c.close()
  } catch { /* no sound on this device */ }
}

export default function RetailPOS() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can, membership, me } = useAuth()
  const { branch } = useBranch()
  const { has, mode, cashRules } = useFeatures(branch?.id)
  const noCash = !!cashRules?.some((r) => r.mode === 'none')
  const reg = useRegister()
  const toast = useToast()
  const nav = useNavigate()
  const loc = useLocation()
  const qc = useQueryClient()
  const tiles = mode === 'touch' || mode === 'fashion'
  const session = useOpenSession()
  const cats = useCategories()
  const settings = useSalonSettings(branch?.id).data
  const ownMethods = (usePayMethods().data ?? []).filter((m) => m.is_active)

  const [lines, setLines] = useState<CartLine[]>([])
  const [customer, setCustomer] = useState<Customer | null>(null)
  const [cards, setCards] = useState<NewCard[]>([])            // gift cards being sold; never kept on the device
  const [newCard, setNewCard] = useState(false)
  const [sold, setSold] = useState<number | null>(null)         // the invoice whose new cards are to be handed over
  const [giftErr, setGiftErr] = useState<unknown>(null)
  const [giftLeft, setGiftLeft] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [coupon, setCoupon] = useState('')
  const [points, setPoints] = useState('')
  const [pays, setPays] = useState<Payment[]>(cashOnly)
  const [tendered, setTendered] = useState('')
  const [quoteDoc, setQuoteDoc] = useState<Quotation | null>(null)
  const [exchange, setExchange] = useState<Exchange | null>(null)
  const [leftover, setLeftover] = useState<'cash' | 'store'>('cash')
  const [ageOk, setAgeOk] = useState(0)      // the age the cashier has checked for this customer
  const [approval, setApproval] = useState<{ token: string; by: string; kind: 'sale' | 'quotation'; total: string } | null>(null)
  const [bossFor, setBossFor] = useState<'sale' | 'quotation'>('sale')
  const [key, setKey] = useState(() => crypto.randomUUID())
  const [receipt, setReceipt] = useState<Invoice | null>(null)
  const [win, setWin] = useState<'held' | 'invoices' | 'keys' | 'approval' | 'hold' | 'quote' | 'more' | null>(null)
  const boss = useManagerCard(branch?.id)
  const [typing, setTyping] = useState<{ key: string; qty: string } | null>(null)      // a quantity being typed where the card guards it
  const [exchangeFrom, setExchangeFrom] = useState<Invoice | null>(null)
  const [model, setModel] = useState<RProduct | null>(null)
  const [pieces, setPieces] = useState<string | null>(null)          // the cart line whose serial numbers are being picked
  const [quotePieces, setQuotePieces] = useState<Record<number, string[]>>({})
  const [label, setLabel] = useState('')
  const [days, setDays] = useState('7')
  const [text, setText] = useState('')
  const [scanErr, setScanErr] = useState<unknown>(null)
  const [cat, setCat] = useState<number | 'all' | 'fav'>('all')
  const [keys, setKeys] = useState(loadKeys)
  const scanRef = useRef<HTMLInputElement>(null)
  const queue = useRef<Promise<void>>(Promise.resolve())
  useEffect(() => { document.body.classList.add('till'); return () => document.body.classList.remove('till') }, [])

  // ---- the cart survives a reload or a power cut on this device
  const saveKey = `qassa.till.${membership?.tenant_id}.${branch?.id}`
  const loaded = useRef('')
  useEffect(() => {
    if (!branch || loaded.current === saveKey) return
    loaded.current = saveKey
    try { const c = JSON.parse(localStorage.getItem(saveKey) ?? 'null') as { lines: CartLine[]; customer: Customer | null; note: string } | null; if (c?.lines?.length) { setLines(c.lines); setCustomer(c.customer); setNote(c.note ?? '') } else { setLines([]) } } catch { /* nothing saved */ }
  }, [branch, saveKey])
  useEffect(() => {
    if (loaded.current !== saveKey) return
    try { if (lines.length && !quoteDoc && !exchange) localStorage.setItem(saveKey, JSON.stringify({ lines, customer, note })); else localStorage.removeItem(saveKey) } catch { /* private mode */ }
  }, [lines, customer, note, quoteDoc, exchange, saveKey])

  // a quotation opened from its own page
  useEffect(() => {
    const q = (loc.state as { quotation?: Quotation } | null)?.quotation
    if (!q) return
    setQuoteDoc(q); setLines([]); setNote(q.note)
    if (q.customer) api<Customer>(`/customers/${q.customer}`).then(setCustomer).catch(() => undefined)
    nav('.', { replace: true, state: null })
  }, [loc.state, nav])

  // ---- products
  const term = useDebounced(text.trim(), 250)
  const found = useQuery({ queryKey: ['till-search', branch?.id, term], enabled: !!branch && !tiles && term.length > 1,
    queryFn: () => api<{ results: RProduct[] }>(`/retail/products?till=true&page_size=12&branch_id=${branch!.id}&q=${encodeURIComponent(term)}`) })
  const wall = useQuery({ queryKey: ['till-tiles', branch?.id, cat, term], enabled: !!branch && tiles, placeholderData: (d) => d,
    queryFn: () => api<{ results: RProduct[]; count: number }>(`/retail/products?till=true&models=true&page_size=60&branch_id=${branch!.id}&q=${encodeURIComponent(term)}${cat === 'fav' ? '&favorite=true' : cat === 'all' ? '' : `&category=${cat}`}`) })
  const favs = useQuery({ queryKey: ['till-favs', branch?.id], enabled: !!branch && !tiles,
    queryFn: () => api<{ results: RProduct[] }>(`/retail/products?till=true&favorite=true&page_size=24&branch_id=${branch!.id}`) })

  const locked = !!quoteDoc
  const change = useCallback((f: (l: CartLine[]) => CartLine[]) => { setLines(f); setKey(crypto.randomUUID()); setApproval(null) }, [])
  const pick = (p: RProduct) => { if (locked) return; if (p.type === 'variable') { setModel(p); return } change((l) => addProduct(l, p)); setText(''); setModel(null); if (p.track_serial) setPieces(`p${p.id}`); else scanRef.current?.focus() }
  // scans are taken one after the other, however fast they come
  const scan = (raw: string) => {
    const code = raw.trim()
    if (!code || !branch || locked) return
    setText(''); setScanErr(null)
    queue.current = queue.current.then(async () => {
      try {
        const r = await api<{ product: RProduct; unit_id: number | null; qty: string | null; label_price: string | null; serial: string | null; serial_status: string | null }>(`/retail/scan?branch_id=${branch.id}&code=${encodeURIComponent(code)}`)
        if (r.product.type === 'variable') { setModel(r.product); return }
        if (r.serial && r.serial_status !== 'in_stock') throw new ApiError(422, r.serial_status === 'sold' ? 'serial_sold' : 'serial_not_here', '', { serial: r.serial })
        change((l) => addProduct(l, r.product, { unit_id: r.unit_id, qty: r.qty ?? '1', label: r.label_price !== null ? code : undefined, serial: r.serial ?? undefined })); beep(true)
        if (r.product.track_serial && !r.serial) setPieces(`p${r.product.id}`)
      } catch (e) {
        if (e instanceof ApiError && e.code === 'barcode_unknown') {      // typed a name, not a code: one match is enough
          const s = await api<{ results: RProduct[] }>(`/retail/products?till=true&page_size=2&branch_id=${branch.id}&q=${encodeURIComponent(code)}`).catch(() => null)
          if (s?.results.length === 1) { change((l) => addProduct(l, s.results[0])); beep(true); return }
          if (s && s.results.length > 1) { setText(code); return }
        }
        beep(false); setScanErr(e)
      }
    })
  }

  // ---- money
  const cartBody = quoteDoc ? { branch_id: branch?.id, customer_id: customer?.id ?? null, lines: Object.entries(quotePieces).map(([id, serials]) => ({ product_id: Number(id), qty: '1', serials })), quotation_id: quoteDoc.id }
    : { branch_id: branch?.id, customer_id: customer?.id ?? exchange?.invoice.customer ?? null, coupon_code: coupon.trim(), redeem_points: Number(points) || 0, lines: [...lines.map(lineBody), ...cards.map(cardBody)] }
  const bodyKey = JSON.stringify(cartBody)
  const asked = useDebounced(bodyKey, 150)
  const ready = !!quoteDoc || (lines.length + cards.length > 0 && lines.every(lineReady) && cards.every(cardReady))
  const quote = useQuery({ queryKey: ['quote', asked], enabled: !!branch && ready && asked === bodyKey, retry: false, placeholderData: (d) => d,
    queryFn: () => api<Quote>('/pos/quote', { method: 'POST', body: JSON.parse(asked) }) })
  const fresh = ready && asked === bodyKey && !!quote.data && !quote.isFetching && !quote.error
  const q = ready ? quote.data : undefined
  const total = toFils(q?.total ?? '0')
  const worth = exchange?.worth ?? 0n
  const due = total > worth ? total - worth : 0n
  const giveBack = worth > total ? worth - total : 0n
  // what is left goes back in cash as the server will round it; the new goods took their part of it first
  const backCash = exchange && leftover === 'cash' ? cashBack([...exchange.invoice.payments, ...(total > 0n ? [{ method: 'store', direction: 'out', amount: fromFils(total) }] : [])], giveBack, exchange.invoice.tip, settings?.cash_rounding) : giveBack
  const rows = settle(pays, due)
  const cashDue = rows.filter((p) => p.method === 'cash').reduce((a, p) => a + p.fils, 0n)
  const extra = cashExtra(paymentsBody(pays, due), due, settings?.cash_rounding), cashIn = cashDue + extra      // the cash to take
  const back = tendered ? safeFils(tendered) - cashIn : null
  const refNeeded = (m: string) => m === 'transfer' || m === 'gift' || (m === 'knet' && settings?.knet_reference !== false) || ownMethods.some((x) => m === `custom:${x.id}` && x.needs_reference)
  const wallet = useQuery({ queryKey: ['wallet', customer?.id], enabled: !!customer, queryFn: () => api<Wallet>(`/customers/${customer!.id}/wallet`) })
  const store = useQuery({ queryKey: ['store-credit', customer?.id, branch?.id], enabled: !!customer && !!branch && has('store_credit') && can('customers.view'),
    queryFn: () => api<{ balance: string }>(`/customers/${customer!.id}/store-credit?branch_id=${branch!.id}`) })
  const credit = toFils(store.data?.balance ?? '0')
  const account = useQuery({ queryKey: ['account', customer?.id], enabled: !!customer && has('credit_limits') && can('customers.view'), queryFn: () => api<{ owed: string; left: string | null; written_off?: string }>(`/customers/${customer!.id}/account`) })

  // ---- the customer's screen, the drawer and the receipt printer
  const hw = useHardware()
  const [thanks, setThanks] = useState<{ total: string; change: string } | null>(null)
  useEffect(() => { if (!thanks) return; const h = window.setTimeout(() => setThanks(null), 8000); return () => window.clearTimeout(h) }, [thanks])
  const counter = lines.length + cards.length > 0 || !!quoteDoc
  const shown: Shown = counter && q ? { ...NOTHING, status: 'cart', subtotal: q.subtotal, discount: q.discount_total, total: q.total, offers: (q.offers ?? []).map((o) => ({ name: nameOf(o, lang), amount: o.amount })),
    lines: q.lines.map((r, i) => { const l = quoteDoc ? undefined : lines[i], d = quoteDoc?.lines[i]; return { name: l ? nameOf(l.product, lang) : d ? nameOf(d, lang) : t('gift.card'), qty: r.qty ?? l?.qty ?? '1', unit: l ? l.product.units.find((u) => u.id === l.unit_id)?.name_ar ?? l.product.unit_name : d?.unit_name ?? '', price: r.unit_price ?? '0', total: r.total } }) }
    : thanks && !counter ? { ...NOTHING, status: 'paid', ...thanks } : NOTHING
  useDisplay(shown)
  const finished = useAutoPrint(hw.receipt)

  const reset = useCallback(() => {
    setLines([]); setCards([]); setGiftErr(null); setGiftLeft(null); setCustomer(null); setNote(''); setCoupon(''); setPoints(''); setPays(cashOnly()); setTendered(''); setQuoteDoc(null); setQuotePieces({}); setPieces(null); setExchange(null); setLeftover('cash')
    setAgeOk(0); setApproval(null); setKey(crypto.randomUUID()); setLabel(''); setScanErr(null); setWin(null); scanRef.current?.focus()
  }, [])
  const refresh = [['invoices'], ['session'], ['till-tiles'], ['till-search'], ['store-credit'], ['wallet'], ['held'], ['quotations'], ['account'], ['gift-cards']]
  const sale = useCheckout(sentPlace(membership?.tenant_id, branch?.id), refresh, (inv) => { setThanks({ total: inv.total, change: back !== null && back > 0n ? fromFils(back) : '0.000' }); if (inv.lines.some((l) => l.kind === 'giftcard')) setSold(inv.id); setReceipt(inv); toast(t('pos.done', { n: inv.number })); reset() })
  const hold = useSave<unknown>([['held']], () => { toast(t('till.heldDone')); reset() })
  const saveQuote = useSave<Quotation>([['quotations']], (d) => { toast(t('till.quoteDone', { n: d.number })); reset(); nav('/quotations', { state: { open: d.id } }) })
  const bossNeeded = [sale.error, saveQuote.error].some((e) => e instanceof ApiError && NEEDS_BOSS.includes(e.code)) && !can('pos.discount.override')

  const needsPieces = sale.error instanceof ApiError && sale.error.code === 'serials_required'
  const needsDrawer = session.data === null
  const refsOk = rows.every((p) => p.fils === 0n || !refNeeded(p.method) || p.reference.trim())
  const creditOk = !rows.some((p) => p.method === 'credit' && p.fils > 0n) || !!customer
  const piecesOk = !!quoteDoc || lines.every((l) => piecesMissing(l) === 0)
  const cashBad = q ? cashProblem(cashRules, toFils(q.total), cashDue) : null
  const oneCashBad = q ? cashProblem(cashRules, toFils(q.total), due) : null
  const age = q?.age_check ?? 0
  const mayPay = ageOk >= age && piecesOk && fresh && !needsDrawer && !sale.busy && !typing      // the cart itself, whatever it is paid with
  const canPay = mayPay && !cashBad && balanced(pays, due) && refsOk && creditOk && (back === null || back >= 0n)
  // an approval is for this cart at this total: one given for a quotation, or before a price changed, is asked for again
  const noteFor = (kind: 'sale' | 'quotation') => (approval?.kind === kind && (kind === 'quotation' || approval.total === q?.total) ? approval.token : '')
  const askBoss = (kind: 'sale' | 'quotation') => { setBossFor(kind); setWin('approval') }
  const checkout = () => { if (canPay) send(pays) }
  const onePress = (m: Quick) => {
    if (!mayPay) return
    const number = m === 'knet' ? knetNumber(pays[0].method, pays[0].reference) : '', row = oneRow(m, number)
    setPays(row); setTendered('')      // what the ordinary button would send if this press gets no answer
    if (asksNumber(m, refNeeded('knet'), number)) askNumber(); else send(row)
  }
  const send = (pays: Payment[]) => {
    const body = { ...cartBody, expected_total: q!.total, note, approval: noteFor('sale'), payments: roundCash(paymentsBody(pays, due), due, settings?.cash_rounding), age_checked: age > 0 && ageOk >= age }
    const secret = cards.length > 0 || pays.some((p) => p.method === 'gift')      // a gift card's number is never written on the device
    if (exchange) boss.ask('return', (headers) => sale.saveAsync({ path: `/pos/invoices/${exchange.invoice.id}/exchange`, idempotencyKey: key, headers, body: { returns: exchange.returns, reason: exchange.reason, leftover, cart: body } }, fromFils(due), secret).catch((e) => { if (Object.keys(headers).length && !(e instanceof ApiError && NEEDS_BOSS.includes(e.code))) throw e }))
    else sale.save({ path: '/pos/checkout', idempotencyKey: key, body }, q!.total, secret)
  }
  const resume = async (c: HeldCart) => {
    // what is on the counter now is put aside, not lost
    if (lines.length) await api(`/pos/held?branch_id=${branch!.id}`, { method: 'POST', body: { cart: { lines, customer, note }, total: q?.total ?? '0' } }).then(() => qc.invalidateQueries({ queryKey: ['held'] })).catch(() => toast(t('till.holdFailed')))
    reset(); setLines(c.lines); setCustomer(c.customer); setNote(c.note)
    setTimeout(() => scanRef.current?.focus(), 50)      // after the window closes and gives the focus back
  }
  const lineTotals = (l: CartLine[]) => l.map((x) => `${nameOf(x.product, lang)} × ${x.qty}`)
  // goods leaving the cart are reported; where the shop asks for the manager's card they leave only once the server has agreed
  const drop = (kind: 'line' | 'cart', items: string[], total: string, then: () => void) => {
    if (!items.length) { then(); return }
    boss.ask('void', async (headers) => {
      const sent = api('/pos/voids', { method: 'POST', headers, body: { branch_id: branch!.id, kind, items: items.map((x) => x.slice(0, 200)).slice(0, 100), total } })
      if (Object.keys(headers).length) await sent; else sent.catch(() => undefined)
      then()
    }, items.slice(0, 3).join('، ') + (items.length > 3 ? ' …' : ''))
  }
  const guarded = boss.rule('void') === 'card'
  const worthOf = (l: CartLine) => (guarded && fresh ? q!.lines[lines.indexOf(l)]?.total : undefined) ?? '0'
  const remove = (l: CartLine) => drop('line', lineTotals([l]), worthOf(l), () => change((all) => all.filter((x) => x.key !== l.key)))
  const removeCard = (c: NewCard) => { const go = () => { setCards((all) => all.filter((x) => x.key !== c.key)); setKey(crypto.randomUUID()) }; if (guarded) drop('line', [t('gift.card')], c.amount, go); else go() }
  const cartItems = () => [...lineTotals(lines), ...(guarded ? cards.map(() => t('gift.card')) : [])]
  const clear = () => { if (!lines.length && !cards.length && !quoteDoc && !exchange) return; drop('cart', cartItems(), q?.total ?? '0', reset) }
  const measure = (l: CartLine) => ({ qty: safeFils(l.qty), factor: safeFils(l.unit_id ? l.product.units.find((u) => u.id === l.unit_id)?.factor ?? '1' : '1') })
  const weighed = useRef(new Set<string>())      // lines sold by weight whose weight was typed: the first time replaces the 1 it came in with
  const set = (k: string, p: Partial<CartLine>, scale = false) => {
    const was = lines.find((l) => l.key === k), put = () => change((all) => all.map((l) => (l.key === k ? { ...l, ...p } : l)))
    const first = !!was && p.qty !== undefined && was.product.decimals > 0 && !was.unit_id && !weighed.current.has(k)
    if (first) weighed.current.add(k)
    if (guarded && was && !scale && !first && (p.qty !== undefined || p.unit_id !== undefined) && sellsLess(measure(was), measure({ ...was, ...p })))
      drop('line', [`${nameOf(was.product, lang)} × ${was.qty} ${unitName(was)} ← ${p.qty ?? was.qty} ${unitName({ ...was, ...p })}`], '0', put)
    else put()
  }
  // with the card, a typed quantity counts once it is finished: "12" passes through "1" on the way
  const typed = () => { if (!typing) return; const l = lines.find((x) => x.key === typing.key), v = typing.qty; setTyping(null); if (l && v !== l.qty && safeFils(v) > 0n) set(l.key, { qty: v }) }
  const one = (method: string) => { setPays([{ key: crypto.randomUUID(), method, amount: null, reference: '' }]); setTendered('') }
  const split = pays.length > 1
  // what the card holds decides how much of the bill it pays; the rest stays for another method
  const takeCard = async (code: string) => {
    setGiftErr(null); setGiftLeft(null)
    try {
      const c = await checkCard(code)
      if (c.status !== 'active') throw new ApiError(422, 'gift_card_not_active', '')
      if (c.expired) throw new ApiError(422, 'gift_card_expired', '', { on: c.expires_on })
      setGiftLeft(c.balance)
      const has_ = toFils(c.balance), row = rows.find((p) => p.method === 'gift')
      if (row && has_ < row.fils) setPays([...pays.filter((p) => p.method !== 'gift' && p.amount !== null), { ...row, reference: code, amount: c.balance }, { key: crypto.randomUUID(), method: 'cash', amount: null, reference: '' }])
    } catch (e) { setGiftErr(e) }
  }

  const acts: Record<Action, () => void> = {
    scan: () => { scanRef.current?.focus(); scanRef.current?.select() }, customer: () => document.getElementById('till-customer')?.focus(),
    hold: () => { if (has('held_sales') && lines.length && !cards.length && !quoteDoc && !exchange) setWin('hold') }, held: () => { if (has('held_sales')) setWin('held') }, invoices: () => { if (can('pos.invoices.view')) setWin('invoices') },
    cash: () => one('cash'), knet: () => one('knet'), pay: checkout, removeLast: () => { if (!locked && lines.length) remove(lines[lines.length - 1]) }, clear }
  const latest = useRef({ acts, keys, busy: false }); latest.current = { acts, keys, busy: !!(sale.busy || boss.open || typing || win || receipt || sold || newCard || model || exchangeFrom || pieces) }
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const { acts: a, keys: k, busy } = latest.current
      if (busy || document.querySelector('dialog[open]')) return      // no paying from behind an open window, the help one included
      const n = keyName(e)
      const act = (Object.keys(k) as Action[]).find((x) => k[x] === n)
      if (act) { e.preventDefault(); a[act](); return }
      // a scanner types wherever the focus is: when nothing is being typed in, send it to the scan box
      if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey && !(e.target as HTMLElement).closest?.('input,select,textarea,[contenteditable]')) scanRef.current?.focus()
    }
    window.addEventListener('keydown', down)
    return () => window.removeEventListener('keydown', down)
  }, [])

  if (!branch) return <p className="muted">{t('common.loading')}</p>
  const unitName = (l: CartLine) => { const u = l.product.units.find((x) => x.id === l.unit_id); return u ? nameOf(u, lang) : lang === 'en' && l.product.unit_name_en ? l.product.unit_name_en : l.product.unit_name }
  const sellUnits = (l: CartLine) => l.product.units.filter((u) => u.for_sale || u.id === l.unit_id)
  const mayDiscount = can('pos.discount.line') || can('pos.discount.override')
  const methods: [string, string][] = [['cash', t('pos.m.cash')], ['knet', t('pos.m.knet')], ['transfer', t('pos.m.transfer')], ...ownMethods.map((m): [string, string] => [`custom:${m.id}`, (lang === 'en' && m.name_en) || m.name_ar]),
    ...(credit > 0n ? [['store', `${t('pos.m.store')} (${formatKWD(credit, lang)})`] as [string, string]] : []), ...(has('gift_cards') && cards.length === 0 ? [['gift', t('pos.m.gift')] as [string, string]] : []), ...(can('pos.credit_sale') && cards.length === 0 ? [['credit', t('pos.m.credit')] as [string, string]] : [])]

  const scanBox = <div className="scanbox"><Icon name="search" /><input ref={scanRef} id="till-scan" className="input" autoFocus autoComplete="off" disabled={locked} placeholder={t('till.scan')} aria-label={t('till.scan')} value={text}
    onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); scan(text) } if (e.key === 'Escape') setText('') }} /></div>

  const cart = <div className="tw rtable"><table><thead><tr><th>{t('till.item')}</th><th>{t('pos.qty')}</th><th className="n">{t('svc.price')}</th>{mayDiscount && !locked && <th className="n">{t('pos.discount')}</th>}<th className="n">{t('till.lineTotal')}</th><th /></tr></thead>
    <tbody>{quoteDoc && quoteDoc.lines.map((l, i) => <tr key={i}><td><b>{nameOf(l, lang)}</b>{(needsPieces || quotePieces[l.product_id]) && <div><button type="button" className={`pill ${quotePieces[l.product_id] ? 'info' : 'bad'}`} onClick={() => setPieces(`q${l.product_id}`)}>{quotePieces[l.product_id] ? <bdi>{quotePieces[l.product_id].join(', ')}</bdi> : t('till.pickPieces')}</button></div>}</td><td><bdi>{l.qty}</bdi> {l.unit_name}</td><td className="n money">{formatKWD(l.unit_price, lang)}</td><td className="n money">{formatKWD(l.total, lang)}</td><td /></tr>)}
      {!quoteDoc && lines.map((l, i) => { const r = fresh ? q!.lines[i] : undefined; const promo = r?.rule?.rule; return <tr key={l.key}>
        <td><b>{nameOf(l.product, lang)}</b><div className="cap muted"><bdi>{l.product.sku}</bdi>{l.product.stocked && l.product.stock !== null && <> · {t('till.inStock', { n: l.product.stock })}</>}
          {promo && !['override', 'open_price', 'product_price'].includes(promo) && <> · <span className="pill info">{t('till.specialPrice')}</span></>}{r?.offers?.map((o) => <span key={o.id}> · <span className="pill good" style={{ whiteSpace: 'normal' }}>{nameOf(o, lang)} -{formatKWD(o.amount, lang)}</span></span>)}{r?.needs_approval && !can('pos.discount.override') && !approval && <> · <span className="pill warn">{t('till.needsApproval')}</span></>}</div>
          {(l.product.track_serial || (l.product.type === 'bundle' && (needsPieces || !!l.serials?.length))) && <button type="button" className={`pill ${piecesMissing(l) > 0 || (l.product.type === 'bundle' && !l.serials?.length) ? 'bad' : 'info'}`} onClick={() => setPieces(l.key)}>{l.serials?.length ? <bdi>{l.serials.join(', ')}</bdi> : t('till.pickPieces')}</button>}</td>
        <td><div className="qty"><button type="button" aria-label="-" disabled={!!l.barcode || (l.product.track_serial && !l.unit_id)} onClick={() => safeFils(l.qty) > 1000n ? set(l.key, { qty: trimQty(fromFils(safeFils(l.qty) - 1000n)) }) : remove(l)}>−</button>
          <input className="input" dir="ltr" inputMode="decimal" aria-label={t('pos.qty')} readOnly={!!l.barcode || (l.product.track_serial && !l.unit_id)} value={typing?.key === l.key ? typing.qty : l.qty} aria-invalid={!goodQty(typing?.key === l.key ? typing.qty : l.qty, 3)} onFocus={(e) => e.target.select()}
            onChange={(e) => { const qty = e.target.value.replace(/[^\d.]/g, ''); if (guarded) setTyping({ key: l.key, qty }); else set(l.key, { qty }) }}
            onBlur={typed} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); scanRef.current?.focus() } }} />
          <button type="button" aria-label="+" disabled={!!l.barcode || (l.product.track_serial && !l.unit_id)} onClick={() => set(l.key, { qty: addQty(l.qty, '1') })}>+</button></div>
          {weighs(l) && <WeighButton onWeight={(w) => set(l.key, { qty: w }, true)} />}
          {sellUnits(l).length > 0 && !l.barcode ? <select className="input mini" aria-label={t('till.unit')} value={l.unit_id ?? ''} onChange={(e) => set(l.key, { unit_id: Number(e.target.value) || null })}>
            <option value="">{lang === 'en' && l.product.unit_name_en ? l.product.unit_name_en : l.product.unit_name}</option>{sellUnits(l).map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)} ({trimQty(u.factor)})</option>)}</select> : <span className="cap muted">{unitName(l)}</span>}</td>
        <td className="n">{l.unit_price !== undefined ? <input className="input mini" dir="ltr" inputMode="decimal" autoFocus placeholder="0.000" aria-label={t('pos.enterPrice')} value={l.unit_price} onChange={(e) => set(l.key, { unit_price: e.target.value })} />
          : l.override_price !== undefined ? <span className="row" style={{ justifyContent: 'flex-end', flexWrap: 'nowrap' }}><input className="input mini" dir="ltr" inputMode="decimal" autoFocus aria-label={t('till.newPrice')} value={l.override_price} onChange={(e) => set(l.key, { override_price: e.target.value })} />
            <button type="button" className="btn ghost sm" aria-label={t('till.listPrice')} onClick={() => set(l.key, { override_price: undefined })}><Icon name="undo" /></button></span>
            : <button type="button" className="btn ghost sm money" title={t('till.changePrice')} disabled={!!l.barcode} onClick={() => set(l.key, { override_price: r?.unit_price ?? l.product.sale_price ?? '' })}>{r?.unit_price ? formatKWD(r.unit_price, lang) : '…'}</button>}</td>
        {mayDiscount && <td className="n"><input className="input mini" dir="ltr" inputMode="decimal" placeholder="0" aria-label={t('pos.discount')} value={l.discount} onChange={(e) => set(l.key, { discount: e.target.value.replace(/[^\d.]/g, '') })} /></td>}
        <td className="n money"><b>{r ? formatKWD(r.total, lang) : '…'}</b></td>
        <td><button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => remove(l)}><Icon name="close" /></button></td></tr> })}
      {!quoteDoc && cards.map((c) => <tr key={c.key}><td><b>{t('gift.card')}</b><div className="cap muted">{c.recipient}{c.code && <> <bdi dir="ltr">****{c.code.slice(-4)}</bdi></>}</div></td><td>1</td><td className="n money">{formatKWD(c.amount, lang)}</td>{mayDiscount && <td />}<td className="n money"><b>{formatKWD(c.amount, lang)}</b></td>
        <td><button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => removeCard(c)}><Icon name="close" /></button></td></tr>)}
      {!quoteDoc && lines.length + cards.length === 0 && <tr><td colSpan={6} className="empty">{t('till.empty')}</td></tr>}</tbody></table></div>

  const tile = (p: RProduct) => { const none = p.stocked && p.type !== 'variable' && Number(p.stock ?? 0) <= 0; return <button type="button" key={p.id} className="item" disabled={none || locked} onClick={() => pick(p)}>
    {p.image_url ? <img src={p.image_url} alt="" loading="lazy" /> : <span className="ic"><Icon name="box" /></span>}<b>{nameOf(p, lang)}</b>
    {p.type === 'variable' ? <span className="pill info stk">{t('till.variants', { n: p.variant_count })}</span> : p.stocked && <span className={`stk pill ${none ? 'bad' : 'mute'}`}><bdi>{trimQty(p.stock ?? '0')}</bdi></span>}
    <span className="money">{p.type === 'variable' ? '' : p.open_price ? t('inv2.openPrice') : p.sale_price ? formatKWD(p.sale_price, lang) : ''}</span></button> }

  return <div id="v-pos" className={`rpos ${tiles ? 'tiles' : 'fast'}`}>
    <Head title={t('nav.pos')} sub={[nameOf(branch, lang), reg.name, me?.full_name].filter(Boolean).join(' · ')}>
      <RegisterPicker />
      {has('held_sales') && <HeldButton branch={branch.id} onClick={() => setWin('held')} label={t('till.held')} />}
      {can('pos.invoices.view') && <button className="btn" onClick={() => setWin('invoices')}><Icon name="receipt" />{t('till.invoices')}</button>}
      {has('gift_cards') && !locked && !exchange && <button className="btn" onClick={() => setNewCard(true)}><Icon name="gift" />{t('gift.sellShort')}</button>}
      {has('quotations') && <Link className="btn" to="/quotations"><Icon name="file" />{t('till.quotations')}</Link>}
      <button className="btn ghost" aria-label={t('till.keys')} title={t('till.keys')} onClick={() => setWin('keys')}><Icon name="settings" /></button>
    </Head>
    <PopStack>
      {session.data === null && <Pop id="shift-closed" tone="bad" icon="alert" keep>{reg.on && reg.rows.length > 0 && !reg.id ? t('till.pickFirst') : <>{t('pos.shiftClosed')}{can('cash.session.open') && <> <Link to="/cash" style={{ color: 'inherit', fontWeight: 700 }}>{t('pos.openDrawer')}</Link></>}</>}</Pop>}
      <OfflineSetup />
    </PopStack>
    <ShiftDueNotice shift={session.data} />
    <div className="pos">
      <div className="tleft">
        {scanBox}
        <ErrorText error={scanErr} />
        {quoteDoc && <div className="notice info"><Icon name="file" /><span className="grow">{t('till.fromQuote', { n: quoteDoc.number })}</span></div>}
        {exchange && <div className="notice info"><Icon name="refresh" /><span className="grow">{t('till.exchangeNow', { n: exchange.invoice.number })}</span><b className="money">{formatKWD(exchange.worth, lang)}</b></div>}
        {!tiles && term.length > 1 && !!found.data?.results.length && <div className="grid items small">{found.data.results.map(tile)}</div>}
        {!tiles && term.length <= 1 && !lines.length && !locked && !!favs.data?.results.length && <><h3>{t('till.favorites')}</h3><div className="grid items small">{favs.data.results.map(tile)}</div></>}
        {tiles && <><div className="seg cats"><button type="button" className={cat === 'all' ? 'on' : ''} onClick={() => setCat('all')}>{t('pos.all')}</button><button type="button" className={cat === 'fav' ? 'on' : ''} onClick={() => setCat('fav')}>⭐ {t('till.favorites')}</button>
          {catTree(cats.data ?? []).filter((c) => c.is_active && c.depth === 0).map((c) => <button type="button" key={c.id} className={cat === c.id ? 'on' : ''} onClick={() => setCat(c.id)}>{nameOf(c, lang)}</button>)}</div>
          <ErrorText error={wall.error} />
          <div className="grid items">{wall.data?.results.map(tile)}</div>
          {wall.data?.results.length === 0 && <div className="empty">{t('ret.noMatch')}</div>}
          {(wall.data?.count ?? 0) > 60 && <p className="cap muted">{t('till.moreTiles')}</p>}</>}
        {!tiles && cart}
      </div>

      <div className="card cart">
        <div className="row sb"><h2>{t('pos.invoice')}{lines.length > 0 && <span className="cap muted"> · {t('till.items', { n: lines.length })}</span>}</h2><button className="btn ghost sm danger" onClick={clear}>{t('pos.clear')}</button></div>
        <CustomerBox customer={customer} inputId="till-customer" onChange={(c) => { setCustomer(c); setPoints(''); setKey(crypto.randomUUID()); if (!c) setPays((x) => x.filter((p) => p.method !== 'store').length ? x.filter((p) => p.method !== 'store') : cashOnly()) }}>
          <div className="cap muted">{[(wallet.data?.points ?? 0) > 0 && `⭐ ${wallet.data!.points} ${t('pos.pointsUnit')}`, credit > 0n && `${t('pos.m.store')} ${formatKWD(credit, lang)}`, account.data && toFils(account.data.written_off ?? '0') > 0n && `${t('crm.writtenOff')} ${formatKWD(account.data.written_off!, lang)}`, account.data && toFils(account.data.owed) > 0n && `${t('crm.owes')} ${formatKWD(account.data.owed, lang)}`,
            account.data?.left != null && `${t('crm.left')} ${formatKWD(account.data.left, lang)}`].filter(Boolean).join(' · ')}</div></CustomerBox>
        {tiles && cart}
        {settings?.till_together && !locked && <Together branch={branch.id} last={lines.at(-1)?.product.id} inCart={lines.map((l) => l.product.id)} onPick={pick} />}
        {!locked && has('product_catalogue') && <details><summary className="small muted">{t('till.moreOptions')}</summary><div className="two" style={{ marginTop: 8 }}>
          <input className="input" dir="ltr" placeholder={t('pos.coupon')} aria-label={t('pos.coupon')} style={{ textTransform: 'uppercase' }} value={coupon} onChange={(e) => setCoupon(e.target.value)} />
          {(wallet.data?.points ?? 0) > 0 ? <input className="input" dir="ltr" inputMode="numeric" placeholder={t('pos.redeemPoints', { n: wallet.data!.points })} value={points} onChange={(e) => setPoints(e.target.value.replace(/\D/g, ''))} /> : <span />}</div>
          <label className="field" style={{ marginTop: 8 }}>{t('till.note')}<input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></label></details>}
        <ErrorText error={ready ? quote.error : null} />
        {q && toFils(q.discount_total) > 0n && <><div className="tot"><span className="muted">{t('pos.subtotal')}</span><span className="money">{formatKWD(q.subtotal, lang)}</span></div>
          <div className="tot"><span className="muted">{t('pos.discount')}</span><span className="money">-{formatKWD(q.discount_total, lang)}</span></div></>}
        {q?.offers?.map((o) => <div className="cap muted" key={o.id}><Icon name="tag" /> {nameOf(o, lang)}: <span className="money">{formatKWD(o.amount, lang)}</span></div>)}
        {q?.tax_total && <div className="cap muted">{t('tax.included')}: <span className="money">{formatKWD(q.tax_total, lang)}</span></div>}
        {exchange && <div className="tot"><span className="muted">{t('till.worth')}</span><span className="money">-{formatKWD(worth, lang)}</span></div>}
        <div className="tot big" aria-live="polite"><span>{giveBack > 0n && q ? t('till.giveBack') : t('pos.total')}</span><span className="money">{q ? formatKWD(giveBack > 0n ? giveBack : due, lang) : formatKWD('0.000', lang)}</span></div>
        {giveBack > 0n && q && has('store_credit') && (customer || exchange?.invoice.customer) && <div className="seg"><button type="button" className={leftover === 'cash' ? 'on' : ''} onClick={() => setLeftover('cash')}>{t('till.backCash')}</button>
          <button type="button" className={leftover === 'store' ? 'on' : ''} onClick={() => setLeftover('store')}>{t('till.backStore')}</button></div>}
        {q && <Rounding back extra={backCash - giveBack} cash={backCash} />}

        {due > 0n && <>
          {settings?.till_one_press && !split && !exchange && <OnePress due={due} round={settings.cash_rounding} ready={mayPay} noCash={oneCashBad ? t(`errors.${oneCashBad.code}`, { limit: oneCashBad.limit }) : undefined} onPay={onePress} />}
          <div className="pay">{methods.map(([m, name]) => <button type="button" key={m} className={rows.some((p) => p.method === m) ? 'on' : ''} disabled={(m === 'credit' && !customer) || (m === 'cash' && noCash)} title={m === 'credit' && !customer ? t('till.creditCustomer') : undefined}
            onClick={() => { if (!split) one(m); else if (!pays.some((p) => p.method === m)) setPays([...pays.filter((p) => p.amount !== null), { key: crypto.randomUUID(), method: m, amount: null, reference: '' }]) }}>{name}</button>)}</div>
          {split && rows.map((p) => <div className="row" key={p.key} style={{ flexWrap: 'nowrap' }}><span className="grow small">{methods.find(([m]) => m === p.method)?.[1]}</span>
            <input className="input mini" dir="ltr" inputMode="decimal" aria-label={t('inv.amount')} value={p.amount ?? fromFils(p.fils)} onChange={(e) => setPays(pays.map((x) => (x.key === p.key ? { ...x, amount: e.target.value } : x)))} />
            <button type="button" className="btn ghost sm" aria-label={t('till.remove')} onClick={() => { const left = pays.filter((x) => x.key !== p.key); setPays(left.length === 1 ? [{ ...left[0], amount: null }] : left) }}><Icon name="close" /></button></div>)}
          {pays.some((p) => badAmount(p.amount)) && <div className="notice bad" role="alert">{t('errors.invalid_amount')}</div>}
          {rows.filter((p) => p.fils > 0n && refNeeded(p.method)).map((p) => p.method === 'gift' ? <div className="field" key={p.key}>{t('gift.number')}<div className="row" style={{ flexWrap: 'nowrap' }}><input className="input grow" dir="ltr" autoFocus autoComplete="off" aria-label={t('gift.number')} value={p.reference} onChange={(e) => { setGiftErr(null); setGiftLeft(null); setPays(pays.map((x) => (x.key === p.key ? { ...x, reference: e.target.value } : x))) }} onKeyDown={(e) => { if (e.key === 'Enter' && p.reference.trim()) { e.preventDefault(); takeCard(p.reference.trim()) } }} />
              <button type="button" className="btn sm" disabled={!p.reference.trim()} onClick={() => takeCard(p.reference.trim())}>{t('gift.check')}</button></div>{giftLeft !== null && <small>{t('gift.balance')}: <b className="money">{formatKWD(giftLeft, lang)}</b></small>}<ErrorText error={giftErr} /></div>
            : <label className="field" key={p.key}>{t(p.method === 'transfer' ? 'pos.transferRef' : p.method === 'knet' ? 'pos.knetRef' : 'pos.txRef')}
            <input id={p.method === 'knet' ? 'knet-ref' : undefined} className="input" dir="ltr" value={p.reference} onChange={(e) => setPays(pays.map((x) => (x.key === p.key ? { ...x, reference: e.target.value } : x)))} /></label>)}
          {!split && <button type="button" className="btn sm ghost" onClick={() => setPays([{ ...pays[0], amount: '' }, { key: crypto.randomUUID(), method: pays[0].method === 'cash' ? 'knet' : 'cash', amount: null, reference: '' }])}>{t('till.split')}</button>}
          <Rounding extra={extra} cash={cashIn} />
          {cashDue > 0n && <div className="two"><label className="field">{t('pos.tendered')}<input className="input" dir="ltr" inputMode="decimal" value={tendered} onChange={(e) => setTendered(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') checkout() }} /></label>
            <div className="field">{t('pos.change')}<b className="money" style={{ fontSize: 22 }}>{back !== null && back >= 0n ? formatKWD(back, lang) : '—'}</b></div></div>}
          {cashDue > 0n && settings?.till_quick_cash && <QuickCash due={cashIn} value={tendered ? safeFils(tendered) : null} onPick={setTendered} />}
          {cashBad && <div className="notice bad">{t(`errors.${cashBad.code}`, { limit: cashBad.limit })}</div>}
          {q && !balanced(pays, due) && <div className="notice bad">{t('till.notBalanced')}</div>}
          {rows.some((p) => p.method === 'credit' && p.fils > 0n) && <div className="small muted">{t('pos.creditHelp')}</div>}
        </>}
        {approval && !!noteFor('sale') && <div className="notice info"><Icon name="shield" />{t('till.approvedBy', { name: approval.by })}</div>}
        {age > 0 && <label className="chk notice">{t('till.ageCheck', { age })}<input type="checkbox" className="sw" checked={ageOk >= age} onChange={(e) => setAgeOk(e.target.checked ? age : 0)} /></label>}
        {!piecesOk && <div className="notice">{t('till.piecesFirst')}</div>}
        <ErrorText error={sale.error} />
        {bossNeeded && !noteFor('sale') && <button type="button" className="btn" onClick={() => askBoss('sale')}><Icon name="shield" />{t('till.askManager')}</button>}
        <button id="checkout" className="btn brand lg" disabled={!canPay} onClick={checkout}>{sale.busy ? t('common.loading') : exchange ? t('till.finishExchange') : t('pos.checkout')} <kbd>{keys.pay}</kbd></button>
        {!locked && !exchange && <div className="row">{has('held_sales') && <button type="button" className="btn grow" disabled={!lines.length || cards.length > 0} onClick={() => setWin('hold')}><Icon name="clock" />{t('till.hold')}</button>}
          {has('quotations') && <button type="button" className="btn grow" disabled={!lines.length || cards.length > 0 || !lines.every(lineReady)} onClick={() => setWin('quote')}><Icon name="file" />{t('till.makeQuote')}</button>}</div>}
      </div>
    </div>

    {boss.dialog}
    {win === 'held' && <HeldDialog branch={branch.id} onClose={() => setWin(null)} onResume={resume} />}
    {win === 'invoices' && <InvoiceFinder branch={branch.id} onClose={() => setWin(null)} onExchange={has('exchanges') && boss.rule('return') !== 'no' ? (inv) => { setWin(null); setExchangeFrom(inv) } : undefined} />}
    {exchangeFrom && <ExchangeDialog invoice={exchangeFrom} onClose={() => setExchangeFrom(null)} onPick={(x) => { const go = () => { reset(); setExchange(x); setExchangeFrom(null) }; if (guarded) drop('cart', cartItems(), q?.total ?? '0', go); else go() }} />}
    {win === 'keys' && <KeysDialog keys={keys} onClose={() => setWin(null)} onSave={(k) => { saveKeys(k); setKeys(k); setWin(null) }} />}
    {win === 'approval' && <ApprovalDialog branch={branch.id} cart={cartBody} kind={bossFor} total={q?.total} onClose={() => setWin(null)} onApproved={(token, by, sum) => { setApproval({ token, by, kind: bossFor, total: sum }); sale.reset(); saveQuote.reset(); setWin(bossFor === 'quotation' ? 'quote' : null) }} />}
    {model && <VariantDialog model={model} branch={branch.id} onPick={pick} onClose={() => setModel(null)} />}
    {pieces && (() => {      // p…: just added, q…: a quotation line, otherwise the line's key
      const close = () => { setPieces(null); setTimeout(() => scanRef.current?.focus(), 50) }
      if (pieces.startsWith('q') && quoteDoc) { const l = quoteDoc.lines.find((x) => x.product_id === Number(pieces.slice(1))); return l && <PiecesDialog branch={branch.id} line={{ product: { id: l.product_id, name_ar: l.name_ar, name_en: l.name_en, track_serial: true }, serials: quotePieces[l.product_id] }} onClose={close}
        onSave={(v) => { setQuotePieces({ ...quotePieces, [l.product_id]: v }); setKey(crypto.randomUUID()); sale.reset(); close() }} /> }
      const l = lines.find((x) => x.key === pieces || pieces === `p${x.product.id}`)
      return l && <PiecesDialog key={l.key} line={l} branch={branch.id} need={l.product.track_serial && l.unit_id ? piecesMissing(l) + (l.serials?.length ?? 0) : undefined} onClose={close} onSave={(v) => { const now = withSerials(l, v), go = () => { change((all) => all.map((x) => (x.key === l.key ? withSerials(x, v) : x))); sale.reset() }; close(); if (guarded && sellsLess(measure(l), measure(now))) drop('line', [`${nameOf(l.product, lang)} × ${l.qty} ← ${now.qty}`], '0', go); else go() }} />
    })()}
    <Dialog open={win === 'hold'} title={t('till.hold')} onClose={() => setWin(null)} busy={hold.busy} submitLabel={t('till.hold')}
      onSubmit={() => hold.save({ path: `/pos/held?branch_id=${branch.id}`, body: { label, cart: { lines, customer, note }, total: q?.total ?? '0' } })}>
      <label className="field">{t('till.holdLabel')}<input className="input" autoFocus maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} /></label><ErrorText error={hold.error} /></Dialog>
    <Dialog open={win === 'quote'} title={t('till.makeQuote')} onClose={() => setWin(null)} busy={saveQuote.busy} submitLabel={t('till.makeQuote')}
      onSubmit={() => saveQuote.save({ path: '/pos/quotations', body: { ...cartBody, note, approval: noteFor('quotation'), valid_days: Number(days) || 7, customer_name: customer ? '' : label } })}>
      {!customer && <label className="field">{t('cust.name')}<input className="input" maxLength={120} value={label} onChange={(e) => setLabel(e.target.value)} /></label>}
      <label className="field">{t('till.validDays')}<input className="input" dir="ltr" type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} /></label>
      <ErrorText error={saveQuote.error} />{bossNeeded && <button type="button" className="btn" onClick={() => askBoss('quotation')}><Icon name="shield" />{t('till.askManager')}</button>}</Dialog>
    {newCard && <NewCardDialog onClose={() => setNewCard(false)} onAdd={(c) => { setCards([...cards, c]); setKey(crypto.randomUUID()); setNewCard(false); setPays((x) => { const l = x.filter((p) => p.method !== 'gift' && p.method !== 'credit'); return l.length ? l : cashOnly() }) }} />}
    {sold && !receipt && <InvoiceCards invoice={sold} onClose={() => { setSold(null); setTimeout(() => scanRef.current?.focus(), 50) }} />}
    {receipt && <Receipt invoice={receipt} gift onOpen={() => finished(receipt)} onClose={() => { setReceipt(null); qc.invalidateQueries({ queryKey: ['till-favs'] }); setTimeout(() => scanRef.current?.focus(), 50) }} />}
  </div>
}

function HeldButton({ branch, onClick, label }: { branch: number; onClick: () => void; label: string }) {
  const n = useHeld(branch, true).data?.length ?? 0
  return <button className="btn" onClick={onClick}><Icon name="clock" />{label}{n > 0 && <span className="pill warn">{n}</span>}</button>
}
