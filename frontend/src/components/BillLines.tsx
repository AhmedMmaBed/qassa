import { useTranslation } from 'react-i18next'
import type { BillLine } from '../api/client'
import { formatKWD } from '../money'

/** What an invoice is made of. `short` leaves out a plain month of the plan, which the invoice already says. */
export function BillLines({ lines, short }: { lines?: BillLine[]; short?: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  if (!lines?.length || (short && lines.length === 1 && lines[0].kind === 'plan' && lines[0].months === 1 && !lines[0].days)) return null
  return <div className="cap muted">{lines.map((x) => <div key={x.kind}>{t(`bill.line.${x.kind}`)}{x.kind !== 'plan' && <> <bdi>({x.qty})</bdi></>}
    {x.months > 1 && <> {t('bill.months', { n: x.months })}</>}{x.days !== undefined && <> · {t('bill.days', { n: x.days })}</>} · <bdi className="money">{formatKWD(x.amount, lang)}</bdi></div>)}</div>
}
