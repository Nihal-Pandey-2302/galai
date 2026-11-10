// The public MSEDCL bill (Dec 2025) rebuilt by the bill engine, as the API's
// reconcile returns it (fixture made with galai.bill.reconcile).
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/shell/reconcile-msedcl-2025-12.json'
import { I18nProvider, type Lang } from '../shell/i18n'
import { ReconcileCheck, type Reconcile } from '../views/shell/bills/Reconcile'

const ok = fixture.reconcile as Reconcile
const show = (r: Reconcile, lang: Lang = 'en') => render(<I18nProvider lang={lang}><ReconcileCheck reconcile={r} /></I18nProvider>)

describe('bill check', () => {
  it('says the bill matches to the paisa, with the printed total', () => {
    show(ok)
    expect(screen.getByRole('status').textContent).toBe('Matches the printed total to the paisa: Rs 3,54,798.96')
  })

  it('in Hindi and Marathi too', () => {
    show(ok, 'hi')
    expect(screen.getByRole('status').textContent).toBe('छपे कुल से पैसे तक मेल खाता है: Rs 3,54,798.96')
    document.body.innerHTML = ''
    show(ok, 'mr')
    expect(screen.getByRole('status').textContent).toBe('छापलेल्या एकूणशी पैशापर्यंत जुळते: Rs 3,54,798.96')
  })

  it('opens line by line, ours against printed, in bill order', async () => {
    show(ok)
    await userEvent.setup().click(screen.getByText('Line by line'))
    const rows = screen.getAllByRole('row').slice(1).map((r) => r.querySelector('th')!.textContent)
    expect(rows).toEqual(['Energy charge', 'Time of day charge', 'Demand charge', 'Wheeling charge',
      'Fuel adjustment charge (FAC)', 'Electricity duty', 'Tax on sale', 'Load factor incentive', 'Total'])
    expect(screen.getByRole('row', { name: /Electricity duty/ }).textContent).toBe('Electricity dutyRs 24,361.62printed Rs 24,361.62, difference Rs 0.00')
  })

  it('never prints a negative zero', async () => {
    show(ok)
    await userEvent.setup().click(screen.getByText('Line by line'))
    expect(document.body.textContent).not.toContain('-0.00')
  })

  it('lists any line that does not match', () => {
    const bad = structuredClone(ok)
    bad.ok = false
    bad.lines.duty = { printed: 24300, model: 24361.62, diff: 61.62 }
    show(bad)
    expect(screen.getByRole('status').textContent).toBe('Differs from the printed bill on 1 line')
    expect(screen.getByText(/Electricity duty: ours Rs 24,361.62, printed Rs 24,300.00, difference Rs 61.62/)).toBeTruthy()
  })
})
