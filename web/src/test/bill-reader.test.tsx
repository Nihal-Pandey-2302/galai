// The bill reader on /demo/bill (row X2): the recorded SIE reads (data/bill_reader.json, written by
// `galai bill-reader`) as three beats, and the label line "Read by Superlinked SIE · model · ms · verified".
import { render, screen } from '@testing-library/react'
import { beforeAll, describe, expect, it, vi } from 'vitest'
import data from '../../public/demo/bill_reader.json'
import { I18nProvider, loadArea, loadLang, type Lang } from '../shell/i18n'
import { ReaderDemo } from '../views/proof/ReaderDemo'
import { ReadLabel } from '../views/shell/bills/Reader'

vi.mock('../shell/demo', () => ({ demoBillReader: () => Promise.resolve(data) }))

const show = (lang: Lang = 'en') => render(<I18nProvider lang={lang}><ReaderDemo /></I18nProvider>)

describe('bill reader demo', () => {
  beforeAll(async () => {
    await loadArea('proof')
    await loadLang('hi')
    await loadLang('mr')
  })

  it('shows the acceptance, the owner completion and the rejection, each marked as recorded', async () => {
    show()
    const beats = await screen.findAllByRole('article')
    expect(beats.map((b) => b.querySelector('h3')!.textContent)).toEqual([
      'Accepted: a simulated photo, every line to the paisa', 'Completed by the owner', 'Rejected: pages of two different bills'])
    expect(beats[0].textContent).toMatch(/Recorded response: Read by Superlinked SIE · LightOnOCR-3-4B · [\d,]+ ms · verified ✓/)
    expect(beats[0].textContent).toContain('a second look at that page read Zone A units, Zone B units, Zone C units, Zone D units')
    expect(beats[1].textContent).toContain('If the second look cannot read the chart either')
    expect(beats[1].textContent).toContain('Values typed from the printed chart')
    expect(beats[1].textContent).toContain('verified ✓')
    expect(beats[2].textContent).toContain('flagged ✗')
    expect(beats[2].textContent).toContain('Energy charge: printed Rs 40,717.88, rebuilt Rs 1,83,330.28')
  })

  it('counts come from the data file', async () => {
    show()
    const s = data.summary.sie
    expect(await screen.findByText(new RegExp(`^${s.read} bills read through SIE: ${s.accepted} accepted to the paisa, ${s.flagged} flagged`))).toBeTruthy()
  })

  it('reads in Hindi and Marathi', async () => {
    show('hi')
    expect((await screen.findAllByRole('article'))[2].textContent).toContain('अस्वीकार')
    document.body.innerHTML = ''
    show('mr')
    expect((await screen.findAllByRole('article'))[2].textContent).toContain('नाकारले')
  })
})

describe('read label', () => {
  it('names the text layer when no SIE call was made', () => {
    render(<I18nProvider lang="en"><ReadLabel read={{ reader: 'pdftotext' }} verdict={{ status: 'accepted', accepted: true, reason: 'paisa match', fields: [], lines: [] }} /></I18nProvider>)
    expect(document.body.textContent).toBe("Read from the PDF's text · no SIE call · verified ✓")
  })
})
