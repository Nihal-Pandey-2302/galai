// The wizard end to end against a fake API: answers in, onboard()'s form out.
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { Api } from '../shell/api/client'
import { mockApi } from '../shell/api/mock'
import { I18nProvider } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { BillForm } from '../views/shell/bills/BillForm'
import { Wizard } from '../views/shell/onboarding/Wizard'

function setup(api: Api) {
  const navigate = vi.fn()
  render(
    <I18nProvider lang="en">
      <SessionProvider api={api}>
        <Wizard params={{}} query={new URLSearchParams()} navigate={navigate} />
      </SessionProvider>
    </I18nProvider>,
  )
  return { navigate, user: userEvent.setup() }
}

describe('onboarding wizard', () => {
  it('walks five steps and creates the unit from the answers', async () => {
    const api = mockApi()
    const create = vi.spyOn(api.units, 'create')
    const { user, navigate } = setup(api)

    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Give the unit a name.')).toBeTruthy()
    await user.type(screen.getByLabelText('Unit name'), 'Shree Castings')
    await user.click(screen.getByRole('button', { name: 'Next' }))

    expect(screen.getByText(/Step 2 of 5/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Next' }))           // bill: add it later

    await user.type(screen.getByLabelText('Size of each furnace'), '1')
    await user.click(screen.getAllByRole('checkbox', { name: /I don't know/ })[0])   // rated power
    await user.click(screen.getByRole('radio', { name: 'No, one at a time' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))

    await user.click(screen.getByRole('button', { name: 'Next' }))           // shifts: 07:00 to 23:00
    await user.type(screen.getByLabelText('Good castings per month'), '240')
    await user.click(screen.getByRole('button', { name: 'Next' }))

    expect(screen.getByText('Check and create')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Create the unit' }))
    await waitFor(() => expect(create).toHaveBeenCalledOnce())
    expect(create.mock.calls[0][0]).toEqual({
      unit: { name: 'Shree Castings', cluster: 'Kolhapur', tariff_id: 'msedcl/ht-ia/2026-04-01' },
      furnaces: { count: 2, capacity_t: 1, has_lid: false },
      supplies: [{ id: 'S1', kind: 'changeover' }],
      output: { good_t_month: 240 },
      shop_floor: { shifts: [['07:00', '23:00']] },
    })
    expect(await screen.findByText('Shree Castings is set up')).toBeTruthy()
    expect(screen.getByText(/No bill yet/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Open the unit' }))
    expect(navigate).toHaveBeenCalledWith(expect.stringMatching(/^\/u\/\d+$/))
  })

  it('changing the cluster picks its tariff', async () => {
    const { user } = setup(mockApi())
    await user.selectOptions(screen.getByLabelText('Cluster'), 'Rajkot')
    await waitFor(() => expect((screen.getByLabelText('Tariff') as HTMLSelectElement).value).toBe('gerc/htp-i/2026-04-01'))
  })
})

describe('bill form', () => {
  it('shows the tariff\'s zones and checks they add up to the total', async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    render(<I18nProvider lang="en"><BillForm tariffId="msedcl/ht-ia/2026-04-01" onChange={onChange} /></I18nProvider>)
    const a = await screen.findByLabelText('A kVAh')
    const fill = async (label: string, v: string) => { await user.clear(screen.getByLabelText(label)); await user.type(screen.getByLabelText(label), v) }
    await fill('Bill month', '2025-12')
    await fill('Total kWh', '20128')
    await fill('Total kVAh', '21121')
    await user.type(a, '3874')
    await fill('B kVAh', '2634')
    await fill('C kVAh', '7825')
    await fill('D kVAh', '6000')
    await fill('Billed demand', '210')
    await fill('Contract demand', '280')
    expect(screen.getByRole('alert').textContent).toMatch(/add up to 20,333 kVAh/)
    await fill('D kVAh', '6788')
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      month: '2025-12', kwh: 20128, kvah: 21121, zone_units: { A: 3874, B: 2634, C: 7825, D: 6788 },
      billing_demand_kva: 210, contract_demand_kva: 280, tariff_id: 'msedcl/ht-ia/2026-04-01',
    })))
  })
})
