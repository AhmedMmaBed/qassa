/** What customers often buy with the last product added. A press puts it in the cart like any other product. */
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { nameOf } from '../components/ui'
import type { RProduct } from '../pages/Products'
import { useDebounced } from './useDebounced'

export function Together({ branch, last, inCart, onPick }: { branch: number; last: number | undefined; inCart: number[]; onPick: (p: RProduct) => void }) {
  const { t, i18n } = useTranslation()
  const asked = useDebounced(last, 400)      // fast scanning asks about the last one only
  const q = useQuery({ queryKey: ['till-together', branch, asked], enabled: !!asked && asked === last, staleTime: 600_000, retry: false,
    queryFn: () => api<{ results: RProduct[] }>(`/pos/together/${asked}?branch_id=${branch}`) })
  const rows = asked === last ? (q.data?.results ?? []).filter((p) => !inCart.includes(p.id)).slice(0, 3) : []
  if (!rows.length) return null
  return <div className="row" role="group" aria-label={t('till.together')} style={{ gap: 6, flexWrap: 'wrap', margin: '4px 0 8px' }}><span className="cap muted">{t('till.together')}</span>
    {rows.map((p) => <button key={p.id} type="button" className="btn sm" style={{ borderRadius: 99, background: 'var(--brand-soft)' }} onClick={() => onPick(p)}>✨ {nameOf(p, i18n.language)}</button>)}</div>
}
