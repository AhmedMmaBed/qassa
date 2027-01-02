import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { here } from '../base'
import { ErrorText } from '../components/ErrorText'
import { PublicCard } from '../components/PublicCard'
import { setShopWords } from '../i18n/words'
import { formatKWD } from '../money'

type Info = { status: string; amount: string; invoice: string; salon: string; retail?: boolean }

/** Where the payment company sends the customer back (/pay/<ref>). The state comes from our server, which checks with that company. */
export default function Pay() {
  const { t, i18n } = useTranslation()
  const ref = here().split('/')[2] || ''
  const [info, setInfo] = useState<Info | null>(null)
  const [err, setErr] = useState<unknown>(null)
  useEffect(() => {
    let n = 0
    const load = () => api<Info>(`/public/pay/${encodeURIComponent(ref)}`).then((r) => {
      setInfo(r)
      if (r.status === 'created' && ++n < 10) timer = window.setTimeout(load, 3000)   // the check runs in the background
    }, setErr)
    let timer = window.setTimeout(load, 0)
    return () => window.clearTimeout(timer)
  }, [ref])
  setShopWords(!!info?.retail)
  const ok = info?.status === 'paid'
  const bad = info && ['declined', 'failed', 'voided'].includes(info.status)
  return (
    <PublicCard retail={info?.retail} name={info?.salon} sub={info ? `${t('fb.invoice')} ${info.invoice}` : ''} pose={ok ? 'success' : bad ? 'warning' : 'till'}>
      {info && <>
        <h1>{ok ? t('payp.ok') : bad ? t('payp.bad') : info.status === 'review' ? t('payp.review') : t('payp.wait')}</h1>
        <div className="small muted">{formatKWD(info.amount, i18n.language as 'ar' | 'en')}</div>
        <div className="small muted">{ok ? t('payp.okHelp') : bad ? t('payp.badHelp') : info.status === 'review' ? t('payp.reviewHelp') : t('payp.waitHelp')}</div>
      </>}
      <ErrorText error={err} />
    </PublicCard>
  )
}
