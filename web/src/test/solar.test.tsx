// On-site solar (P7) on the workbench and the owner card, read from the committed
// results.json `solar` section (the model foundry on each tariff).
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { OwnerSolarLine, SolarCard, recommended } from '../views/auditor/Solar'
import { makeFmt } from '../shell/fmt'
import results from '../data/results.json'

const MSEDCL = 'msedcl/ht-ia/2026-04-01'
const GERC = 'gerc/htp-i/2026-04-01'
async function show(node: React.ReactNode, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={mockApi()}>{node}</SessionProvider></I18nProvider>)
}

describe('solar on the roof', () => {
  it('names the best size that fits the roof and both MSEDCL arrangements', async () => {
    await show(<SolarCard tariffId={MSEDCL} />)
    expect(await screen.findByText(/^Best size that fits the roof \(highest net value\): 288 kWp\./)).toBeTruthy()
    expect(screen.getByText(/Payback 4\.0 years\./)).toBeTruthy()
    const tables = screen.getAllByRole('table')
    expect(tables.length).toBe(2)                                   // behind the meter; net metering
    const rows = within(tables[0]).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.firstChild!.textContent!.match(/^[\d,]+/)![0])).toEqual(['100', '250', '288', '500', '750', '1,000', '1,500'])
    expect(rows[2].className).toBe('r9-rec')
    expect(rows[3].textContent).toContain('larger than the roof')
  })

  it('shows zero export only for a tariff whose net metering is not modelled', async () => {
    await show(<SolarCard tariffId={GERC} />)
    await screen.findByText(/Best size that fits the roof/)
    expect(screen.getAllByRole('table').length).toBe(1)
    expect(screen.queryByText('Net metering (export credited by ToD zone)')).toBeNull()
  })

  it('gives the owner one line, grid kWh per tonne without and with panels, in Hindi too', async () => {
    // the figures as results.json has them (regenerated with the model), formatted as the line formats them
    const block = (results as unknown as { solar: { msedcl: Parameters<typeof recommended>[0] } }).solar.msedcl
    const rec = recommended(block, 'btm_zero_export')!
    const fmt = makeFmt('en')
    const before = fmt.num(block.base.galai.grid_kwh_t!), after = fmt.num(rec.pv_aware.grid_kwh_t!)
    await show(<OwnerSolarLine tariffId={MSEDCL} />)
    const line = (await screen.findByText(/^Solar: a model foundry on your tariff with 288 kWp/)).textContent!
    expect(line).toContain(`Grid power per tonne on Galai's plan: ${before} kWh without panels, ${after} kWh with them.`)
    // Galai's saving with panels, and the part of it that is melting into the sun: never "more" on top of the panels
    const a = rec.attribution_lakh
    expect(line).toContain(`with them, Galai's plan saves ${fmt.lakh(a.galai_increment)} a year (${a.galai_melts_into_sun < 0 ? `−${fmt.lakh(-a.galai_melts_into_sun)}` : fmt.lakh(a.galai_melts_into_sun)} of it from melting while the sun is up`)
    // with the panels the plan comes out the same as without them, so the line says why the sun's part is nil
    expect(Math.abs(rec.pv_aware.annual_rs - rec.pv_blind.annual_rs)).toBeLessThan(1)
    expect(line).toContain('up: Galai already melts in this tariff\'s cheapest hours, which are the sunny ones, so the panels do not change its plan).')
    expect(line).not.toMatch(/more by planning/)
    document.body.innerHTML = ''
    await show(<OwnerSolarLine tariffId={MSEDCL} />, 'hi')
    expect((await screen.findByText(/^सोलर: आपके टैरिफ पर एक मॉडल फाउंड्री/)).textContent).toContain(makeFmt('hi').num(rec.pv_aware.grid_kwh_t!))
  })

  it('shows nothing for a tariff the solar runs do not cover', async () => {
    await show(<><OwnerSolarLine tariffId="nowhere/x/2026" /><SolarCard tariffId="nowhere/x/2026" /><p>end</p></>)
    await screen.findByText('end')
    expect(screen.queryByText(/Solar/)).toBeNull()
  })
})
