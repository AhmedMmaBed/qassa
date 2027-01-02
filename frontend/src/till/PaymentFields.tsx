/** One payment that settles an invoice: how, how much and the reference, with cash to the nearest 5 fils where that is on. Used by the invoice and by online orders. */
import { useTranslation } from 'react-i18next'
import { overCashLimit } from '../cashLimit'
import { safeFils } from '../money'
import { useSalonSettings } from '../pages/Settings'
import { usePayMethods } from '../payMethods'
import { Rounding } from './Rounding'
import { cashExtra, roundCash } from './rounding'

export type OnePay = { method: string; amount: string; reference: string }

/** `whole`: the sum that leaves nothing owed; only then is cash rounded. */
export function usePayBody(pay: OnePay, whole: bigint) {
  const on = useSalonSettings().data?.cash_rounding
  return { extra: cashExtra([pay], whole, on), body: pay.method.startsWith('custom:') ? { method: 'custom', method_id: Number(pay.method.slice(7)), amount: pay.amount, reference: pay.reference } : roundCash([pay], whole, on)[0] }
}

/** `total`: of the whole invoice, for the legal limit on cash. `fixed`: the amount is not for the employee to change. */
export function PaymentFields({ pay, onChange, whole, total, fixed }: { pay: OnePay; onChange: (p: OnePay) => void; whole: bigint; total: string; fixed?: boolean }) {
  const { t, i18n } = useTranslation()
  const settings = useSalonSettings().data
  const own = (usePayMethods().data ?? []).filter((m) => m.is_active)
  const { extra } = usePayBody(pay, whole)
  const needsRef = pay.method.startsWith('custom:') ? !!own.find((m) => `custom:${m.id}` === pay.method)?.needs_reference : pay.method === 'knet' ? settings?.knet_reference !== false : pay.method !== 'cash'
  return <>
    <div className="two">
      <label className="field">{t('inv.method')}<select className="input" value={pay.method} onChange={(e) => onChange({ ...pay, method: e.target.value })}>
        {(['cash', 'knet', 'transfer'] as const).map((m) => <option key={m} value={m}>{t(`pos.m.${m}`)}</option>)}
        {own.map((m) => <option key={m.id} value={`custom:${m.id}`}>{(i18n.language === 'en' && m.name_en) || m.name_ar}</option>)}</select></label>
      <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" readOnly={fixed} value={pay.amount} onChange={(e) => onChange({ ...pay, amount: e.target.value })} required /></label>
      {needsRef && <label className="field">{t('pos.knetRef')}<input className="input" dir="ltr" value={pay.reference} onChange={(e) => onChange({ ...pay, reference: e.target.value })} required /></label>}
    </div>
    <Rounding extra={extra} cash={safeFils(pay.amount) + extra} />
    {pay.method === 'cash' && overCashLimit(total, settings?.cash_limit) && <div className="notice bad">{t('errors.cash_over_limit')}</div>}
  </>
}
