import { useState, type ReactNode } from 'react'

/** One floating tooltip shared by a chart; marks call show/hide on hover and focus. */
export function useTip() {
  const [tip, setTip] = useState<{ x: number; y: number; body: ReactNode } | null>(null)
  const show = (e: React.MouseEvent | React.FocusEvent, body: ReactNode) => {
    const r = 'clientX' in e ? { x: e.clientX, y: e.clientY } : (() => {
      const b = (e.target as Element).getBoundingClientRect()
      return { x: b.left + b.width / 2, y: b.top }
    })()
    setTip({ x: r.x, y: r.y, body })
  }
  const hide = () => setTip(null)
  const node = tip && (
    <div className="tip" style={{ left: Math.min(tip.x + 12, window.innerWidth - 270), top: tip.y + 14 }} role="status">
      {tip.body}
    </div>
  )
  return { show, hide, node }
}
