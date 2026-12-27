import { useTranslation } from 'react-i18next'
import type { Invoice } from '../api/client'
import { formatKWD, fromFils, toFils } from '../money'

/** The tax inside an invoice, one row per rate. Prices include it, so it is shown under the total and never added. */
export function TaxLines({ inv }: { inv: Invoice }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const by = new Map<string, bigint>()
  for (const l of inv.lines) if (l.tax_code) by.set(l.tax_percent ?? '0', (by.get(l.tax_percent ?? '0') ?? 0n) + toFils(l.tax))
  return <>{[...by].map(([p, v]) => <div className="r cap" key={p}><span>{t('tax.inside', { p: Number(p) })}</span><span className="money">{formatKWD(fromFils(v), lang)}</span></div>)}</>
}
