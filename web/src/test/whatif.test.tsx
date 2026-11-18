// The auditor's what-if runs on the model foundry, whichever unit it is opened from: the page and both tiles say so.
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { WhatIfView } from '../views/auditor/WhatIf'

// the sweep chart sizes itself with ResizeObserver, which jsdom does not have
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver

describe('what if, opened from a unit', () => {
  it('labels the runs as the model foundry, not the unit it was opened from', async () => {
    const api = mockApi()
    const small = (await api.units.list()).find((u) => u.fleet_key === 'kolhapur_small')!
    await loadLang('en')
    render(<I18nProvider lang="en"><SessionProvider api={api}>
      <WhatIfView params={{ unit: String(small.id) }} query={new URLSearchParams()} navigate={() => {}} />
    </SessionProvider></I18nProvider>)
    expect(await screen.findByText(`Back to ${small.name.replace(/ \(synthetic\)$/, "")}`)).toBeTruthy()   // the synthetic badge carries it
    expect(screen.getByText(/^Not this unit’s own figures: these runs are on the model foundry/)).toBeTruthy()
    expect(screen.getByText('Model foundry: Galai plan, existing shifts')).toBeTruthy()
    expect(screen.getByText(/^Model foundry: naive rule/)).toBeTruthy()
  })
})

describe('what moves the answer', () => {
  it('says plainly when the model got no day that keeps every rule, next to the case name', async () => {
    const api = mockApi()
    const unit = (await api.units.list()).find((u) => u.fleet_key === 'kolhapur_medium')!
    await loadLang('en')
    render(<I18nProvider lang="en"><SessionProvider api={api}>
      <WhatIfView params={{ unit: String(unit.id) }} query={new URLSearchParams()} navigate={() => {}} />
    </SessionProvider></I18nProvider>)
    const cell = await screen.findByText('no comparison: the model could not build a day that keeps every rule')
    expect(cell.tagName).toBe('TD')
    expect(cell.getAttribute('colspan')).toBe('5')
    expect(cell.className).toBe('r9-infeasible')                                  // not the right-aligned figure column
    expect(cell.previousElementSibling?.textContent).toBe('Mould wait 15 min')
  })
})
