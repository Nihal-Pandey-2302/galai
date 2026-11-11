// An open-access bill (the public MSEDCL HT-IA bill of Nov 2024, sim/tests/fixtures/bills):
// the supply part matches to the paisa, and part B says line by line what the engine
// rebuilt, what it took as printed and what it could not rebuild. The fixture is
// galai.bill.reconcile() of that bill's text.
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/shell/reconcile-msedcl-2024-11-open-access.json'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { ReconcileCheck, type Reconcile } from '../views/shell/bills/Reconcile'

const r = fixture as Reconcile
async function show(lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><ReconcileCheck reconcile={r} /></I18nProvider>)
}

describe('open-access bill check', () => {
  it('claims the paisa for the supply charges only', async () => {
    await show()
    expect(screen.getByRole('status').textContent).toBe('The supply charges match their printed total to the paisa: Rs 9,46,766.08')
  })

  it('sums part B by what was rebuilt, taken as printed and not rebuilt', async () => {
    await show()
    const part = screen.getByRole('region', { name: 'Open-access charges (part B of this bill)' })
    expect(within(part).getByText(/^Printed total/).textContent).toBe(
      'Printed total Rs 2,51,589.84. Rebuilt from sourced rates: Rs 77,172.00. Rate taken from this bill: Rs 74,035.20. Not rebuilt: Rs 1,00,382.64.')
    const rows = within(part).getAllByRole('row').slice(1)
    expect(rows.map((x) => x.textContent)).toEqual([
      'Wheeling charge on open-access energy rebuiltRs 46,272.00Rs 46,272.00',
      'Operating charge (per permission) rebuiltRs 30,900.00Rs 30,900.00',
      'Transmission charge rate as printedRs 74,035.20Rs 74,035.20',
      'Electricity duty on open-access energy not rebuiltRs 1,00,382.64-',
    ])
  })

  it('tags the TCS line as carried over, not checked', async () => {
    await show()
    const row = screen.getAllByRole('row').find((x) => x.textContent?.startsWith('Tax collected at source'))!
    expect(row.textContent).toContain('carried over as printed, not rebuilt')
    expect(row.textContent).not.toContain('difference')
  })

  it('in Marathi too', async () => {
    await show('mr')
    expect(screen.getByRole('region', { name: 'ओपन ॲक्सेस शुल्क (या बिलाचा भाग B)' })).toBeTruthy()
    expect(screen.getByText(/^छापील एकूण Rs 2,51,589.84\./)).toBeTruthy()
  })
})
