import { fromFils, safeFils } from '../money'

type Sold = { kind: string; qty: number | string; line_total: string; returned: string; serials?: unknown[] }

/** The goods a returned amount stands for: the whole line, or a whole number of its pieces. '' when it stands for neither
 *  (money back for part of a piece, a weighed part): then the employee says how much came back. */
export function goodsOf(line: Sold, amount: string): string {
  const back = safeFils(amount), sold = safeFils(line.line_total), all = safeFils(String(line.qty))
  if (back <= 0n || sold <= 0n || all <= 0n) return ''
  const plain = (v: bigint) => fromFils(v).replace(/\.?0+$/, '')
  if (back === sold) return plain(all)
  const n = (back * all * 2n + sold * 1000n) / (sold * 2000n)               // the nearest number of pieces
  const worth = (sold * n * 2000n + all) / (all * 2n), off = worth > back ? worth - back : back - worth
  return n > 0n && n * 1000n <= all && off <= 1n ? String(n) : ''           // one fils: the last of three pieces sold for 10.000
}

/** What goes back to stock with a returned line. `typed` undefined: nobody changed it. null: still to be answered. */
export function restockOf(line: Sold, amount: string, typed: string | undefined, notBack: boolean, pieces: string[]): string | null {
  if (line.kind !== 'product' || notBack) return '0'
  if (line.serials?.length) return pieces.length ? String(pieces.length) : null
  const v = typed ?? goodsOf(line, amount)
  return safeFils(v) > 0n ? v : null
}
