/** The branch the user is working in (POS, bookings, drawer). Chosen in the sidebar, like the approved design. */
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useOrg } from './pages/Org'
import type { Branch } from './api/client'

type Scope = { branch: Branch | null; branches: Branch[]; setBranchId: (id: number) => void; company: boolean; setCompany: (on: boolean) => void }
const Ctx = createContext<Scope>({ branch: null, branches: [], setBranchId: () => undefined, company: false, setCompany: () => undefined })
const KEY = 'qassa.branch'
const SCOPE = 'qassa.scope'

/** `canCompany`: members over all branches start in company view (the reference's "🏢 كل الفروع"); others always work in a branch. */
/** `mainFirst`: before a branch is chosen, the one opened first (the main one) and not the first by code, where B2 comes before MAIN. */
export function BranchProvider({ children, canCompany = false, mainFirst = false }: { children: ReactNode; canCompany?: boolean; mainFirst?: boolean }) {
  const org = useOrg()
  const branches = (org.data?.branches ?? []).filter((b) => b.is_active)
  const [id, setId] = useState<number | null>(() => { try { return Number(sessionStorage.getItem(KEY)) || null } catch { return null } })
  const branch = branches.find((b) => b.id === id) ?? (mainFirst ? [...branches].sort((a, b) => a.id - b.id)[0] : branches[0]) ?? null
  useEffect(() => { if (branch) try { sessionStorage.setItem(KEY, String(branch.id)) } catch { /* private mode */ } }, [branch])
  const [co, setCo] = useState<boolean>(() => { try { return sessionStorage.getItem(SCOPE) !== 'branch' } catch { return true } })
  const company = canCompany && co
  const setCompany = (on: boolean) => { setCo(on); try { sessionStorage.setItem(SCOPE, on ? 'company' : 'branch') } catch { /* private mode */ } }
  return <Ctx.Provider value={{ branch, branches, setBranchId: setId, company, setCompany }}>{children}</Ctx.Provider>
}

export const useBranch = () => useContext(Ctx)

/** A page kept open behind another goes on seeing the branch it was left with; it catches up when it is looked at again. */
export function KeepBranch({ live, children }: { live: boolean; children: ReactNode }) {
  const now = useContext(Ctx)
  const [kept, setKept] = useState(now)
  if (live && kept !== now) setKept(now)
  return <Ctx.Provider value={live ? now : kept}>{children}</Ctx.Provider>
}
