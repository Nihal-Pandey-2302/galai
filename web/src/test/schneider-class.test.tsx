// The Schneider product class beside the APFC and compressor-drive findings (docs/schneider_classes.json):
// the English line is the file's wording word for word, it says "class", the link is the row's public source,
// and the copy in src/data is the file in docs/.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import apfcFixture from '../fixtures/auditor/apfc.json'
import classes from '../data/schneider_classes.json'
import { mockApi } from '../shell/api/mock'
import { useI18n } from '../shell'
import { DICTS, I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { ApfcCard } from '../views/auditor/Apfc'
import { classRow, type ClassId } from '../views/auditor/classes'
import { SchneiderClass } from '../views/auditor/Schneider'
import { Retrofits } from '../views/auditor/Workbench'
import type { Apfc, Audit } from '../views/auditor/lib'

const IDS: ClassId[] = ['apfc', 'vfd_compressor']
const NAME: Record<ClassId, string> = { apfc: 'VarSet-class', vfd_compressor: 'Altivar-class' }

function Line({ id }: { id: ClassId }) {
  const { t } = useI18n()
  return <SchneiderClass id={id} t={t} />
}

describe('Schneider product class', () => {
  it('the copy in src/data is docs/schneider_classes.json', () => {
    const docs = JSON.parse(readFileSync(join(__dirname, '../../../docs/schneider_classes.json'), 'utf8'))
    expect(classes).toEqual(docs)
  })

  it('English says the file\'s wording word for word, and every language keeps the class name', () => {
    for (const id of IDS) {
      expect(DICTS.en[`auditor.schneider.${id}`]).toBe(classRow(id)!.wording)
      for (const l of ['en', 'hi', 'mr'] as const) expect(DICTS[l][`auditor.schneider.${id}`]).toContain(NAME[id])
    }
    expect(DICTS.en['auditor.schneider.note']).toMatch(/class only/i)
  })

  it.each(['en', 'hi', 'mr'] as Lang[])('links each class to its public source (%s)', async (lang) => {
    await loadLang(lang)
    for (const id of IDS) {
      const { unmount } = render(<I18nProvider lang={lang}><Line id={id} /></I18nProvider>)
      const link = screen.getByRole('link', { name: DICTS[lang]['auditor.schneider.source'] })
      expect(link.getAttribute('href')).toBe(classRow(id)!.citations[0].url)
      expect(link.getAttribute('href')).toMatch(/^https?:\/\/(www\.)?(se\.com|web\.archive\.org)\//)
      unmount()
    }
  })

  it('sits on the APFC card and on the compressor row of the retrofits, and nowhere else', async () => {
    await loadLang('en')
    function Card() {
      const { t, fmt } = useI18n()
      return <ApfcCard p={apfcFixture.kolhapur_medium.apfc as unknown as Apfc} synthetic adeetiePct={10} t={t} fmt={fmt} />
    }
    const { container, unmount } = render(<I18nProvider lang="en"><Card /></I18nProvider>)
    expect([...container.querySelectorAll('[data-class]')].map((e) => e.getAttribute('data-class'))).toEqual(['apfc'])
    expect(screen.getByText(new RegExp(classRow('apfc')!.wording))).toBeTruthy()
    unmount()

    const api = mockApi()
    const unit = (await api.units.list()).find((u) => u.fleet_key === 'kolhapur_medium')!
    const a = (await api.units.audit(String(unit.id))) as unknown as Audit
    function Table() {
      const { t, fmt } = useI18n()
      return <Retrofits a={a} t={t} fmt={fmt} />
    }
    const r = render(<I18nProvider lang="en"><SessionProvider api={api}><Table /></SessionProvider></I18nProvider>)
    const marks = [...r.container.querySelectorAll('[data-class]')]
    expect(marks.map((e) => e.getAttribute('data-class'))).toEqual(['vfd_compressor'])
    expect(marks[0].closest('tr')!.textContent).toContain('VFD screw compressor')
  })
})
