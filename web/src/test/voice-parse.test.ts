// "Say what changed" (row X4): every sentence in the hand-written phrase table reads as the change a supervisor
// means, asks for what it does not say, and refuses what is not one clear change. The pass counts are written to
// data/voice_parser.json (GALAI_WRITE_VOICE=1 npx vitest run src/test/voice-parse.test.ts) and checked here.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { parseChange, pickAlternative, type ParseContext, type Parsed } from '../views/supervisor/voice/parse'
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

describe('furnace letters as speech services write them', () => {
  const km = ctx('kolhapur_medium')
  const ks = ctx('kolhapur_small')
  it('a sound-alike counts only right after the furnace word', () => {
    expect(parseChange('furnace है बंद दो बजे तक', km)).toMatchObject({ ok: true, missing: ['furnace'] })
    expect(parseChange('भी फर्नेस बंद है दो बजे तक', km)).toMatchObject({ ok: true, missing: ['furnace'] })
    expect(parseChange('bhatti B band aur line bhi ruki', km)).toEqual({ ok: false, reason: 'two_kinds' })
  })
  it('and only for a letter the unit has; a plain letter it lacks is still asked for', () => {
    expect(parseChange('furnace beast tripped till 1 pm', ks)).toMatchObject({ ok: true, furnace: 'A', until: '13:00', missing: [] })
    expect(parseChange('furnace see is down', km)).toMatchObject({ ok: true, missing: ['furnace', 'until'] })
    expect(parseChange('furnace C is down', km)).toMatchObject({ ok: true, missing: ['furnace', 'until'] })
  })
  it('twenty before a time word stays twenty', () => {
    expect(parseChange('फर्नेस बीस मिनट बंद है', km)).toMatchObject({ ok: true, until: '11:10', missing: ['furnace'] })
    expect(parseChange('bhatti bees minute band', ks)).toMatchObject({ ok: true, furnace: 'A', until: '12:00', missing: [] })
  })
})

describe('Chrome\'s n-best list', () => {
  const km = ctx('kolhapur_medium')
  it('the first alternative that needs nothing asked wins', () => {
    const r = pickAlternative(['furnace beast down', 'furnace B down until 2 pm', 'furnace A down until 3 pm'], km)
    expect(r.index).toBe(1)
    expect(r.parsed).toMatchObject({ furnace: 'B', until: '14:00', missing: [] })
  })
  it('else the fewest fields to ask, the earlier guess winning ties', () => {
    expect(pickAlternative(['furnace best down', 'furnace B down', 'furnace A down'], km).index).toBe(1)
    expect(pickAlternative(['furnace B down', 'furnace A down'], km).index).toBe(0)
  })
  it('a refusal ranks below any change; with no change at all, the first guess and its refusal', () => {
    expect(pickAlternative(['what is the plan', 'light gayi'], km).index).toBe(1)
    expect(pickAlternative(['what is the plan', 'sab theek hai'], km)).toMatchObject({ index: 0, parsed: { ok: false, reason: 'unclear' } })
  })
})
