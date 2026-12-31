/** Two big buttons that finish the invoice with one press (D-023, switch "till_one_press"), right under what is due.
 *  The page decides when the cart may be paid. */
import { useTranslation } from 'react-i18next'
import { formatKWD, fromFils } from '../money'
import type { Quick } from './onePress'
import { cashExtra } from './rounding'

export function OnePress({ due, ready, noCash, round, onPay }: { due: bigint; round?: boolean; ready: boolean; noCash?: string; onPay: (m: Quick) => void }) {
  const { t, i18n } = useTranslation()
  if (due <= 0n) return null
  const extra = cashExtra([{ method: 'cash', amount: fromFils(due) }], due, round)      // rounded: the button says what to take
  return <div className="two" role="group" aria-label={t('till.onePress')}>
    <button type="button" className="btn primary lg" disabled={!ready || !!noCash} title={noCash} onClick={() => onPay('cash')}>{t(extra ? 'pos.m.cash' : 'till.oneCash')}{extra !== 0n && <> <span className="money">{formatKWD(fromFils(due + extra), i18n.language as 'ar' | 'en')}</span></>}</button>
    <button type="button" className="btn primary lg" disabled={!ready} onClick={() => onPay('knet')}>{t('pos.m.knet')}</button>
  </div>
}
