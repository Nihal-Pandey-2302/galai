// The supervisor's demand alert (planning.md_alert): over the contract demand's headroom with no rise in
// the month's billed demand, it says what is crossed, not "Rs 0 more this month".
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { MdAlertCard } from '../views/supervisor/parts'
import type { MdAlert } from '../views/supervisor/types'

const base: MdAlert = {
  heat_id: 'H7', furnace: 'B', planned_start: '11:00', now: '11:00', now_kva: 900, md_so_far_kva: 1219,
  floor_kva: 1072.5, threshold_kva: 1219, start_now_kva: 1180, rs_month: 0, wait_min: 15, start_at: '11:15',
  wait_rs: 0, wait_blocked: null, reason: 'cd_headroom', cd_cap_kva: 1159.9,
}
async function show(a: MdAlert, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><MdAlertCard alert={a} /></I18nProvider>)
}

describe('demand alert', () => {
  it('over the headroom, no rise in the bill: names the cap, not Rs 0', async () => {
    await show(base)
    const alert = screen.getByRole('alert')
    expect(alert.textContent).toContain('the contract demand less its safety margin')
    expect(alert.textContent).toContain('1,160 kVA')
    expect(alert.textContent).not.toContain('Rs 0')
  })

  it('waiting blocked by the headroom rule reads in words', async () => {
    await show({ ...base, wait_min: null, start_at: null, wait_rs: null, wait_blocked: 'cd_headroom' })
    expect(screen.getByRole('alert').textContent).toContain('safety margin below the contract demand')
  })

  it('a rise in the month\'s demand charge keeps the rupee wording', async () => {
    await show({ ...base, reason: 'md', rs_month: 266536 })
    expect(screen.getByRole('alert').textContent).toContain('Rs 2,66,536 more this month')
  })
})
