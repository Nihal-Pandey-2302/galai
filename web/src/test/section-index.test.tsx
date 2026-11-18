// The page index (kit SectionIndex, the workbench's rail) marks the section being read: measured on every scroll,
// fold toggle and card arrival, so a card that loads late (measured heats) and a fold that opens are counted.
import { act, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { activeSection } from '../shell/geometry'
import { I18nProvider, loadLang } from '../shell/i18n'
import { SectionIndex } from '../shell'

describe('which section the index marks', () => {
  const s = (id: string, top: number, h = 300) => ({ id, top, bottom: top + h })
  it('marks the last section whose top has passed the reading line', () => {
    expect(activeSection([s('a', -500), s('b', 100), s('c', 600)], 900)).toBe('b')   // the line is at 135 px
    expect(activeSection([s('a', 200), s('b', 600)], 900)).toBe('a')                  // before any: the first
  })
  it('skips sections not laid out, and near the foot slides the line down to reach the last ones', () => {
    const secs = [s('a', -900), s('b', 0, 0), s('c', 300), s('d', 520, 60)]
    expect(activeSection(secs, 900)).toBe('a')                // far from the foot: the line is at 135 px
    expect(activeSection(secs, 900, 225)).toBe('c')           // half way through the last half window: 337 px
    expect(activeSection(secs, 900, 0)).toBe('d')             // at the foot: 540 px
  })
})

const rects: Record<string, { top: number; h: number }> = {}
function Section({ id }: { id: string }) {
  return <section id={id} ref={(el) => { if (el) el.getBoundingClientRect = () => {
    const r = rects[id] ?? { top: 0, h: 0 }
    return { top: r.top, bottom: r.top + r.h, left: 0, right: 0, width: 0, height: r.h, x: 0, y: r.top, toJSON: () => ({}) }
  } }}>{id}</section>
}
function Page({ late = false }: { late?: boolean }) {
  const items = [{ id: 'cal', label: 'Calibration' }, { id: 'heats', label: 'Measured heats' }, { id: 'dist', label: 'Disturbed days' }]
  return <SectionIndex items={items}><Section id="cal" />{late && <Section id="heats" />}<Section id="dist" /></SectionIndex>
}
const marked = () => screen.getAllByRole('link').find((a) => a.getAttribute('aria-current') === 'location')?.textContent
const frame = () => act(async () => { await new Promise((r) => requestAnimationFrame(() => r(null))) })

describe('the index follows the page', () => {
  it('counts a card that arrives late and a fold that opens, without a reload', async () => {
    window.innerHeight = 900
    await loadLang('en')
    rects.cal = { top: -300, h: 400 }; rects.dist = { top: 100, h: 400 }
    const view = render(<I18nProvider lang="en"><Page /></I18nProvider>)
    await frame()
    expect(marked()).toBe('Disturbed days')
    // measured heats arrives between the two and is the one in view
    rects.heats = { top: 100, h: 500 }; rects.dist = { top: 600, h: 400 }
    view.rerender(<I18nProvider lang="en"><Page late /></I18nProvider>)
    window.dispatchEvent(new Event('scroll')); await frame()
    expect(marked()).toBe('Measured heats')
    // its fold closes: the next section moves up past the line
    rects.heats = { top: 60, h: 60 }; rects.dist = { top: 120, h: 400 }
    document.getElementById('heats')!.dispatchEvent(new Event('toggle')); await frame()
    expect(marked()).toBe('Disturbed days')
    // scrolled back up: calibration is the one being read
    rects.cal = { top: 50, h: 400 }; rects.heats = { top: 450, h: 60 }; rects.dist = { top: 510, h: 400 }
    window.dispatchEvent(new Event('scroll')); await frame()
    expect(marked()).toBe('Calibration')
  })
})
