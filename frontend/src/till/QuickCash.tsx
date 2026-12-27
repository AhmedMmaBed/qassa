/** One press for what the customer hands over: the exact amount, or the notes that cover it. It fills "cash tendered" and nothing else. */
import { useTranslation } from 'react-i18next'
import { formatKWD, fromFils } from '../money'
import { notes } from './notes'

export function QuickCash({ due, value, onPick }: { due: bigint; value: bigint | null; onPick: (amount: string) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  if (due <= 0n) return null
  return <div className="row" role="group" aria-label={t('till.quickCash')} style={{ gap: 6, flexWrap: 'wrap' }}>
    <button type="button" className={`btn sm ${value === due ? 'primary' : ''}`} aria-pressed={value === due} onClick={() => onPick(fromFils(due))}>{t('till.exact')}</button>
    {notes(due).map((n) => <button type="button" key={String(n)} className={`btn sm ${value === n ? 'primary' : ''}`} aria-pressed={value === n} onClick={() => onPick(fromFils(n))}><span className="money">{formatKWD(fromFils(n), lang)}</span></button>)}
  </div>
}
