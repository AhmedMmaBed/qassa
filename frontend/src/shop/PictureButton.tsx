import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { upload } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { Icon } from '../components/ui'

/** Pick a picture and send it. */
export function PictureButton<T>({ path, onDone }: { path: string; onDone: (r: T) => void }) {
  const { t } = useTranslation()
  const [s, setS] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null })
  const send = async (f?: File) => {
    if (!f) return
    setS({ busy: true, error: null })
    try { const body = new FormData(); body.append('file', f); const r = await upload<T>(path, body); setS({ busy: false, error: null }); onDone(r) } catch (error) { setS({ busy: false, error }) }
  }
  return <div><label className="btn sm"><Icon name="plus" />{t(s.busy ? 'common.loading' : 'shop.upload')}<input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={s.busy} onChange={(e) => { send(e.target.files?.[0]); e.target.value = '' }} /></label><ErrorText error={s.error} /></div>
}
