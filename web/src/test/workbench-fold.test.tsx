// The redesigned workbench (W4): "What we found" ranks the measures by rupees a year with each figure written as
// its own card writes it, and a folded card carries its conclusion in its one line, with its body unchanged.
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/auditor/heats-kolhapur_medium.json'
import { mockApi } from '../shell/api/mock'
import { useI18n } from '../shell'
import { I18nProvider, loadLang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { Found } from '../views/auditor/Found'
import { MeasuredHeats } from '../views/auditor/Heats'
import type { Audit } from '../views/auditor/lib'

function FoundOf({ a }: { a: Audit }) {
  const { t, fmt } = useI18n()
  return <Found a={a} t={t} fmt={fmt} id="found" />
}

describe('workbench, what we found', () => {
  it('ranks the measures by saving a year and adds nothing up beyond the package', async () => {
    const api = mockApi()
    const unit = (await api.units.list()).find((u) => u.fleet_key === 'kolhapur_medium')!
    const a = (await api.units.audit(String(unit.id))) as unknown as Audit
    await loadLang('en')
    render(<I18nProvider lang="en"><SessionProvider api={api}><FoundOf a={a} /></SessionProvider></I18nProvider>)
    const table = await screen.findByRole('table', { name: 'What we found on this unit' })
    await within(table).findByText(/^Rooftop solar, \d+ kWp$/)
    const names = within(table).getAllByRole('rowheader').map((th) => th.firstChild?.textContent)
    // the retrofits, the APFC and the daily plan are all there, largest saving first
    expect(names).toContain('Thyristor to IGBT furnace')
    expect(names).toContain('Galai daily plan (no capital)')
    const saving = (n: string) => {
      const e = a.ecm.find((x) => x.name.includes(n))
      return e ? e.saving_lakh_yr : null
    }
    const lid = names.indexOf('Furnace lid'), igbt = names.indexOf('Thyristor to IGBT furnace')
    expect(saving('IGBT')! > saving('lid')! ? igbt < lid : lid < igbt).toBe(true)
    // the only total is the package the audit holds
    expect(screen.getByText(/All three together: Rs [\d.]+ L a year, payback/)).toBeTruthy()
    expect(screen.getByText(/^Ask to (raise|lower) contract demand|^Keep contract demand/)).toBeTruthy()
  })
})

describe('workbench, a folded card', () => {
  it('shows measured heats as its one line, a bar per heat, and the heat list in a drawer', async () => {
    const api = mockApi()
    api.units.heats = async () => fixture as never
    await loadLang('en')
    const { container } = render(<I18nProvider lang="en"><SessionProvider api={api}>
      <MeasuredHeats unit="1" lids={{ A: false, B: false }} fold={{ id: 'heats' }} />
    </SessionProvider></I18nProvider>)
    expect(await screen.findByText(/^This month your furnaces used 675 kWh per tonne melted/)).toBeTruthy()
    const card = container.querySelector('details#heats')!
    expect(card.hasAttribute('open')).toBe(false)
    const day = (fixture as { heats: unknown[] }).heats.length
    expect(container.querySelectorAll('.r9-hbars li').length).toBe(day)
  })
})
