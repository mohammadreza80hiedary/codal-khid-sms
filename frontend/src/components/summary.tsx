import { createContext, useContext, type ReactNode } from 'react'

import { useQuery } from '../lib/api'
import type { Summary } from '../lib/types'

interface SummaryValue {
  summary?: Summary
  reload: () => void
}

const SummaryContext = createContext<SummaryValue>({ reload: () => {} })
export const useSummary = () => useContext(SummaryContext)

/** Dashboard figures, shared by the menu badge, the test-mode notice and the dashboard itself. */
export function SummaryProvider({ children }: { children: ReactNode }) {
  const { data, reload } = useQuery<Summary>('/dashboard/summary', undefined, 20_000)
  return <SummaryContext.Provider value={{ summary: data, reload }}>{children}</SummaryContext.Provider>
}
