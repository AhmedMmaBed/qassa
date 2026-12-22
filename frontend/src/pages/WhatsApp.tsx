import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, Stat, useToast } from '../components/ui'

type Msg = { id: number; to: string; kind: string; preview: string; status: 'sent' | 'failed'; error: string; created_at: string }
type St = { gateway: string; state: 'new' | 'connecting' | 'open' | 'close'; phone: string; checked_at: string | null; connected_at: string | null; messages: Msg[]; qr?: string | null; gateway_error?: string | null }

const PILL = { open: 'good', connecting: 'warn', close: 'bad', new: 'mute' } as const
const dt = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })

/** The company's own WhatsApp number (D-002): connect by scanning a QR from the salon's phone. */
export default function WhatsApp() {
  const { t, i18n } = useTranslation()
  const [qr, setQr] = useState<string | null>(null)
  const st = useQuery({ queryKey: ['whatsapp'], queryFn: () => api<St>('/whatsapp'),
    refetchInterval: (q) => (q.state.data?.state === 'connecting' || qr ? 3000 : false) })
  const connect = useSave<St>([['whatsapp']], (r) => setQr(r.qr ?? null))
  const disconnect = useSave<St>([['whatsapp']], () => setQr(null))
  const s = st.data
  const showQr = qr && s?.state !== 'open'
  return (
    <>
      <Head title={t('nav.whatsapp')} sub={t('wa.sub')}>
        {s && s.state !== 'open' && <button className="btn primary" disabled={connect.busy} onClick={() => connect.save({ path: '/whatsapp/connect' })}><Icon name="whatsapp" />{t('wa.connect')}</button>}
        {s?.state === 'open' && <button className="btn danger" disabled={disconnect.busy} onClick={() => disconnect.save({ path: '/whatsapp/disconnect' })}>{t('wa.disconnect')}</button>}
      </Head>
      <ErrorText error={st.error || connect.error || disconnect.error} />
      {s && s.gateway !== 'evolution' && <div className="notice"><Icon name="alert" />{t('wa.noGateway')}</div>}
      {s?.gateway_error && <div className="notice"><Icon name="alert" />{t(`errors.${s.gateway_error}`)}</div>}
      {s && <div className="grid stats" style={{ marginBottom: 14 }}>
        <Stat label={t('wa.state')} value={<span className={`pill ${PILL[s.state]}`}>{t(`wa.st.${s.state}`)}</span>} />
        <Stat label={t('wa.number')} value={s.phone ? <bdi className="num" dir="ltr">+{s.phone}</bdi> : '—'} />
        <Stat label={t('wa.sent')} value={<bdi>{s.messages.filter((m) => m.status === 'sent').length}</bdi>} />
        <Stat label={t('wa.failed')} value={<bdi>{s.messages.filter((m) => m.status === 'failed').length}</bdi>} />
      </div>}
      {showQr && <div className="card" style={{ display: 'flex', gap: 24, alignItems: 'center', flexWrap: 'wrap', marginBottom: 14 }}>
        <img src={qr!} alt="QR" width={240} height={240} style={{ borderRadius: 12, border: '1px solid var(--line)' }} />
        <div style={{ flex: 1, minWidth: 220 }}>
          <h2>{t('wa.scanTitle')}</h2>
          <ol className="small" style={{ lineHeight: 2 }}><li>{t('wa.step1')}</li><li>{t('wa.step2')}</li><li>{t('wa.step3')}</li></ol>
          <div className="small muted">{t('wa.qrExpires')}</div>
        </div>
      </div>}
      <div className="notice info"><Icon name="info" />{t('wa.risk')}</div>
      <AutoMessages />
      <h2 style={{ margin: '18px 0 10px' }}>{t('wa.log')}</h2>
      <div className="tw"><table><thead><tr><th>{t('inv.time')}</th><th>{t('wa.to')}</th><th>{t('wa.kind')}</th><th>{t('org.status')}</th><th>{t('wa.detail')}</th></tr></thead>
        <tbody>{s?.messages.map((m) => <tr key={m.id}><td className="num">{dt(m.created_at, i18n.language)}</td><td className="num" dir="ltr" style={{ textAlign: 'start' }}>+{m.to}</td>
          <td>{t(`wa.k.${m.kind}`, { defaultValue: m.kind })}</td>
          <td><span className={`pill ${m.status === 'sent' ? 'good' : 'bad'}`}>{t(`wa.ms.${m.status}`)}</span></td>
          <td className="small muted">{m.error || m.preview}</td></tr>)}
          {s?.messages.length === 0 && <tr><td colSpan={5} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    </>
  )
}

type Auto = { booking_confirmation: boolean; reminder: boolean; reminder_hours: number; receipt: boolean; feedback: boolean; google_review_url: string; winback: boolean; winback_days: number; winback_coupon: string; rebook: boolean; installment_reminder: boolean; installment_days_before: number
  receipt_template_ar: string; receipt_template_en: string; receipt_default_ar: string; receipt_default_en: string; receipt_fields: string[] }

/** The salon writes its own receipt message (Arabic and English); {fields} are filled from the invoice. */
function ReceiptWording({ d, save, busy }: { d: Auto; save: (p: Partial<Auto>) => void; busy: boolean }) {
  const { t } = useTranslation()
  const [lang, setLang] = useState<'ar' | 'en'>('ar')
  const key = lang === 'ar' ? 'receipt_template_ar' : 'receipt_template_en'
  const def = lang === 'ar' ? d.receipt_default_ar : d.receipt_default_en
  const [text, setText] = useState<Record<string, string>>({ ar: d.receipt_template_ar || d.receipt_default_ar, en: d.receipt_template_en || d.receipt_default_en })
  const cur = text[lang]
  const sample: Record<string, string> = lang === 'ar'
    ? { salon: 'صالون قصّة', branch: 'حولي', customer: 'نورة', number: 'INV-2026-000123', date: '2026-12-15 18:30', total: '17.500', paid: 'كي-نت',
        services: '• قص شعر (سارة) — 7.500\n• صبغة (ريم) — 10.000', points: 'رصيد نقاطك: 40' }
    : { salon: 'Qassa Salon', branch: 'Hawally', customer: 'Noura', number: 'INV-2026-000123', date: '2026-12-15 18:30', total: '17.500', paid: 'KNET',
        services: '• Haircut (Sara) — 7.500\n• Colour (Reem) — 10.000', points: 'Your points: 40' }
  const preview = cur.replace(/\{(\w+)\}/g, (m, k: string) => sample[k] ?? m)
  const insert = (f: string) => setText({ ...text, [lang]: `${cur}{${f}}` })
  const changed = cur !== ((lang === 'ar' ? d.receipt_template_ar : d.receipt_template_en) || def)
  return <div style={{ margin: '8px 0 14px' }}>
    <div className="row" style={{ alignItems: 'center', gap: 8 }}>
      <b>{t('wa.tpl.title')}</b>
      <div className="seg" style={{ marginInlineStart: 'auto' }}>
        <button className={lang === 'ar' ? 'on' : ''} onClick={() => setLang('ar')}>العربية</button>
        <button className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')}>English</button>
      </div>
    </div>
    <div className="small muted" style={{ margin: '4px 0' }}>{t('wa.tpl.help')}</div>
    <div className="row" style={{ gap: 6, flexWrap: 'wrap', margin: '6px 0' }}>
      {d.receipt_fields.map((f) => <button key={f} className="btn sm" onClick={() => insert(f)} title={t(`wa.tpl.f.${f}`)}>{`{${f}}`} · {t(`wa.tpl.f.${f}`)}</button>)}
    </div>
    <div className="grid g2">
      <label className="field">{t('wa.tpl.text')}<textarea className="input" rows={9} dir={lang === 'ar' ? 'rtl' : 'ltr'} value={cur} onChange={(e) => setText({ ...text, [lang]: e.target.value })} /></label>
      <div className="field">{t('wa.tpl.preview')}<div className="input" style={{ whiteSpace: 'pre-wrap', background: '#E7FFDB', minHeight: 180 }} dir={lang === 'ar' ? 'rtl' : 'ltr'}>{preview}</div></div>
    </div>
    <div className="row" style={{ gap: 8 }}>
      <button className="btn primary" disabled={busy || !changed} onClick={() => save({ [key]: cur === def ? '' : cur })}>{t('common.save')}</button>
      <button className="btn" disabled={busy} onClick={() => { setText({ ...text, [lang]: def }); save({ [key]: '' }) }}>{t('wa.tpl.reset')}</button>
    </div>
  </div>
}

/** Automatic service messages from the salon's own number (D-012). */
function AutoMessages() {
  const { t } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['wa-auto'], queryFn: () => api<Auto>('/whatsapp/auto-settings') })
  const s = useSave<Auto>([['wa-auto']], () => toast(t('common.saved')))
  const set = (patch: Partial<Auto>) => s.save({ path: '/whatsapp/auto-settings', method: 'PATCH', body: patch })
  const d = q.data
  if (!d) return null
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <h2>{t('wa.auto.title')}</h2><div className="small muted">{t('wa.auto.sub')}</div>
      <label className="chk"><span>{t('wa.auto.confirm')}<small>{t('wa.auto.confirmHelp')}</small></span><input type="checkbox" className="sw" checked={d.booking_confirmation} disabled={s.busy} onChange={(e) => set({ booking_confirmation: e.target.checked })} /></label>
      <label className="chk"><span>{t('wa.auto.reminder')}<small>{t('wa.auto.reminderHelp', { n: d.reminder_hours })}</small></span><input type="checkbox" className="sw" checked={d.reminder} disabled={s.busy} onChange={(e) => set({ reminder: e.target.checked })} /></label>
      {d.reminder && <label className="field" style={{ maxWidth: 220 }}>{t('wa.auto.hours')}<select className="input" value={d.reminder_hours} onChange={(e) => set({ reminder_hours: Number(e.target.value) })}>
        {[1, 2, 3, 6, 12, 24].map((h) => <option key={h} value={h}>{t('wa.auto.hoursN', { n: h })}</option>)}</select></label>}
      <label className="chk"><span>{t('wa.auto.receipt')}<small>{t('wa.auto.receiptHelp')}</small></span><input type="checkbox" className="sw" checked={d.receipt} disabled={s.busy} onChange={(e) => set({ receipt: e.target.checked })} /></label>
      <ReceiptWording d={d} save={(patch) => set(patch)} busy={s.busy} />
      <label className="chk"><span>{t('wa.auto.inst')}<small>{t('wa.auto.instHelp', { n: d.installment_days_before })}</small></span><input type="checkbox" className="sw" checked={d.installment_reminder} disabled={s.busy} onChange={(e) => set({ installment_reminder: e.target.checked })} /></label>
      {d.installment_reminder && <label className="field" style={{ maxWidth: 220 }}>{t('wa.auto.instDays')}<select className="input" value={d.installment_days_before} onChange={(e) => set({ installment_days_before: Number(e.target.value) })}>
        {[0, 1, 2, 3, 5, 7].map((n) => <option key={n} value={n}>{n === 0 ? t('wa.auto.instSameDay') : t('wa.auto.daysN', { n })}</option>)}</select></label>}
      <label className="chk"><span>{t('wa.auto.feedback')}<small>{t('wa.auto.feedbackHelp')}</small></span><input type="checkbox" className="sw" checked={d.feedback} disabled={s.busy} onChange={(e) => set({ feedback: e.target.checked })} /></label>
      {d.feedback && <label className="field">{t('wa.auto.reviewUrl')}<input className="input" dir="ltr" type="url" placeholder="https://g.page/r/…/review" defaultValue={d.google_review_url}
        onBlur={(e) => e.target.value !== d.google_review_url && set({ google_review_url: e.target.value.trim() })} /><small className="muted">{t('wa.auto.reviewUrlHelp')}</small></label>}
      <h3 style={{ margin: '14px 0 4px' }}>{t('wa.auto.marketing')}</h3>
      <label className="chk"><span>{t('wa.auto.rebook')}<small>{t('wa.auto.rebookHelp')}</small></span><input type="checkbox" className="sw" checked={d.rebook} disabled={s.busy} onChange={(e) => set({ rebook: e.target.checked })} /></label>
      <label className="chk"><span>{t('wa.auto.winback')}<small>{t('wa.auto.winbackHelp', { n: d.winback_days })}</small></span><input type="checkbox" className="sw" checked={d.winback} disabled={s.busy} onChange={(e) => set({ winback: e.target.checked })} /></label>
      {d.winback && <div className="two">
        <label className="field">{t('wa.auto.winbackDays')}<select className="input" value={d.winback_days} onChange={(e) => set({ winback_days: Number(e.target.value) })}>
          {[21, 30, 45, 60, 90].map((n) => <option key={n} value={n}>{t('wa.auto.daysN', { n })}</option>)}</select></label>
        <label className="field">{t('wa.auto.winbackCoupon')}<input className="input" dir="ltr" placeholder="BACK10" defaultValue={d.winback_coupon}
          onBlur={(e) => e.target.value.trim().toUpperCase() !== d.winback_coupon && set({ winback_coupon: e.target.value.trim() })} /></label>
      </div>}
      <ErrorText error={s.error} />
    </div>
  )
}
