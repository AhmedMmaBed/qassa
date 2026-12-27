import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { nameOf } from '../components/ui'
import type { Named } from './common'

/** The tax rate of a product. Empty = the company's main rate. */
export function TaxRatePick({ value, onChange }: { value: string; onChange: (code: string) => void }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['tax-codes'], queryFn: () => api<{ codes: (Named & { code: string; percent: string })[] }>('/accounting/tax/codes') })
  const codes = q.data?.codes ?? []
  if (!codes.length && !value) return null
  return <label className="field">{t('tax.product')}<select className="input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{t('tax.main')}</option>
    {value && !codes.some((c) => c.code === value) && <option value={value}>{value}</option>}
    {codes.map((c) => <option key={c.code} value={c.code}>{`${nameOf(c, i18n.language)} (${Number(c.percent)}%)`}</option>)}</select></label>
}
