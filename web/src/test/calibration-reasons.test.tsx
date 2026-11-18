// The calibration's first reason comes from the model in English with "bill(s)"; the unit's page says it again in
// the screen's language with the right plural form. Any other reason is shown as the model wrote it.
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../shell/api/mock'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { CalibrationCard } from '../views/shell/unit/parts'
import { SessionProvider } from '../shell/session'

async function show(lang: Lang, n: number) {
  const api = mockApi()
  const unit = (await api.units.list()).find((u) => u.fleet_key === 'kolhapur_medium')!
  const cal = { ...(await api.units.calibration(String(unit.id))),
    reasons: [`melt kWh per good tonne known to +/-27% from ${n} bill(s)`, 'check shift times and tonnage'] }
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={api}><CalibrationCard cal={cal} /></SessionProvider></I18nProvider>)
}

describe('calibration reasons', () => {
  it.each([
    ['en', 12, 'Melting per good tonne is known to ±27% from 12 bills'],
    ['en', 1, 'Melting per good tonne is known to ±27% from 1 bill'],
    ['hi', 12, '12 बिलों से पिघलाने की kWh प्रति अच्छा टन ±27% तक पता है'],
    ['hi', 1, '1 बिल से पिघलाने की kWh प्रति अच्छा टन ±27% तक पता है'],
    ['mr', 12, '12 बिलांवरून वितळवण्याचे kWh प्रति चांगला टन ±27% पर्यंत कळते'],
    ['mr', 1, '1 बिलावरून वितळवण्याचे kWh प्रति चांगला टन ±27% पर्यंत कळते'],
  ] as const)('%s, %i bill(s): plural form, no "(s)"', async (lang, n, text) => {
    await show(lang, n)
    expect(await screen.findByText(text)).toBeTruthy()
    expect(screen.getByText('check shift times and tonnage')).toBeTruthy()
    expect(document.body.textContent).not.toContain('bill(s)')
  })
})
