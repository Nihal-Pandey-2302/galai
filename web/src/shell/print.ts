// Printing: what opens on paper.
import { useEffect, useRef } from 'react'

/** A <details> that opens itself for printing and closes again after (what it was before). */
export function useOpenForPrint() {
  const ref = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    let was = el.open
    const before = () => { was = el.open; el.open = true }
    const after = () => { el.open = was }
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])
  return ref
}
