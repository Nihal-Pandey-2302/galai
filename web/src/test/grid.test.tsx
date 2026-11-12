// Value to the grid (P13) on the cluster view: the card formats views.cluster.grid and adds no number of its own.
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import type { GridValue } from '../views/auditor/lib'
import { GridValueCard } from '../views/cluster/GridValue'

// shaped like galai.grid.cluster_value(); the values are made up so the test checks formatting, not the model
const G: GridValue = {
  rs_cr_yr: { low: 1.24, high: 30.5 },
  rs_cr_yr_by_price_set: { mcp: { low: 6.24, high: 30.5 }, allowed: { low: 1.24, high: 7.5 } },
  evening_mwh_yr: { low: 18000, high: 70000, start_h: 17, end_h: 24 },
  reserve_window_mw: { low: 15.5, high: 133.5, start_h: 18.5, end_h: 20.25 },
  price_sets: {
    mcp: { rs_kwh: [[0, 6, 3.71], [6, 9, null], [9, 17, 2.84], [17, 24, 6.36]], label: 'exchange price', source: 'MERC_M p.563' },
    allowed: { rs_kwh: [[0, 17, 4.5], [17, 24, 5.5]], label: 'allowed rates', source: 'MERC_M p.398' },
  },
  proxy: { text: 'ASSUMPTION', source: 'MERC_M p.405', exchange_share_fy27_pct: 0.97 },
  unpriced: 'ASSUMPTION', losses: 'At the meter.',
  reserve_window: { start_h: 18.5, end_h: 20.25, source: 'MSLDC_AR' },
  state_peak: { mw: 30307, date: '2025-04-24', time: '15:45', source: 'MSLDC_AR PDF p.151' },
  co2_by_time: null,
  not_claimed: ['state_peak', 'dfpo', 'net_to_msedcl', 'co2_by_time'].map((code) => ({ code, source: `src-${code}`, text: '' })),
  basis: 'simulated', units: ['kolhapur_medium', 'kolhapur_small'], sources: {},
}

async function show(lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={mockApi()}><GridValueCard g={G} /></SessionProvider></I18nProvider>)
}

describe('value to the grid', () => {
  it('shows the value, the energy and the reserve-window load as ranges from the data', async () => {
    await show()
    expect(await screen.findByText('Value to the grid')).toBeTruthy()
    expect(screen.getByText('Rs 1.2 cr to Rs 30.5 cr')).toBeTruthy()
    expect(screen.getByText('18,000 MWh to 70,000 MWh')).toBeTruthy()
    expect(screen.getByText('Energy moved out of 17:00 to 24:00 per year')).toBeTruthy()
    expect(screen.getByText('Load moved out of 18:30 to 20:15')).toBeTruthy()
    expect(screen.getByText('15.5 MW to 133.5 MW')).toBeTruthy()
  })

  it('prices each band per set and says which hours a set does not price', async () => {
    await show()
    const rows = within(await screen.findByRole('table')).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.firstChild!.textContent)).toEqual(['00:00 to 06:00', '06:00 to 09:00', '09:00 to 17:00', '17:00 to 24:00', 'Value per year'])
    expect(rows[1].textContent).toContain('not published')
    expect(rows[1].textContent).toContain('4.50')
    expect(rows[4].textContent).toContain('Rs 6.2 cr to Rs 30.5 cr')
  })

  it('says what it is not, with the state peak from the data and each source, in Hindi too', async () => {
    await show()
    const items = (await screen.findAllByRole('listitem')).map((li) => li.textContent!)
    expect(items).toHaveLength(4)
    expect(items[0]).toContain('30,307 MW at 15:45 on 2025-04-24')
    expect(items[0]).toContain('src-state_peak')
    expect(items[3]).toContain('No CO₂ by time of day')
    document.body.innerHTML = ''
    await show('hi')
    expect(await screen.findByText('ग्रिड के लिए मूल्य')).toBeTruthy()
    expect((await screen.findAllByRole('listitem'))[0].textContent).toContain('30,307 MW')
  })
})
