import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'

type Program = {
  id: number; kind: 'points' | 'stamp' | 'cashback' | 'tier'; name_ar: string; name_en: string
  slug: string; status: 'draft' | 'published' | 'archived'; rule_version: number; rules: Record<string, unknown>; is_active: boolean
}
type Form = { kind: 'points' | 'stamp'; name_ar: string; slug: string; points_per_kd: string; stamps_target: string }

/** Loyalty & Rewards — programs (Phase 2): create, publish and get each program's public enrolment link. */
export default function LoyaltyPrograms() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const programs = useQuery({ queryKey: ['loyalty-programs'], queryFn: () => api<Program[]>('/loyalty/programs') })
  const [form, setForm] = useState<Form | null>(null)
  const save = useSave<Program>([['loyalty-programs']], () => { setForm(null); toast(t('common.saved')) })
  const pub = useSave<Program>([['loyalty-programs']], () => toast(t('loy2.published')))
  const manage = can('loyalty.manage_programs')
  const origin = typeof location !== 'undefined' ? location.origin : ''

  return (
    <>
      <Head title={t('loy2.title')} sub={t('loy2.sub')}>
        {manage && <button className="btn primary" onClick={() => { save.reset(); setForm({ kind: 'points', name_ar: '', slug: '', points_per_kd: '10', stamps_target: '6' }) }}>
          <Icon name="plus" />{t('loy2.newProgram')}</button>}
      </Head>

      <div className="tw"><table><thead><tr>
        <th>{t('loy2.name')}</th><th>{t('loy2.kind')}</th><th>{t('loy2.status')}</th><th className="n">{t('loy2.version')}</th><th>{t('loy2.enrollLink')}</th><th /></tr></thead>
        <tbody>{programs.data?.map((p) => <tr key={p.id}>
          <td>{p.name_ar}<span className="small muted"> · {p.slug}</span></td>
          <td><span className="pill mute">{t(`loy2.k.${p.kind}`)}</span></td>
          <td><span className={`pill ${p.status === 'published' ? 'good' : 'mute'}`}>{t(`loy2.st.${p.status}`)}</span></td>
          <td className="n num">{p.rule_version || '—'}</td>
          <td>{p.status === 'published'
            ? <button className="btn sm" onClick={() => { navigator.clipboard?.writeText(`${origin}/api/v1/public/loyalty/${p.slug}`); toast(t('loy2.linkCopied')) }}><Icon name="link" />{t('loy2.copyLink')}</button>
            : <span className="small muted">{t('loy2.publishFirst')}</span>}</td>
          <td className="n">{manage && p.status !== 'published' && <button className="btn sm primary" disabled={pub.busy}
            onClick={() => pub.save({ path: `/loyalty/programs/${p.id}/publish`, method: 'POST', body: {} })}>{t('loy2.publish')}</button>}</td>
        </tr>)}
        {programs.data?.length === 0 && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>

      <Dialog open={!!form} title={t('loy2.newProgram')} onClose={() => setForm(null)} busy={save.busy}
        onSubmit={() => {
          const f = form!
          const rules = f.kind === 'points' ? { points_per_kd: Number(f.points_per_kd) || 0 } : { stamps_target: Number(f.stamps_target) || 0 }
          save.save({ path: '/loyalty/programs', method: 'POST', body: { kind: f.kind, name_ar: f.name_ar, slug: f.slug, rules } })
        }}>
        {form && <>
          <label>{t('loy2.kind')}<select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as Form['kind'] })}>
            <option value="points">{t('loy2.k.points')}</option><option value="stamp">{t('loy2.k.stamp')}</option></select></label>
          <label>{t('loy2.name')}<input className="input" value={form.name_ar} onChange={(e) => setForm({ ...form, name_ar: e.target.value })} /></label>
          <label>{t('loy2.slug')}<input className="input" value={form.slug} dir="ltr"
            onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '-') })} /></label>
          {form.kind === 'points'
            ? <label>{t('loy2.pointsPerKd')}<input className="input" type="number" min="0" value={form.points_per_kd} onChange={(e) => setForm({ ...form, points_per_kd: e.target.value })} /></label>
            : <label>{t('loy2.stampsTarget')}<input className="input" type="number" min="1" value={form.stamps_target} onChange={(e) => setForm({ ...form, stamps_target: e.target.value })} /></label>}
          <ErrorText error={save.error} />
        </>}
      </Dialog>
    </>
  )
}
