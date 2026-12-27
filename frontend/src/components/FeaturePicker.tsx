import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { nameOf } from './ui'

export type FeatureDef = { id: number; code: string; name_ar: string; name_en: string; group: string; requires: string[]; baseline: boolean; regulated: boolean; is_active: boolean; sort: number }
type Pickable = Pick<FeatureDef, 'code' | 'name_ar' | 'name_en' | 'group' | 'requires'>

/** Everything a feature needs, itself included. */
export function withNeeds(code: string, all: Pickable[], out = new Set<string>()): Set<string> {
  if (out.has(code)) return out
  out.add(code)
  all.find((f) => f.code === code)?.requires.forEach((r) => withNeeds(r, all, out))
  return out
}

/** A feature and everything that stops working without it. */
export function withDependents(code: string, all: Pickable[]): Set<string> {
  return new Set(all.filter((f) => withNeeds(f.code, all).has(code)).map((f) => f.code))
}

/** Ticking a feature also ticks what it needs; unticking also unticks what depends on it. */
export function toggleFeature(value: string[], code: string, all: Pickable[]): string[] {
  if (value.includes(code)) { const off = withDependents(code, all); return value.filter((x) => !off.has(x)) }
  return [...new Set([...value, ...withNeeds(code, all)])]
}

export function FeatureGroups<T extends Pickable>({ features, row }: { features: T[]; row: (f: T) => ReactNode }) {
  const { t } = useTranslation()
  const groups = [...new Set(features.map((f) => f.group))]
  return <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(270px,1fr))', gap: 10, alignItems: 'start' }}>
    {groups.map((g) => <div key={g} className="card" style={{ padding: '10px 14px' }}><b className="small">{t(`feat.g.${g}`)}</b>
      {features.filter((f) => f.group === g).map(row)}</div>)}
  </div>
}

export function FeaturePicker({ features, value, onChange, locked }: { features: FeatureDef[]; value: string[]; onChange: (v: string[]) => void; locked?: (f: FeatureDef) => string | undefined }) {
  const { t, i18n } = useTranslation()
  return <FeatureGroups features={features} row={(f) => {
    const why = locked?.(f)
    return <label key={f.code} className="row" style={{ gap: 8, padding: '4px 0', opacity: why ? 0.6 : 1 }}>
      <input type="checkbox" checked={value.includes(f.code)} disabled={!!why} onChange={() => onChange(toggleFeature(value, f.code, features))} />
      <span className="small grow">{nameOf(f, i18n.language)}{f.regulated && <span className="pill warn"> {t('feat.regulated')}</span>}
        {why && <span className="cap muted"> · {why}</span>}</span></label>
  }} />
}
