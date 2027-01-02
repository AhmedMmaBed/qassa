/** What arrived, in a shop: scanned or searched, by the piece or by the carton. An unknown code is asked about, never added quietly. */
import { useState, type KeyboardEvent } from 'react'
import { useTranslation } from 'react-i18next'
import type { Product } from '../api/client'
import { useFeatures } from '../features'
import { Dialog, Icon, nameOf } from '../components/ui'
import { formatKWD } from '../money'
import { ProductPick, TrackIn, batchBody, type BatchRow } from '../stock/common'
import { addTo, baseQty, lineTotal, looksLikeCode, newLine, plus, type BuyLine, type Fresh } from './buy'
import { PackFields, PackNote } from './common'

export type Bought = BuyLine & { batches?: BatchRow[]; serials?: string[]; buy_back?: boolean }
/** A scanner ends every code with Enter; inside a line that must not save the page. */
export const noEnter = (e: KeyboardEvent) => { if (e.key === 'Enter' && e.target instanceof HTMLInputElement) e.preventDefault() }

/** The lines as POST /inventory/purchases takes them. */
export const buyBody = (lines: Bought[]) => lines.map((l) => ({
  ...(l.product ? { product_id: l.product.id } : { new_product: { name_ar: l.name_ar, kind: l.fresh!.kind, sale_price: l.fresh!.sale_price || null, barcode: l.fresh!.barcode } }),
  unit_id: Number(l.unit_id) || null, qty: l.qty, unit_cost: l.unit_cost,
  ...(l.product?.track_batch ? { batches: batchBody(l.product, l.batches ?? [], baseQty(l)) } : {}), ...(l.product?.track_serial ? { serials: l.serials ?? [], buy_back: !!l.buy_back } : {}) }))

export function BuyLines({ branch, lines, catalogue, onChange }: { branch: number; lines: Bought[]; catalogue: Product[]; onChange: (v: (lines: Bought[]) => Bought[]) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { has } = useFeatures(branch)
  const [ask, setAsk] = useState<(Fresh & { name: string; scanned: string }) | null>(null)
  const set = (key: string, v: Partial<Bought>) => onChange((all) => all.map((x) => (x.key === key ? { ...x, ...v } : x)))
  const unknown = (term: string) => {
    const again = lines.find((l) => l.fresh?.barcode && l.fresh.barcode === term)
    if (again) { set(again.key, { qty: plus(again.qty, '1') }); return }
    const code = has('barcode') && looksLikeCode(term) ? term : ''
    setAsk({ name: code ? '' : term, scanned: code, barcode: code, kind: 'retail', sale_price: '' })
  }
  const name = ask?.name.trim() ?? '', taken = !!name && (catalogue.some((p) => p.is_active && (p.name_ar === name || p.name_en === name)) || lines.some((l) => l.fresh && l.name_ar === name))
  return <div>
    <ProductPick branch={branch} onPick={(p, scan) => onChange((all) => addTo(all, p, scan, crypto.randomUUID()))} onUnknown={unknown} />
    <div className="list" onKeyDown={noEnter}>{lines.map((l) => <div className="li pack" key={l.key}>
      <span className="grow" style={{ minWidth: 150 }}><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi> {l.fresh && <span className="pill info">{t('pur.fresh')}</span>}<PackNote line={l} /></span>
      <PackFields line={l} onChange={(v) => set(l.key, v)} />
      <span className="money" style={{ minWidth: 80 }}>{formatKWD(lineTotal(l) || '0', lang)}</span>
      <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => onChange((all) => all.filter((x) => x.key !== l.key))}><Icon name="close" /></button>
      {l.product && (l.product.track_batch || l.product.track_serial) && <div style={{ flexBasis: '100%' }}><TrackIn product={{ ...l.product, track_expiry: catalogue.find((p) => p.id === l.product!.id)?.track_expiry }} qty={baseQty(l)}
        batches={l.batches ?? []} serials={l.serials ?? []} onChange={(v) => set(l.key, v)} />
        {l.product.track_serial && <label className="chk small">{t('pur.buyBack')}<input type="checkbox" className="sw" checked={!!l.buy_back} onChange={(e) => set(l.key, { buy_back: e.target.checked })} /></label>}</div>}</div>)}
      {!lines.length && <p className="small muted">{t('pur.scanFirst')}</p>}</div>
    <Dialog open={!!ask} title={ask?.scanned ? t('pur.unknownCode') : t('pur.unknownName')} onClose={() => setAsk(null)} busy={!name || taken} submitLabel={t('pur.addFresh')}
      onSubmit={() => { const { kind, sale_price, barcode } = ask!; if (!name || taken) return
        onChange((all) => [...all, newLine(crypto.randomUUID(), name, { kind, sale_price: kind === 'retail' ? sale_price.trim() : '', barcode: barcode.trim() })]); setAsk(null) }}>
      {ask && <>
        {ask.scanned && <p><bdi className="code">{ask.scanned}</bdi></p>}
        <p className="small muted">{t(ask.scanned ? 'pur.unknownCodeHelp' : 'pur.unknownNameHelp')}</p>
        <label className="field">{t('inv2.product')}<input className="input" maxLength={120} autoFocus value={ask.name} onChange={(e) => setAsk({ ...ask, name: e.target.value })} required /></label>
        {taken && <p className="notice" role="alert">{t('pur.nameTaken')}</p>}
        <div className="two"><label className="field">{t('inv2.kind')}<select className="input" value={ask.kind} onChange={(e) => setAsk({ ...ask, kind: e.target.value as Fresh['kind'] })}><option value="retail">{t('inv2.k.retail')}</option><option value="supply">{t('inv2.k.supply')}</option></select></label>
          {ask.kind === 'retail' && <label className="field">{t('inv2.salePrice')}<input className="input" dir="ltr" inputMode="decimal" pattern="[0-9]+([.][0-9]{1,3})?" placeholder="0.000" value={ask.sale_price} onChange={(e) => setAsk({ ...ask, sale_price: e.target.value })} /></label>}</div>
        {has('barcode') && <label className="field">{t('pur.pieceCode')}<input className="input" dir="ltr" maxLength={64} value={ask.barcode} onChange={(e) => setAsk({ ...ask, barcode: e.target.value })} /><span className="cap muted">{t('pur.pieceCodeHelp')}</span></label>}
      </>}
    </Dialog>
  </div>
}
