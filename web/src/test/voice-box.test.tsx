// "Say what changed" with Chrome's n-best list: the box asks for five guesses and reads the change from the first
// one that needs nothing asked, showing that transcript. A fake recognition stands in for Chrome's.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { I18nProvider, loadLang, translate } from '../shell/i18n'
import { VoiceBox } from '../views/supervisor/voice/VoiceBox'
import type { Parsed } from '../views/supervisor/voice/parse'

type Alt = { transcript: string }
class FakeRecognition {
  static last: FakeRecognition | null = null
  lang = ''; interimResults = true; maxAlternatives = 1; continuous = true
  onresult: ((e: { results: Alt[][] }) => void) | null = null
  onerror: ((e: { error: string }) => void) | null = null
  onend: (() => void) | null = null
  constructor() { FakeRecognition.last = this }
  start() {}
  abort() { this.onend?.() }
  say(...alts: string[]) { this.onresult?.({ results: [alts.map((transcript) => ({ transcript }))] }); this.onend?.() }
}
const km = { now: 650, window: [420, 1380] as [number, number], furnaces: ['A', 'B'] }

afterEach(() => { delete (window as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition })

describe('the mic reads Chrome\'s alternatives', () => {
  it('only the second guess names the furnace: that one is used and shown', async () => {
    (window as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition = FakeRecognition
    await loadLang('hi')
    const onParsed = vi.fn<(p: Parsed, text: string) => void>()
    render(<I18nProvider lang="hi"><VoiceBox ctx={km} onParsed={onParsed} /></I18nProvider>)
    fireEvent.click(screen.getByRole('button', { name: translate('hi', 'supervisor.voice.mic') }))
    const r = FakeRecognition.last!
    expect(r.maxAlternatives).toBe(5)
    expect(r.lang).toBe('hi-IN')
    act(() => r.say('फर्नेस बेस्ट बंद है दो बजे तक', 'फर्नेस बी बंद है दो बजे तक', 'फर्नेस भी बंद है 2 बजे तक'))
    expect(onParsed).toHaveBeenCalledTimes(1)
    const [p, text] = onParsed.mock.calls[0]
    expect(text).toBe('फर्नेस बी बंद है दो बजे तक')
    expect(p).toEqual({ ok: true, kind: 'furnace_down', furnace: 'B', from: '10:50', until: '14:00', missing: [] })
    expect(screen.getByLabelText(translate('hi', 'supervisor.voice.typed'))).toHaveProperty('value', 'फर्नेस बी बंद है दो बजे तक')
  })
})
