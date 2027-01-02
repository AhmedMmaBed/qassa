import { useTranslation } from 'react-i18next'

/** Previous and next under a long list. Nothing when it fits one page. */
export function Pager({ page, count, size, onPage }: { page: number; count: number; size: number; onPage: (n: number) => void }) {
  const { t } = useTranslation()
  if (count <= size) return null
  return <div className="row" style={{ gap: 10 }}><button className="btn sm" disabled={page < 2} onClick={() => onPage(page - 1)}>{t('shop.previous')}</button><span>{page} / {Math.ceil(count / size)}</span><button className="btn sm" disabled={page * size >= count} onClick={() => onPage(page + 1)}>{t('shop.next')}</button></div>
}
