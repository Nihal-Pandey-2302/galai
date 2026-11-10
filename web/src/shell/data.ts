// Loading state for one request, and the current unit.
import { useCallback, useEffect, useState } from 'react'
import type { Unit } from './api/types'
import { useApi } from './session'

export interface Loadable<T> { data: T | null; loading: boolean; error: Error | null; reload: () => void }

/** Run `fn` on mount and whenever `deps` change. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]): Loadable<T> {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: Error | null }>({ data: null, loading: true, error: null })
  const [tick, setTick] = useState(0)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps)
  useEffect(() => {
    let live = true
    setState((s) => ({ ...s, loading: true, error: null }))
    run().then(
      (data) => live && setState({ data, loading: false, error: null }),
      (error: Error) => live && setState({ data: null, loading: false, error }),
    )
    return () => { live = false }
  }, [run, tick])
  return { ...state, reload: () => setTick((t) => t + 1) }
}

export function useUnit(id: string | number | undefined): Loadable<Unit> {
  const api = useApi()
  return useLoad(() => (id === undefined ? Promise.reject(new Error('no unit')) : api.units.get(id)), [api, id])
}
