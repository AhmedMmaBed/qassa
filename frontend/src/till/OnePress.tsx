/** Two big buttons that finish the invoice with one press (D-023, switch "till_one_press"), right under what is due.
 *  The page decides when the cart may be paid. */
import { useTranslation } from 'react-i18next'
import type { Quick } from './onePress'

export function OnePress({ due, ready, noCash, onPay }: { due: bigint; ready: boolean; noCash?: string; onPay: (m: Quick) => void }) {
  const { t } = useTranslation()
  if (due <= 0n) return null
  return <div className="two" role="group" aria-label={t('till.onePress')}>
    <button type="button" className="btn primary lg" disabled={!ready || !!noCash} title={noCash} onClick={() => onPay('cash')}>{t('till.oneCash')}</button>
    <button type="button" className="btn primary lg" disabled={!ready} onClick={() => onPay('knet')}>{t('pos.m.knet')}</button>
  </div>
}
