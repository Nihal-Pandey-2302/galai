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

/** Printing opens every box on the page: on beforeprint each closed <details> inside <main> opens, and on
 *  afterprint those it opened close again (boxes the reader had opened stay open). Installed once by App. */
export function useOpenAllForPrint() {
  useEffect(() => {
    let opened: HTMLDetailsElement[] = []
    const before = () => {
      // every closed box, nested ones included (they are in the document whether or not their parent is open)
      opened = [...document.querySelectorAll<HTMLDetailsElement>('main details:not([open])')]
      opened.forEach((d) => { d.open = true })
    }
    // screens may keep their own print handlers (they restore what they saw at beforeprint): record the closed
    // boxes before any of them runs (capture), and close them again after all of them have run (next task)
    const after = () => { const list = opened; opened = []; setTimeout(() => { list.forEach((d) => { d.open = false }) }, 0) }
    window.addEventListener('beforeprint', before, { capture: true })
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before, { capture: true }); window.removeEventListener('afterprint', after) }
  }, [])
}
