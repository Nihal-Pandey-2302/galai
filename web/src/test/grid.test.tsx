// Value to the grid (P13) on the cluster view: the card formats views.cluster.grid and adds no number of its own.
import { cleanup, render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../shell/api/mock'
import { makeFmt } from '../shell/fmt'
import { I18nProvider, loadLang, translate, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import type { GridValue } from '../views/auditor/lib'
import { GridValueCard } from '../views/cluster/GridValue'

// shaped like galai.grid.cluster_value(); the values are made up so the test checks formatting, not the model
const G: GridValue = {
  headline_set: 'allowed',
  rs_cr_yr_by_price_set: { mcp: { low: 6.24, high: 30.5 }, allowed: { low: 1.24, high: 7.5 } },
  evening_mwh_yr: { low: 18000, high: 70000, start_h: 17, end_h: 24 },
  reserve_window_mw: { low: 15.5, high: 133.5, start_h: 18.5, end_h: 20.25, usual_low: 35.5, usual_high: 165.5,
    share_of_usual_pct: { low: 44, high: 81 }, capacity_bound: null, capacity: 'none sourced' },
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
  basis_check: {
    kolhapur_medium: { name: 'Kolhapur medium, 2 x 1 t', typical_rs_t_saving: 456, disturbed_rs_t_saving: 399, ratio: 0.875 },
    kolhapur_small: { name: 'Kolhapur small', typical_rs_t_saving: 607, disturbed_rs_t_saving: 415, ratio: 0.684 },
  },
}

async function show(lang: Lang = 'en', g: GridValue = G) {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={mockApi()}><GridValueCard g={g} /></SessionProvider></I18nProvider>)
}

describe('value to the grid', () => {
  it('leads with the conservative price set, shows exchange prices beside it, never one merged range', async () => {
    await show()
    expect(await screen.findByText('Value to the grid')).toBeTruthy()
    // each tile is a range bar: its label, both ends printed under it, and the two read aloud as its name
    const keys = [...document.querySelectorAll('.cl-tile .k-tile-label')].map((e) => e.textContent)
    expect(keys[0]).toBe('Worth at the margin per year, at the rates MERC allowed')
    expect(keys[1]).toBe('At exchange prices, per year')
    const ends = [...document.querySelectorAll('.cl-tile .k-range-ends')].map((e) => [...e.querySelectorAll('span:not(.k-range-zero)')].map((s) => s.textContent))
    expect(ends.slice(0, 2)).toEqual([['Rs 1.2 cr', 'Rs 7.5 cr'], ['Rs 6.2 cr', 'Rs 30.5 cr']])
    // the scale starts at zero and the ranges start further right: the track says so at its left end
    expect(document.querySelector('.cl-tile .k-range-zero')?.textContent).toBe('0')
    expect(screen.getByRole('img', { name: 'Worth at the margin per year, at the rates MERC allowed: Rs 1.2 cr to Rs 7.5 cr' })).toBeTruthy()
    expect(screen.getByRole('img', { name: 'At exchange prices, per year: Rs 6.2 cr to Rs 30.5 cr' })).toBeTruthy()
    expect(screen.queryByText('Rs 1.2 cr to Rs 30.5 cr')).toBeNull()
    expect(screen.queryByRole('img', { name: /Rs 1\.2 cr to Rs 30\.5 cr/ })).toBeNull()
    expect(screen.getByRole('img', { name: 'Energy moved out of 17:00 to 24:00 per year: 18,000 MWh to 70,000 MWh' })).toBeTruthy()
    expect(screen.getByRole('img', { name: 'Load moved out of 18:30 to 20:15: 15.5 MW to 133.5 MW' })).toBeTruthy()
    expect(screen.getByText(/^That is 44% to 81% of what the usual day draws in those hours \(35\.5 MW to 165\.5 MW/).textContent)
      .toContain('No sourced figure for the cluster\'s connected load caps it')
    expect(screen.getByText(/^A typical working day/).textContent).toContain('Kolhapur medium unit 88%, Kolhapur small unit 68%')   // the unit names through the locales, as on every screen
  })

  it('prices each band per set and says which hours a set does not price', async () => {
    await show()
    const rows = within(await screen.findByRole('table')).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.firstChild!.textContent)).toEqual(['00:00 to 06:00', '06:00 to 09:00', '09:00 to 17:00', '17:00 to 24:00', 'Value per year'])
    expect(rows[1].textContent).toContain('not published')
    expect(rows[1].textContent).toContain('4.50')
    expect(rows[4].textContent).toContain('Rs 6.2 cr to Rs 30.5 cr')
  })

  it('prints a negative end with the shared sign rule: a true minus before Rs', async () => {
    // an unpriced hour swept to its set's highest price can turn the low end negative
    await show('en', { ...G, rs_cr_yr_by_price_set: { ...G.rs_cr_yr_by_price_set, mcp: { low: -0.54, high: 30.5 } } })
    const ends = [...document.querySelectorAll('.cl-tile .k-range-ends')].map((e) => [...e.querySelectorAll('span:not(.k-range-zero)')].map((s) => s.textContent))
    expect(ends[1]).toEqual(['−Rs 0.5 cr', 'Rs 30.5 cr'])
    expect(document.querySelectorAll('.cl-tile')[1].querySelector('.k-range-zero')).toBeNull()   // its scale starts at its low end
    expect(screen.getByRole('img', { name: 'At exchange prices, per year: −Rs 0.5 cr to Rs 30.5 cr' })).toBeTruthy()
  })

  it('says what it is not, with the state peak from the data and each source, in Hindi too', async () => {
    await show()
    // the list folds under its own title
    const not = (await screen.findByText('What this is not')).closest('details')!
    const items = within(not).getAllByRole('listitem').map((li) => li.textContent!)
    expect(items).toHaveLength(4)
    expect(items[0]).toContain('30,307 MW at 15:45 on 2025-04-24')
    expect(items[0]).toContain('src-state_peak')
    // CO2 by time of day: pointed at the hourly sensitivity, the claim kept on the flat factor
    expect(items[3]).toContain('only as a sensitivity')
    expect(items[3]).toContain('METHODOLOGY section 10')
    expect(items[3]).toContain("CEA's yearly grid average")
    document.body.innerHTML = ''
    await show('hi')
    expect(await screen.findByText('ग्रिड के लिए मूल्य')).toBeTruthy()
    expect(within((await screen.findByText(translate('hi', 'cluster.grid.notTitle'))).closest('details')!).getAllByRole('listitem')[0].textContent).toContain('30,307 MW')
  })

  it('words CO2 by time of day as a sensitivity in Hindi and Marathi, never as a claim', async () => {
    for (const lang of ['hi', 'mr'] as Lang[]) {
      await loadLang(lang)
      const s = translate(lang, 'cluster.grid.not.co2_by_time')
      expect(s).toContain('METHODOLOGY')
      expect(s).toContain('CEA')
      expect(s).toContain('संवेदनशीलता')
      expect(s).not.toMatch(/[\u093C\u0901—]/)            // no nukta, chandrabindu or em dash
    }
  })

  for (const lang of ['en', 'hi', 'mr'] as Lang[]) {
    it(`words each price set's label from its code and figures, keeping the source (${lang})`, async () => {
      const coded: GridValue = { ...G, price_sets: {
        mcp: { ...G.price_sets.mcp, code: 'exchange_mcp_by_time', params: { from_fy: 'FY2023-24', to: 'Feb 2025' } },
        allowed: { ...G.price_sets.allowed, code: 'merc_allowed_short_term', params: { peak_rs_kwh: 5.5, other_rs_kwh: 4.5 } },
      } }
      await show(lang, coded)
      const fmt = makeFmt(lang)
      const t = (k: string, v?: Record<string, string | number>) => translate(lang, k, v)
      const mcp = `${t('cluster.grid.set.mcp')}: ${t('cluster.grid.setLabel.exchange_mcp_by_time', { from_fy: 'FY2023-24', to: 'Feb 2025' })} (MERC_M p.563)`
      const allowed = `${t('cluster.grid.set.allowed')}: ${t('cluster.grid.setLabel.merc_allowed_short_term', { peak: fmt.rs(5.5, 2), other: fmt.rs(4.5, 2) })} (MERC_M p.398)`
      expect(await screen.findByText(mcp)).toBeTruthy()
      expect(screen.getByText(allowed)).toBeTruthy()
      expect(allowed).toContain('Rs 5.50')
      expect(document.body.textContent).not.toContain('exchange price (')     // the English label is replaced, not repeated
    })
  }

  it('falls back to the English label when a set has no known code', async () => {
    await show()
    expect(await screen.findByText(`${translate('en', 'cluster.grid.set.mcp')}: exchange price (MERC_M p.563)`)).toBeTruthy()
  })
})

