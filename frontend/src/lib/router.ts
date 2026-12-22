import { useSyncExternalStore } from 'react'

/** The app has eight flat pages, so the History API is all the routing it needs. */
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((listener) => listener())
window.addEventListener('popstate', notify)

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function navigate(to: string, replace = false) {
  if (to === location.pathname + location.search) return
  history[replace ? 'replaceState' : 'pushState'](null, '', to)
  notify()
}

export function useLocation() {
  const url = useSyncExternalStore(subscribe, () => location.pathname + location.search)
  const [path, search = ''] = url.split('?')
  return { path: path.replace(/\/+$/, '') || '/', params: new URLSearchParams(search) }
}
