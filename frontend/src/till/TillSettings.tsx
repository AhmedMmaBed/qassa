/** Till settings: one switch for every addition to the till (docs/DECISIONS.md, D-018). Saved as soon as it is pressed. */
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { useBranch } from '../branch'
import { useSalonSettings, type SalonSettings, type TillSwitch } from '../pages/Settings'

export default function TillSettings() {
  const { t } = useTranslation()
  const { can, membership } = useAuth()
  const { branch } = useBranch()
  const { has } = useFeatures(branch?.id)
  const toast = useToast()
  const q = useSalonSettings()
  const s = useSave<SalonSettings>([['salon-settings']], () => toast(t('common.saved')))
  const shop = membership?.tenant_business_type === 'retail'
  const rows: TillSwitch[] = shop ? ['till_quick_cash', 'till_together'] : ['till_keep_cart', 'till_quick_cash', 'till_auto_print']
  return <>
    <Head title={t('tset.title')} sub={t('tset.sub')} />
    <ErrorText error={q.error || s.error} />
    {q.data && <div className="card" style={{ maxWidth: 620 }}>
      {rows.map((k) => { const waits = k === 'till_auto_print' && !has('hardware'); return <label className="chk" key={k}><span>{t(`tset.${k}`)}<small>{t(`tset.${k}Help`)}{waits && ` ${t('tset.needsHardware')}`}</small></span>
        <input type="checkbox" className="sw" disabled={!can('org.manage') || s.busy || (waits && !q.data[k])} checked={!!q.data[k]} onChange={(e) => s.save({ path: '/salon-settings', method: 'PATCH', body: { [k]: e.target.checked } })} /></label> })}
      <div className="notice info"><Icon name="info" />{t('tset.soon')}</div>
    </div>}
  </>
}
