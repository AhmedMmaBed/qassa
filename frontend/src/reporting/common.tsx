/** Shared by the retail reports and the insights: columns come from the server with their type and both names. */
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { when } from '../stock/common'
import { formatKWD } from '../money'

export type Col = { key: string; type: 'text' | 'name' | 'date' | 'time' | 'int' | 'qty' | 'money' | 'percent'; ar: string; en: string }
export type Value = string | number | [string, string] | null | undefined
export type Row = Record<string, Value>
export type Lang = 'ar' | 'en'

export const title = (c: { ar: string; en: string }, lang: Lang) => (lang === 'en' && c.en) || c.ar
export const isNumber = (c: Col) => ['int', 'qty', 'money', 'percent'].includes(c.type)

/** A value as a reader expects it. Money keeps its three decimals and is never turned into a float. */
export function show(c: Col, v: Value, lang: Lang, unit = false): string {
  if (v === null || v === undefined || v === '') return ''
  if (c.type === 'name') return (v as [string, string])[lang === 'en' ? 1 : 0]
  if (c.type === 'time') return when(String(v), lang)
  if (c.type === 'percent') return `${v}%`
  if (c.type === 'money') { const s = formatKWD(String(v), lang); return unit ? s : s.replace(/ \S+$/, '') }
  return String(v)
}

export function DataTable({ cols, rows, totals, sort, onSort, head }: { cols: Col[]; rows: Row[]; totals?: Row; sort?: string; onSort?: (key: string) => void; head?: ReactNode }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const sums = totals && Object.keys(totals).length > 0
  const mark = (c: Col) => (sort === c.key ? '↑' : sort === `-${c.key}` ? '↓' : '')
  const cell = (c: Col, v: Value) => <bdi>{show(c, v, lang)}</bdi>
  return <div className="tw reptab">{head}<table><thead><tr>{cols.map((c) => <th key={c.key} className={isNumber(c) ? 'n' : ''} aria-sort={mark(c) ? (mark(c) === '↑' ? 'ascending' : 'descending') : undefined}>
    {onSort ? <button type="button" className="sort" onClick={() => onSort(c.key)}>{title(c, lang)} {mark(c)}</button> : title(c, lang)}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c.key} className={isNumber(c) ? 'n num' : ['date', 'time'].includes(c.type) ? 'num' : ''}>{cell(c, r[c.key])}</td>)}</tr>)}</tbody>
    {sums && <tfoot><tr>{cols.map((c, i) => <th key={c.key} className={isNumber(c) ? 'n num' : ''}>{totals[c.key] != null ? <bdi>{show(c, totals[c.key], lang)}</bdi> : i === 0 ? t('rrep.total') : ''}</th>)}</tr></tfoot>}</table></div>
}
