/** The two lines under a cash payment that is rounded: how much, and what to take (or hand over). Nothing when nothing is rounded. */
import { useTranslation } from 'react-i18next'
import { formatKWD, fromFils } from '../money'

export function Rounding({ extra, cash, back }: { extra: bigint; cash: bigint; back?: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  if (!extra) return null
  return <>
    <div className="tot"><span className="muted">{t('till.rounding')}</span><span className="money">{formatKWD(fromFils(extra), lang)}</span></div>
    <div className="tot"><b>{t(back ? 'till.cashOut' : 'till.cashIn')}</b><b className="money">{formatKWD(fromFils(cash), lang)}</b></div>
  </>
}
