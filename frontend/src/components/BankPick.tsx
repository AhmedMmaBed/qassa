/** Which bank a payment leaves or reaches. Shown only when the company has several (accounts under "Bank" in the chart of accounts). */
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from './ErrorText'
import { nameOf } from './ui'

export type Bank = { id: number; name_ar: string; name_en: string }

export function useBanks(entity?: number) {
  return useQuery({ enabled: !!entity, queryKey: ['banks', entity], queryFn: () => api<{ banks: Bank[] }>(`/accounting/banks?legal_entity_id=${entity}`) })
}

export function BankPick({ entity, value, onChange, label }: { entity?: number; value?: number | null; onChange: (id: number | null) => void; label?: string }) {
  const { t, i18n } = useTranslation()
  const q = useBanks(entity)
  const banks = q.data?.banks ?? []
  if (q.error) return <ErrorText error={q.error} />
  if (banks.length < 2) return null
  return <label className="field">{label ?? t('bank.which')}<select className="input" required value={value ?? ''} onChange={(e) => onChange(Number(e.target.value) || null)}>
    <option value="">{t('bank.choose')}</option>
    {banks.map((b, i) => <option key={b.id} value={b.id}>{nameOf(b, i18n.language as 'ar' | 'en')}{i === 0 ? ` (${t('bank.main')})` : ''}</option>)}</select></label>
}
