import { useEffect, useRef } from 'react'

/** A <details> that opens itself for printing and goes back to how it was afterwards, as the kit's
 *  "How we know" does: closed on screen, open on paper. Returns the ref to put on the element. */
export function usePrintOpen<E extends HTMLDetailsElement>() {
  const ref = useRef<E>(null)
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
