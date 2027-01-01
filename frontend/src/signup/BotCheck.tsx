import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

type Api = { render: (el: HTMLElement, o: Record<string, unknown>) => string; remove: (id: string) => void }
const win = window as unknown as { turnstile?: Api }
let loading: Promise<Api> | null = null

const script = () => (loading ??= new Promise<Api>((ok, no) => {
  const s = document.createElement('script')
  s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
  s.async = true
  s.onload = () => (win.turnstile ? ok(win.turnstile) : no(new Error('turnstile')))
  s.onerror = () => { s.remove(); loading = null; no(new Error('turnstile')) }
  document.head.append(s)
}))

/** Cloudflare's check that a person fills in the form. Usually it passes by itself. `onToken('')` means there is no good answer now.
 *  An answer works once: the parent gives a new `key` to ask again. */
export function BotCheck({ siteKey, lang, onToken }: { siteKey: string; lang: string; onToken: (token: string) => void }) {
  const { t } = useTranslation()
  const box = useRef<HTMLDivElement>(null)
  const tell = useRef(onToken)
  useEffect(() => { tell.current = onToken })
  const [failed, setFailed] = useState(false)
  const [again, setAgain] = useState(0)
  useEffect(() => {
    let id = '', gone = false
    script().then((api) => {
      if (gone || !box.current) return
      id = api.render(box.current, { sitekey: siteKey, action: 'signup', language: lang, size: window.innerWidth < 350 ? 'compact' : 'flexible', theme: 'light',
        callback: (x: string) => { setFailed(false); tell.current(x) }, 'expired-callback': () => tell.current(''), 'error-callback': () => { tell.current(''); setFailed(true); return true } })
    }, () => { if (!gone) setFailed(true) })
    return () => { gone = true; tell.current(''); if (id) win.turnstile?.remove(id) }
  }, [siteKey, lang, again])
  return <div>{/* the check is never narrower than 300 px */}
    <div ref={box} style={{ minHeight: failed ? 0 : 65, margin: '0 min(0px, (100% - 300px) / 2)' }} />
    {failed && <div className="notice bad"><span className="grow">{t('su.checkDown')}</span><button type="button" className="btn sm" onClick={() => { setFailed(false); setAgain(again + 1) }}>{t('common.retry')}</button></div>}</div>
}
