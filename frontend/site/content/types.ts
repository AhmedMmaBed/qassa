import type { Release } from '../brand'
import type { L } from '../config'

export type Shot = 'salon-pos' | 'salon-bookings' | 'salon-commissions'
  | 'retail-pos' | 'retail-products' | 'retail-stock' | 'retail-rreports' | 'retail-transfers' | 'retail-expiry' | 'retail-purchasing' | 'retail-promotions' | 'retail-gifts' | 'retail-insights' | 'retail-company' | 'retail-reports' | 'retail-statements' | 'retail-trial' | 'retail-cash' | 'retail-loyalty' | 'retail-serials' | 'retail-warranty' | 'retail-variants' | 'retail-treasury' | 'retail-approval' | 'retail-card' | 'retail-till' | 'retail-onepress' | 'retail-shift' | 'retail-buy' | 'retail-buyback' | 'retail-help' | 'retail-tillset' | 'retail-units' | 'retail-suppliers' | 'retail-history' | 'retail-rewards'
  | 'mobile-company' | 'mobile-reports'
/** `needs`: labelled "Coming soon" until that release is on (brand.ts). */
export type Item = { t: L; d: L; needs?: Release }
type Base = { h: L; p?: L; tone?: 'soft' | 'dark'; id?: string }
export type Block = Base & (
  | { k: 'rows'; items: Item[] }                                  // heading beside a list of named facts
  | { k: 'grid'; items: Item[] }                                  // short facts, side by side
  | { k: 'steps'; items: [L, L][] }                               // a real sequence
  | { k: 'pairs'; heads: [L, L]; items: [L, L][] }                // a problem and what the system does about it
  | { k: 'shot'; shot: Shot; points?: L[]; flip?: boolean; link?: [L, string] }
  | { k: 'table'; head: L[]; rows: L[][]; note?: L }
  | { k: 'links'; to: string[] }                                  // other pages, by path
  | { k: 'tiles'; to: string[] }                                  // the main pages of a group, each with its falcon
  | { k: 'text'; paras: L[] }
  | { k: 'drawer'; alt: L; steps: { t: L; d: L; go: L; drawer: number; safe: number }[] }   // the cash drawer, step by step (assets/drawer)
  | { k: 'prices' })
export type SitePage = {
  name: L; teaser: L; title: L; desc: L; h1: L; sub: L
  shot?: Shot; tone?: 'soft' | 'dark'
  soon?: Release                 // the whole page describes something not released yet
  soonText?: L                   // what is true today, shown under the headline
  parent?: 'products' | 'solutions'
  product?: string; industry?: string   // preselected in the request form
  blocks: Block[]; faq: [L, L][]
  cta?: { h: L; p: L }
  form?: boolean                 // the request form is on the page itself
  noindex?: boolean
  legal?: boolean        // terms: no invitation to try the product under them
}
