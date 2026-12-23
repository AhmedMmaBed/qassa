/** Labels for the shelf and the goods: name, price and barcode, on a label printer or any printer. */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD } from '../money'
import type { RProduct } from '../pages/Products'
import { useDebounced } from '../till/useDebounced'
import { barPath, bars } from './barcode'
import { direct, printLabels, useHardware } from './hardware'
import { DEFAULT_LABEL, layout, type LabelData, type LabelSetup } from './label'

type Pick = { product: RProduct; unit: number | null; copies: string; price: string | null }

export default function Labels() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { branch } = useBranch()
  const toast = useToast()
  const { label: device, on } = useHardware()
  const [params] = useSearchParams()
  const [text, setText] = useState('')
  const [rows, setRows] = useState<Pick[]>([])
  const [size, setSize] = useState({ width_mm: 40, height_mm: 25 })
  const [show, setShow] = useState({ name: true, price: true, code: true })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const [printing, setPrinting] = useState(false)
  useEffect(() => { if (device?.settings.width_mm) setSize({ width_mm: device.settings.width_mm, height_mm: device.settings.height_mm ?? 25 }) }, [device])
  const term = useDebounced(text.trim(), 250)
  const found = useQuery({ queryKey: ['label-search', branch?.id, term], enabled: !!branch && term.length > 1, queryFn: () => api<{ results: RProduct[] }>(`/retail/products?active=true&page_size=12&branch_id=${branch!.id}&q=${encodeURIComponent(term)}`) })
  // the price a customer of this branch pays today, lists included; before the offers of the day
  const price = async (p: RProduct, unit: number | null) => {
    if (p.open_price) return null
    try { return (await api<{ price: string | null }>(`/retail/prices/check?branch_id=${branch!.id}&product_id=${p.id}${unit ? `&unit_id=${unit}` : ''}`)).price } catch { return unit ? p.units.find((u) => u.id === unit)?.price ?? null : p.sale_price }
  }
  const add = async (p: RProduct, unit: number | null = null, copies = '1') => {
    if (p.type === 'variable') { const v = await api<{ variants: RProduct[] }>(`/retail/products/${p.id}`).catch(() => null); for (const x of v?.variants ?? []) await add(x, null, copies); return }
    const amount = await price(p, unit)
    setRows((l) => (l.some((r) => r.product.id === p.id && r.unit === unit) ? l.map((r) => (r.product.id === p.id && r.unit === unit ? { ...r, copies: String(Number(r.copies) + Number(copies)) } : r)) : [...l, { product: p, unit, copies, price: amount }])); setText('')
  }
  const asked = params.get('ids')        // from the products page: 12:3,15:1
  useEffect(() => {
    if (!branch || !asked) return
    let alive = true;
    (async () => { for (const x of asked.split(',').slice(0, 100)) { const [id, n] = x.split(':'); const p = await api<RProduct>(`/retail/products/${Number(id)}`).catch(() => null); if (alive && p) await add(p, null, /^\d+$/.test(n ?? '') && Number(n) > 0 ? n : '1') } })()
    return () => { alive = false }
  }, [branch, asked])   // eslint-disable-line react-hooks/exhaustive-deps -- once for each list asked for
  useEffect(() => {
    if (!printing) return
    document.body.classList.add('labels')
    const page = document.createElement('style')
    page.textContent = `@page{size:${size.width_mm}mm ${size.height_mm}mm;margin:0}`
    document.head.append(page)
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => { window.removeEventListener('afterprint', done); document.body.classList.remove('labels'); page.remove() }
  }, [printing, size])

  const data = (r: Pick): LabelData => {
    const u = r.product.units.find((x) => x.id === r.unit)
    const codes = r.product.barcodes.filter((b) => b.product_unit === r.unit)
    return { name: show.name ? nameOf(r.product, lang) + (u ? ` · ${nameOf(u, lang)}` : '') : '', price: show.price && r.price ? formatKWD(r.price, lang) : '', code: show.code ? codes.find((b) => b.is_primary)?.code ?? codes[0]?.code ?? '' : '' }
  }
  const setup: LabelSetup = { ...DEFAULT_LABEL, ...device?.settings, ...size }
  const total = rows.reduce((a, r) => a + (Number(r.copies) || 0), 0)
  const goodSize = size.width_mm >= 15 && size.width_mm <= 110 && size.height_mm >= 10 && size.height_mm <= 200
  const print = async () => {
    setErr(null)
    if (!direct(device)) { setPrinting(true); return }
    setBusy(true)
    try { await printLabels({ ...device, settings: { ...device.settings, ...size } }, rows.filter((r) => Number(r.copies) > 0).map((r) => ({ label: data(r), copies: Number(r.copies) }))); toast(t('hw.sent')) } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  if (!branch) return <p className="muted">{t('common.loading')}</p>
  return <>
    <Head title={t('lab.title')} sub={on && direct(device) ? t('lab.to', { n: device.name }) : t('lab.toDialog')}><button className="btn primary" disabled={!total || total > 2000 || busy || !goodSize} onClick={print}><Icon name="printer" />{busy ? t('common.loading') : t('lab.print', { n: total })}</button></Head>
    <ErrorText error={err || found.error} />
    <div className="card" style={{ marginBottom: 14 }}><div className="row">
      <label className="field">{t('hw.width')}<input className="input" dir="ltr" inputMode="numeric" style={{ width: 90 }} value={size.width_mm || ''} onChange={(e) => setSize({ ...size, width_mm: Number(e.target.value.replace(/\D/g, '')) })} /></label>
      <label className="field">{t('hw.height')}<input className="input" dir="ltr" inputMode="numeric" style={{ width: 90 }} value={size.height_mm || ''} onChange={(e) => setSize({ ...size, height_mm: Number(e.target.value.replace(/\D/g, '')) })} /></label>
      {(['name', 'price', 'code'] as const).map((k) => <label className="chk" key={k}><span>{t(`lab.${k}`)}</span><input type="checkbox" checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} /></label>)}</div></div>
    <input className="input" placeholder={t('lab.search')} aria-label={t('lab.search')} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={async (e) => {
      if (e.key !== 'Enter' || !text.trim()) return
      e.preventDefault()
      const r = await api<{ product: RProduct; unit_id: number | null }>(`/retail/scan?branch_id=${branch.id}&code=${encodeURIComponent(text.trim())}`).catch(() => null)
      if (r) add(r.product, r.unit_id); else if (found.data?.results.length === 1) add(found.data.results[0]) }} />
    {term.length > 1 && <div className="list">{found.data?.results.map((p) => <button key={p.id} className="li btn ghost" style={{ justifyContent: 'flex-start' }} onClick={() => add(p)}><b>{nameOf(p, lang)}</b> <bdi className="cap muted">{p.sku}</bdi></button>)}{found.data?.results.length === 0 && <div className="empty">{t('ret.noMatch')}</div>}</div>}
    <div className="tw" style={{ marginTop: 14 }}><table><thead><tr><th>{t('till.item')}</th><th>{t('till.unit')}</th><th className="n">{t('svc.price')}</th><th>{t('lab.copies')}</th><th>{t('lab.preview')}</th><th /></tr></thead><tbody>
      {rows.map((r, i) => { const d = data(r); const l = layout(setup, d.code); return <tr key={`${r.product.id}-${r.unit}`}><td><b>{nameOf(r.product, lang)}</b>{show.code && !d.code && <div><span className="pill warn">{t('lab.noCode')}</span></div>}{!l.fits && <div><span className="pill warn">{t('lab.narrow')}</span></div>}</td>
        <td>{r.product.units.length ? <select className="input" style={{ width: 'auto' }} aria-label={t('till.unit')} value={r.unit ?? ''} onChange={async (e) => { const unit = Number(e.target.value) || null, amount = await price(r.product, unit); setRows((all) => all.map((x, n) => (n === i ? { ...x, unit, price: amount } : x))) }}><option value="">{(lang === 'en' && r.product.unit_name_en) || r.product.unit_name}</option>{r.product.units.filter((u) => u.for_sale).map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)}</option>)}</select> : (lang === 'en' && r.product.unit_name_en) || r.product.unit_name}</td>
        <td className="n money">{r.price ? formatKWD(r.price, lang) : '—'}</td><td><input className="input" dir="ltr" inputMode="numeric" style={{ width: 80 }} aria-label={t('lab.copies')} value={r.copies} onChange={(e) => setRows(rows.map((x, n) => (n === i ? { ...x, copies: e.target.value.replace(/\D/g, '').slice(0, 3) } : x)))} /></td>
        <td><Label d={d} size={size} /></td><td><button className="btn sm ghost danger" aria-label={t('till.remove')} onClick={() => setRows(rows.filter((_, n) => n !== i))}><Icon name="close" /></button></td></tr> })}
      {!rows.length && <tr><td colSpan={6} className="empty">{t('lab.empty')}</td></tr>}</tbody></table></div>
    {printing && createPortal(<div className="labsheet">{rows.flatMap((r, i) => Array.from({ length: Number(r.copies) || 0 }, (_, n) => <Label key={`${i}-${n}`} d={data(r)} size={size} />))}</div>, document.body)}
  </>
}

function Label({ d, size }: { d: LabelData; size: { width_mm: number; height_mm: number } }) {
  const b = d.code ? bars(d.code) : null
  const h = size.height_mm, w = size.width_mm
  return <div className="labprev" dir="auto" style={{ width: `${w}mm`, height: `${h}mm`, ['--n' as string]: `${Math.min(h * 0.12, w * 0.085)}mm`, ['--p' as string]: `${Math.min(h * 0.18, w * 0.13)}mm`, ['--c' as string]: `${Math.min(h * 0.1, 3)}mm` }}>
    {d.name && <div className="ln">{d.name}</div>}{d.price && <div className="lp money">{d.price}</div>}
    {b && <><svg viewBox={`-10 0 ${b.length + 20} 30`} preserveAspectRatio="none" style={{ width: '96%', height: `${h * 0.3}mm` }} aria-hidden="true"><path d={barPath(b, 30)} /></svg><div className="lc" dir="ltr">{d.code}</div></>}</div>
}
