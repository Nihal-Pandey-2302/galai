import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// live.test.ts runs in node (no DOM); everything else in jsdom
if (typeof window !== 'undefined') {
  window.scrollTo = () => {}
  afterEach(() => {
    cleanup()
    localStorage.clear()
    location.hash = ''
  })
}
