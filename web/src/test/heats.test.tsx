// The workbench's measured heats (P10) and the owner's line, on a record made by
// galai.demo_data.heats_file for the Kolhapur medium unit (synthetic; no lids fitted).
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/auditor/heats-kolhapur_medium.json'
import type { Api } from '../shell/api/client'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { MeasuredHeats, OwnerHeatsLine } from '../views/auditor/Heats'

const noLids = { A: false, B: false }
function api(): Api {
  const a = mockApi()
  a.units.heats = async () => fixture as never
  return a
}
async function show(node: React.ReactNode, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={api()}>{node}</SessionProvider></I18nProvider>)
}

describe('measured heats', () => {
  it('shows the month against what the furnaces should use, causes largest first', async () => {
    await show(<MeasuredHeats unit="1" lids={noLids} />)
    expect(await screen.findByText('This month so far (2026-11, 150 heats)')).toBeTruthy()
    expect(screen.getByText('675')).toBeTruthy()
    expect(screen.getByText('should be 602')).toBeTruthy()
    const causes = screen.getAllByRole('list')[0]
    const names = within(causes).getAllByRole('listitem').map((li) => li.firstChild!.textContent)
    expect(names[0]).toBe('Furnace top open while melting (no lid fitted)')    // no lid on either furnace
    expect(names.at(-1)).toBe('Not explained by any cause')
  })

  it('lists the day\'s heats with the flagged ones marked, each opening to its causes', async () => {
    await show(<MeasuredHeats unit="1" lids={noLids} />)
    expect(await screen.findByText('2026-11-12: 15 heats, 11 flagged')).toBeTruthy()
    expect(screen.getAllByText('flagged').length).toBe(11)
    await userEvent.setup().click(screen.getByText('H1 · furnace A · 07:15 to 08:22'))
    expect(screen.getByText('Minutes: lining re-heat 15, melting 55, holding 12')).toBeTruthy()
  })

  it('says where the thresholds come from, ASSUMPTION included', async () => {
    await show(<MeasuredHeats unit="1" lids={noLids} />)
    await userEvent.setup().click(await screen.findByText('How these are worked out'))
    expect(screen.getByText(/When a heat is flagged: .*ASSUMPTION/)).toBeTruthy()
  })

  it('gives the owner one line, in Hindi too', async () => {
    await show(<OwnerHeatsLine unit="1" lids={noLids} />)
    expect((await screen.findByText(/This month your furnaces used 675 kWh per tonne melted/)).textContent)
      .toContain('The biggest avoidable part: Furnace top open while melting (no lid fitted), 49.6 kWh per tonne.')
    document.body.innerHTML = ''
    await show(<OwnerHeatsLine unit="1" lids={noLids} />, 'hi')
    expect((await screen.findByText(/इस महीने आपकी फर्नेसों ने प्रति टन पिघली धातु 675 kWh लिए/)).textContent).toContain('49.6')
  })
})

describe('no measured heats', () => {
  it('says so, without an error, when the API answers no_heat_data', async () => {
    await loadLang('en')
    const a = mockApi()
    a.units.heats = async () => ({ status: 'no_heat_data', reason: 'nothing stored', heats: [], heats_day: null, month_summary: null,
      trend: null, thresholds: null, fitted_on: null, coefficients: null, sources: {} }) as never
    render(<I18nProvider lang="en"><SessionProvider api={a}><MeasuredHeats unit="9" lids={{}} /><OwnerHeatsLine unit="9" lids={{}} /></SessionProvider></I18nProvider>)
    expect(await screen.findByText(/No measured heats for this unit yet/)).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByText(/This month your furnaces used/)).toBeNull()
  })
})
