/** Everything a shop chooses about its products, buying and stock, in one place. Rules are saved as soon as they are changed, by the owner's side only. */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { PlaceSelect, useWarehouses, type Warehouse } from '../stock/common'
import { Places } from '../stock/Places'
import { receivingPlace, useBuyingSettings, type BuyingSettings as Rules } from '../stock/settings'
import { Lists, useUnits } from './Products'

type Tab = 'products' | 'buying' | 'stock'
const CARD = { maxWidth: 620, display: 'grid', gap: 14 }
const TABS: Tab[] = ['products', 'buying', 'stock']

/** A number that is saved when it is left, not at every key. */
function Num({ label, help, value, whole, required, disabled, onSave }: { label: string; help: string; value: string; whole?: boolean; required?: boolean; disabled: boolean; onSave: (v: string) => void }) {
  const [v, setV] = useState<string | null>(null)
  const leave = () => { if (v !== null && v !== value && (v || !required)) onSave(v); setV(null) }
  return <label className="field">{label}<input className="input" dir="ltr" inputMode={whole ? 'numeric' : 'decimal'} style={{ maxWidth: 160 }} disabled={disabled} value={v ?? value}
    onChange={(e) => setV(e.target.value.replace(whole ? /\D/g : /[^\d.]/g, ''))} onBlur={leave} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} /><span className="cap muted">{help}</span></label>
}

export default function BuyingSettings() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const { can, membership } = useAuth()
  const { branch } = useBranch()
  const { has, ready } = useFeatures(branch?.id)
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const { settings: s, ready: known, error } = useBuyingSettings()
  const units = useUnits()
  const houses = useWarehouses(branch?.id, !!branch && has('warehouses'))
  const saved = () => toast(t('common.saved'))
  const rules = useSave<Rules>([['buying-settings'], ['stock-alerts'], ['batches']], saved)
  const place = useSave<Warehouse>([['warehouses']], saved)
  if (!branch || !ready) return <p className="muted">{t('common.loading')}</p>
  if (!has('product_catalogue')) return <Navigate to="/" replace />      // salons have none of this
  const tab = TABS.find((x) => x === params.get('tab')) ?? 'products'
  const boss = can('org.manage') && !!membership?.all_branches, off = !boss || !known || rules.busy
  const set = (body: Partial<Rules>) => rules.save({ path: '/stock/settings', method: 'PATCH', body })
  const into = receivingPlace(houses.data)
  const receiveIn = (id: string) => { if (id !== into) place.save({ path: `/stock/warehouses/${id || into}`, method: 'PATCH', body: { receives: !!id } }) }
  const active = units.data?.filter((u) => u.is_active) ?? []
  const uncounted = has('units') ? active.filter((u) => u.size == null && !u.decimals && !['pc', 'g'].includes(u.code) && u.id !== s.base_unit) : []
  const sw = (k: 'ref_required' | 'count_blind' | 'invoice_approval') => <label className="chk"><span>{t(`bset.${k}`)}<small>{t(`bset.${k}Help`)}</small></span>
    <input type="checkbox" className="sw" disabled={off} checked={s[k]} onChange={(e) => set({ [k]: e.target.checked })} /></label>
  return <>
    <Head title={t('bset.title')} sub={t('bset.sub')} />
    <div className="tabs">{TABS.map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setParams({ tab: x }, { replace: true })}>{t(`bset.tab.${x}`)}</button>)}</div>
    <ErrorText error={error ?? rules.error ?? place.error} />
    {!boss && <div className="notice info"><Icon name="info" />{t('bset.ownerOnly')}</div>}
    <div style={{ display: 'grid', gap: 18, gridTemplateColumns: 'minmax(0,1fr)' }}>
      {tab === 'products' && <>
        <section className="card" style={CARD}><h2>{t('bset.newProduct')}</h2><p className="small muted">{t('bset.newProductHelp')}</p>
          <label className="field">{t('ret.baseUnit')}<select className="input" disabled={off} value={s.base_unit ?? ''} onChange={(e) => set({ base_unit: Number(e.target.value) || null })}>
            <option value="">{t('bset.usualUnit')}</option>{units.data?.filter((u) => u.is_active || u.id === s.base_unit).map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)}</option>)}</select></label>
          <Num label={t('ret.reorder')} help={t('bset.reorderHelp')} value={s.reorder_level == null ? '' : String(Number(s.reorder_level))} disabled={off} onSave={(v) => set({ reorder_level: v || null })} />
        </section>
        {uncounted.length > 0 && <div className="notice"><Icon name="alert" />{t('bset.uncounted', { names: uncounted.map((u) => nameOf(u, lang)).join(lang === 'ar' ? '، ' : ', ') })}</div>}
        <Lists edit={can('inventory.adjust')} />
      </>}
      {tab === 'buying' && <section className="card" style={CARD}><h2>{t('bset.tab.buying')}</h2>
        <div className="field">{t('bset.pay_first')}<div className="seg">{(['later', 'cash', 'transfer'] as const).map((p) => <button type="button" key={p} disabled={off} className={s.pay_first === p ? 'on' : ''} onClick={() => p !== s.pay_first && set({ pay_first: p })}>{t(`inv2.pay_${p}`)}</button>)}</div>
          <span className="cap muted">{t('bset.pay_firstHelp')}</span></div>
        {sw('ref_required')}
        {has('purchase_orders') && <><Num label={t('bset.cash_limit')} help={t('bset.cash_limitHelp')} required={s.invoice_approval} value={s.cash_limit == null ? '' : String(Number(s.cash_limit))} disabled={off} onSave={(v) => set({ cash_limit: v || null })} />
          <Num label={t('bset.cash_day_limit')} help={t('bset.cash_day_limitHelp')} required={s.invoice_approval} value={s.cash_day_limit == null ? '' : String(Number(s.cash_day_limit))} disabled={off} onSave={(v) => set({ cash_day_limit: v || null })} />
          {sw('invoice_approval')}</>}
      </section>}
      {tab === 'stock' && <>
        <section className="card" style={CARD}><h2>{t('bset.tab.stock')}</h2>
          {has('warehouses') && <fieldset disabled={!can('org.manage') || place.busy || !houses.data} style={{ border: 0, padding: 0, margin: 0 }}>
            <PlaceSelect label={t('bset.receives')} value={into} onChange={receiveIn} warehouses={houses.data?.filter((w) => ['storage', 'central'].includes(w.kind))} />
            <span className="cap muted">{t('bset.receivesHelp', { branch: nameOf(branch, lang) })}</span></fieldset>}
          {has('expiry') && <Num label={t('bset.expiry_days')} help={t('bset.expiry_daysHelp')} whole required value={String(s.expiry_days)} disabled={off} onSave={(v) => set({ expiry_days: Number(v) })} />}
          {has('stocktaking') && sw('count_blind')}
          <div className="field">{t('bset.costing')}<b>{t(`bset.${s.costing}`)}</b><span className="cap muted">{t(`bset.${s.costing}Help`)}</span></div>
        </section>
        {has('warehouses') && <Places branch={branch} />}
      </>}
    </div>
  </>
}
