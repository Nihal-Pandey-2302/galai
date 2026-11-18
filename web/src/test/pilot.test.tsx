// The simulated pilot (P17): the page and the owner's line. The fixture is
// pilot_api.summary() of the made-up pilot file in sim/tests/test_pilot_api.py (one
// unit; shape only, not results), so the figures here test formatting, not the model.
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/pilot/pilot.json'
import type { Api } from '../shell/api/client'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { OwnerPilotLine, PilotView } from '../views/pilot/Pilot'

// jsdom has no ResizeObserver; the interval chart only needs one to exist
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never

const props = { params: {}, query: new URLSearchParams(), navigate: () => {} }
function api(pilot: unknown = fixture): Api {
  const a = mockApi()
  a.pilot = async () => pilot as never
  a.fleet = async () => ({ units: { kolhapur_medium: { name: 'Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic)' } } })
  return a
}
async function show(node: React.ReactNode, a: Api = api(), lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={a}>{node}</SessionProvider></I18nProvider>)
}

describe('simulated pilot', () => {
  it('leads with the headline chosen before the run, with its interval and whether it clears zero', async () => {
    await show(<PilotView {...props} />)
    expect(await screen.findByRole('heading', { name: 'Rs per tonne, Plus prompts, 60% followed: change with its 95% interval' })).toBeTruthy()
    // each unit's fold is headed by its headline row
    const li = screen.getByText('Kolhapur medium unit', { selector: '.pl-unit-name' }).closest('summary')!
    expect(li.textContent).toContain('−4.0%')
    expect(li.textContent).toContain('95% interval −5.5% to −2.5%')
    expect(li.textContent).toContain('clear of zero')
    expect(screen.getByText('Which result is the headline was fixed before the pilot ran: Rs per tonne, Plus prompts, 60% followed.')).toBeTruthy()
  })

  it('shows every follow-through level and metric for the unit, the planning-only row included', async () => {
    await show(<PilotView {...props} />)
    const table = await screen.findByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.firstChild!.textContent)).toEqual([
      'Plan and re-plans, no prompts', 'Plus prompts, 40% followed', 'Plus prompts, 60% followed', 'Plus prompts, 80% followed'])
    expect(rows[0].textContent).toContain('−2.0%')
    expect(rows[0].textContent).toContain('−3.0% to +0.5%')      // Level 0's interval holds zero
    expect(rows[0].textContent).toContain('+0.9%')               // good tonnes a day, up
    expect(screen.getByText('Plus prompts, 60% followed: Rs 9,000/t as usual, Rs 8,640/t with Galai.')).toBeTruthy()
    expect(screen.getByText('Prompts this unit got: Metal held waiting.')).toBeTruthy()
  })

  it('says the pilot has not run yet, without an error', async () => {
    await show(<PilotView {...props} />, api({ status: 'not_computed', synthetic: true, units: {} }))
    expect(await screen.findByText(/The simulated pilot has not been run yet/)).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('shows a dash, never a derived number, for a field the pilot file lacks', async () => {
    const f = structuredClone(fixture) as typeof fixture
    f.units.kolhapur_medium.results['0.6'].rs_t.before = null as never
    await show(<PilotView {...props} />, api(f))
    expect(await screen.findByText('Plus prompts, 60% followed: - as usual, Rs 8,640/t with Galai.')).toBeTruthy()
  })

  it('gives the owner one line for a fleet unit, in Marathi too, and nothing for other units', async () => {
    await show(<OwnerPilotLine fleetKey="kolhapur_medium" onOpen={() => {}} />)
    expect((await screen.findByText(/In a simulated pilot on this unit/)).textContent)
      .toContain('(Plus prompts, 60% followed), Rs per tonne changed −4.0% (95% interval −5.5% to −2.5%).')
    document.body.innerHTML = ''
    await show(<OwnerPilotLine fleetKey="kolhapur_medium" onOpen={() => {}} />, api(), 'mr')
    expect((await screen.findByText(/या युनिटवरील सिम्युलेटेड पायलटमध्ये/)).textContent).toContain('−4.0%')
    document.body.innerHTML = ''
    await show(<><OwnerPilotLine fleetKey={null} onOpen={() => {}} /><p>end</p></>)
    await screen.findByText('end')
    expect(screen.queryByText(/simulated pilot/)).toBeNull()
  })
})
