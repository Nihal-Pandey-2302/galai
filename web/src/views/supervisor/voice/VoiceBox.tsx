import { useEffect, useRef, useState } from 'react'
import { Button, useI18n } from '../../../shell'
import { parseChange, pickAlternative, type ParseContext, type Parsed } from './parse'

// The browser's speech recognition (Chrome: webkitSpeechRecognition, which sends the audio to Google's speech
// service). Typed into a minimal shape: only what this box uses.
type Recognition = {
  lang: string; interimResults: boolean; maxAlternatives: number; continuous: boolean
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void; abort(): void
}
type RecognitionCtor = new () => Recognition
const recognition = (): RecognitionCtor | null => {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}
const SPEECH_LANG = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' } as const

/** "Say what changed": a mic where the browser has speech recognition, and always a typed box. Either way the
 *  sentence goes through the same parser (parse.ts) and comes back to the screen as a change to check. */
export function VoiceBox({ ctx, onParsed }: { ctx: ParseContext; onParsed: (p: Parsed, text: string) => void }) {
  const { t, lang } = useI18n()
  const [text, setText] = useState('')
  const [listening, setListening] = useState(false)
  const [micError, setMicError] = useState<string | null>(null)
  const rec = useRef<Recognition | null>(null)
  const Ctor = recognition()
  useEffect(() => () => rec.current?.abort(), [])

  const read = (s: string) => onParsed(parseChange(s, ctx), s)
  const listen = () => {
    if (!Ctor) return
    if (listening) { rec.current?.abort(); return }
    const r = new Ctor()
    r.lang = SPEECH_LANG[lang]
    r.interimResults = false
    r.maxAlternatives = 5                     // n-best: see pickAlternative
    r.continuous = false
    r.onresult = (e) => {
      const alts = Array.from(e.results[0] ?? [], (a) => a.transcript)
      const { text: said, parsed } = pickAlternative(alts, ctx)
      setText(said)                           // the transcript the change was read from
      onParsed(parsed, said)
    }
    r.onerror = (e) => { if (e.error !== 'aborted') setMicError(e.error) }
    r.onend = () => setListening(false)
    rec.current = r
    setMicError(null)
    setListening(true)
    r.start()
  }

  return (
    <section className="sv-voice" aria-labelledby="sv-voice-h">
      <h2 id="sv-voice-h" className="sv-h">{t('supervisor.voice.title')}</h2>
      <form className="sv-voice-row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) read(text) }}>
        {Ctor && (
          <Button type="button" variant={listening ? 'danger' : 'quiet'} className="sv-voice-mic" aria-pressed={listening} onClick={listen}>
            <span className="sv-voice-ico" aria-hidden="true" />{listening ? t('supervisor.voice.stop') : t('supervisor.voice.mic')}
          </Button>
        )}
        <label className="sv-voice-text">
          <span className="g-sr">{t('supervisor.voice.typed')}</span>
          <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('supervisor.voice.example')}
                 autoComplete="off" enterKeyHint="go" />
        </label>
        <Button type="submit" variant="quiet" disabled={!text.trim()}>{t('supervisor.voice.read')}</Button>
      </form>
      {listening && <p className="sv-s" role="status">{t('supervisor.voice.listening')}</p>}
      {micError && <p className="sv-error" role="alert">{t('supervisor.voice.micError', { msg: micError })}</p>}
      <p className="sv-s sv-voice-privacy">{Ctor ? t('supervisor.voice.privacy') : t('supervisor.voice.noMic')}</p>
    </section>
  )
}
