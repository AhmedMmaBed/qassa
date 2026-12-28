import { useTranslation } from 'react-i18next'
import { Falcon, type Pose } from '../falcon'
import { LangToggle } from './ErrorText'
import { Logo, useBizTheme } from './ui'

/** The page a customer opens from a link: paying, rating, the reward card. A shop's is on KUW1's stage with the falcon, a salon's stays as it was.
 *  `retail` is unknown until the server answers, and on a link that
 *  leads nowhere: then no business is named. The page itself calls setShopWords, before it asks for any text. */
export function PublicCard({ retail, name, sub, pose, children }: { retail?: boolean; name?: string; sub?: string; pose?: Pose; children: React.ReactNode }) {
  const { t } = useTranslation()
  useBizTheme(retail ? 'retail' : '')
  return <div className={`login${retail ? ' stage pub' : ''}`}>
    {retail && pose && <Falcon pose={pose} />}
    <div className="card"><div className="row sb">{retail === undefined ? <b>{t('app.name')}</b> : <Logo biz={retail ? 'retail' : 'kids'} title={name || t('app.name')} sub={sub || ''} />}<LangToggle className="btn sm" /></div>{children}</div>
  </div>
}
