// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { beforeEach, expect, test, vi } from 'vitest'
import type { Me } from './api/client'
import { AuthProvider, useAuth } from './auth'

const person = (id: number, ...tenants: number[]) => ({ id, email: `${id}@x.test`, memberships: tenants.map((tenant_id) => ({ tenant_id, permissions: [] })) }) as unknown as Me

let auth: ReturnType<typeof useAuth>
const Look = () => { auth = useAuth(); return null }
const queries = new QueryClient()
const seen = () => queries.getQueryData(['customers'])
const remember = () => queries.setQueryData(['customers'], ['someone'])

beforeEach(async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  sessionStorage.clear()
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401, headers: { 'Content-Type': 'application/json' } })))
  await act(async () => { createRoot(document.createElement('div')).render(<QueryClientProvider client={queries}><AuthProvider><Look /></AuthProvider></QueryClientProvider>) })
  await act(async () => auth.setMe(person(1, 4, 5)))
  await act(async () => auth.chooseTenant(4))
  remember()
})

test('the same person in the same company keeps what the screens remember', async () => {
  await act(async () => auth.setMe(person(1, 4, 5)))
  expect(seen()).toEqual(['someone'])
})

test('signing out, another person and another company start with nothing', async () => {
  await act(async () => auth.chooseTenant(5))
  expect(seen()).toBeUndefined()
  remember()
  await act(async () => auth.setMe(person(2, 5)))
  expect(seen()).toBeUndefined()
  remember()
  await act(async () => auth.logout())
  expect(seen()).toBeUndefined()
})