describe('value to the grid, when the low unit adds load in the reserve window', () => {
  // views.cluster.grid on the energy-guarded data: the low end of the window's MW is below zero
  const neg: GridValue = { ...G, reserve_window_mw: { ...G.reserve_window_mw, low: -7.44, high: 116.67,
    share_of_usual_pct: { low: -20.98, high: 70.66 } } }

  it('says more or less than the usual day, with no negative number', async () => {
    await show('en', neg)
    expect(await screen.findByText('Value to the grid')).toBeTruthy()
    const keys = [...document.querySelectorAll('.cl-tile .k-tile-label')].map((e) => e.textContent)
    expect(keys).toContain('Load in 18:30 to 20:15 against the usual day')
    expect(keys).not.toContain('Load moved out of 18:30 to 20:15')
    const ends = [...document.querySelectorAll('.cl-tile .k-range-ends')].map((e) => [...e.querySelectorAll('span:not(.k-range-zero)')].map((x) => x.textContent))
    expect(ends.at(-1)).toEqual(['7.4 MW more', '116.7 MW less'])
    expect(screen.getByRole('img', { name: 'Load in 18:30 to 20:15 against the usual day: from 7.4 MW more to 116.7 MW less than the usual day draws then' })).toBeTruthy()
    expect(screen.getByText(/^From 21% more to 71% less than the usual day draws in those hours \(35\.5 MW to 165\.5 MW/)).toBeTruthy()
    // every figure the reserve tile and its note print, as above: none with a minus sign
    expect([...document.querySelectorAll('.cl-tile .k-range-ends span, .cl-notes li')].some((e) => /[-\u2212]\s?\d+(\.\d+)?\s?(MW|%)/.test(e.textContent ?? ''))).toBe(false)
  })

  it('in Hindi and Marathi too', async () => {
    await show('hi', neg)
    expect(await screen.findByRole('img', { name: /सामान्य दिन से 7\.4 MW ज्यादा से 116\.7 MW कम तक/ })).toBeTruthy()
    cleanup()
    await show('mr', neg)
    expect(await screen.findByRole('img', { name: /नेहमीच्या दिवसापेक्षा 7\.4 MW जास्त ते 116\.7 MW कमी/ })).toBeTruthy()
  })
})
