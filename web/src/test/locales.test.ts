// Every screen's strings: Hindi and Marathi carry every English key, no string
// has an em dash or a banned word (galai_designer_pack/submission_pack.md 2),
// and every key the code asks for exists.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DICTS } from '../shell/i18n'

const BANNED = ['leverage', 'seamless', 'robust', 'holistic', 'empower', 'cutting-edge', 'revolutionise', 'revolutionize',
  'ecosystem', 'platform', 'ai-powered', 'blockchain']

describe('locales', () => {
  it('hi and mr carry every English key', () => {
    const en = Object.keys(DICTS.en)
    expect(en.length).toBeGreaterThan(100)
    for (const l of ['hi', 'mr'] as const) {
      const missing = en.filter((k) => !(k in DICTS[l]))
      expect(missing, `${l} is missing keys`).toEqual([])
      const extra = Object.keys(DICTS[l]).filter((k) => !(k in DICTS.en))
      expect(extra, `${l} has keys English does not`).toEqual([])
    }
  })

  it('placeholders match across languages', () => {
    const vars = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(',')
    for (const [k, v] of Object.entries(DICTS.en)) {
      for (const l of ['hi', 'mr'] as const) expect(vars(DICTS[l][k]), `${l} ${k}`).toBe(vars(v))
    }
  })

  it('no em dash and no banned word in any string', () => {
    for (const l of ['en', 'hi', 'mr'] as const) {
      for (const [k, v] of Object.entries(DICTS[l])) {
        expect(v.includes('—'), `${l} ${k} has an em dash`).toBe(false)
        const low = v.toLowerCase()
        for (const w of BANNED) expect(low.includes(w), `${l} ${k} uses "${w}"`).toBe(false)
      }
    }
  })

  it('every literal key in the code exists in English', () => {
    const files: string[] = []
    const walk = (d: string) => {
      for (const f of readdirSync(d)) {
        const p = join(d, f)
        if (statSync(p).isDirectory()) { if (f !== 'test' && f !== 'demo') walk(p) } else if (/\.tsx?$/.test(f)) files.push(p)
      }
    }
    walk(join(__dirname, '..'))
    const missing: string[] = []
    for (const f of files) {
      const src = readFileSync(f, 'utf8')
      for (const m of src.matchAll(/\bt\('([a-z][\w]*(?:\.[\w]+)+)'/g)) if (!(m[1] in DICTS.en)) missing.push(`${f}: ${m[1]}`)
      for (const m of src.matchAll(/key: '([a-z][\w]*(?:\.[\w]+)+)'/g)) if (!(m[1] in DICTS.en)) missing.push(`${f}: ${m[1]}`)
    }
    expect(missing).toEqual([])
  })
})
