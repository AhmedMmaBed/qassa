/** The drawer this device works at, when the branch has several (feature `registers`). Remembered on the device, per branch. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, setRegister } from './api/client'
import { useBranch } from './branch'
import { useFeatures } from './features'
import { useAuth } from './auth'

export type Register = { id: number; branch: number; name: string; is_active: boolean; open: boolean }
const KEY = (branch: number) => `qassa.register.${branch}`
const saved = (branch?: number) => { try { return branch ? Number(localStorage.getItem(KEY(branch))) || null : null } catch { return null } }

/** Called while the app draws, so the header is right before any screen below asks the server. */
export function useRegister() {
  const { branch, company } = useBranch()
  const { can } = useAuth()
  const { has } = useFeatures(branch?.id)
  const on = !company && !!branch && has('registers') && can('pos.sell')
  const list = useQuery({ queryKey: ['registers', branch?.id], enabled: on, queryFn: () => api<Register[]>(`/pos/registers?branch_id=${branch!.id}`) })
  const rows = (list.data ?? []).filter((r) => r.is_active)
  const pick = saved(branch?.id)
  const id = on && pick && (!list.data || rows.some((r) => r.id === pick)) ? pick : null
  setRegister(id)
  return { on, rows, all: list.data ?? [], id, name: rows.find((r) => r.id === id)?.name ?? '' }
}

export function RegisterPicker() {
  const { t } = useTranslation()
  const { branch } = useBranch()
  const reg = useRegister()
  const qc = useQueryClient()
  const [, redraw] = useState(0)
  if (!reg.on || reg.rows.length === 0) return null
  return <select className="input" style={{ width: 'auto' }} aria-label={t('till.register')} value={reg.id ?? ''} onChange={(e) => {
    try { localStorage.setItem(KEY(branch!.id), e.target.value) } catch { /* private mode */ }
    redraw((n) => n + 1); qc.invalidateQueries({ queryKey: ['registers'] }); qc.invalidateQueries({ queryKey: ['session'] }) }}>
    <option value="">{t('till.pickRegister')}</option>{reg.rows.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
}
