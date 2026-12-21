// "Say what changed" (row X4): every sentence in the hand-written phrase table reads as the change a supervisor
// means, asks for what it does not say, and refuses what is not one clear change. The pass counts are written to
// data/voice_parser.json (GALAI_WRITE_VOICE=1 npx vitest run src/test/voice-parse.test.ts) and checked here.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { parseChange, type ParseContext, type Parsed } from '../views/supervisor/voice/parse'
import table from '../fixtures/voice/phrases.json'

type Case = { lang: string; ctx: string; text: string; expect?: Record<string, unknown>; refuse?: string; note?: string }
const cases = table.cases as Case[]
const ctx = (k: string) => (table.contexts as unknown as Record<string, ParseContext>)[k]
const DATA = join(__dirname, '../../../data/voice_parser.json')

function want(c: Case): Parsed {
  if (c.refuse) return { ok: false, reason: c.refuse as 'unclear' }
  return { ok: true, missing: [], ...(c.expect as object) } as unknown as Parsed
}
const got = (c: Case) => parseChange(c.text, ctx(c.ctx))
const same = (a: Parsed, b: Parsed) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b))
function sorted(p: Parsed) {
  const o = p as Record<string, unknown>
  return Object.fromEntries(Object.keys(o).sort().map((k) => [k, Array.isArray(o[k]) ? [...(o[k] as string[])].sort() : o[k]]))
}

describe('the phrase table', () => {
  it.each(cases.map((c) => [`${c.lang}: ${c.text}`, c] as const))('%s', (_name, c) => {
    expect(sorted(got(c))).toEqual(sorted(want(c)))
  })

  it('covers the three languages and the mix, with refusals', () => {
    const langs = new Set(cases.map((c) => c.lang))
    expect([...langs].sort()).toEqual(['en', 'hi', 'hinglish', 'mr'])
    expect(cases.filter((c) => !c.refuse).length).toBeGreaterThanOrEqual(30)
    expect(cases.filter((c) => c.refuse).length).toBeGreaterThanOrEqual(5)
  })

  it('its pass counts are the ones in data/voice_parser.json', () => {
    const by: Record<string, { cases: number; passed: number }> = {}
    for (const c of cases) {
      const b = (by[c.lang] ??= { cases: 0, passed: 0 })
      b.cases++
      if (same(got(c), want(c))) b.passed++
    }
    const changes = cases.filter((c) => !c.refuse)
    const refusals = cases.filter((c) => c.refuse)
    const out = {
      what: 'The voice parser (web/src/views/supervisor/voice/parse.ts) on the hand-written phrase table '
        + '(web/src/fixtures/voice/phrases.json): sentences read into the change a supervisor means, with what to ask for; '
        + 'sentences that are not one clear change refused. Written by src/test/voice-parse.test.ts.',
      phrases: changes.length,
      phrases_passed: changes.filter((c) => same(got(c), want(c))).length,
      asking: changes.filter((c) => ((c.expect?.missing as string[] | undefined) ?? []).length > 0).length,
      refusals: refusals.length,
      refusals_passed: refusals.filter((c) => same(got(c), want(c))).length,
      by_language: by,
    }
    if (process.env.GALAI_WRITE_VOICE) writeFileSync(DATA, JSON.stringify(out, null, 1) + '\n')
    expect(JSON.parse(readFileSync(DATA, 'utf8'))).toEqual(out)
  })
})

describe('never guesses', () => {
  const km = ctx('kolhapur_medium')
  it('a furnace the unit does not have, or none named on a two-furnace unit, is asked for', () => {
    expect(parseChange('furnace D down till 2 pm', km)).toMatchObject({ ok: true, missing: ['furnace'] })
    expect(parseChange('bhatti band hai 2 baje tak', km)).toMatchObject({ ok: true, missing: ['furnace'] })
  })
  it('a time outside the day is asked for, not moved into it', () => {
    expect(parseChange('power cut from 1 am to 2 am', km)).toMatchObject({ ok: true, missing: ['from', 'until'] })
  })
  it('the end is after the start', () => {
    const p = parseChange('light gayi 3 baje se 2 baje tak', km)
    expect(p.ok && p.from).toBe('15:00')
    expect(p.ok && p.missing).toEqual(['until'])
  })
})
