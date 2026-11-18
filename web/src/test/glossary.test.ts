// The Hindi and Marathi glossary decided on 18 Nov 2026, held by a test so a new string
// cannot bring back a retired spelling or word:
// - no nukta on borrowed sounds (क ख ग ज फ य) and no chandrabindu; ड़ and ढ़ are native letters and stay;
// - shop-floor loanwords: फर्नेस, मोल्ड, सुपरवाइजर / सुपरवायझर, डिमांड, प्लान / प्लॅन, सिंथेटिक,
//   सोलर, एक्सपोर्ट; melting stays native (पिघलाना, वितळवणे); "what if" is क्या हो अगर / काय झाले तर.
// The bill screen (bill.*) keeps its own terms (decision 4), so the word rules skip it; the
// spelling rules apply everywhere. A failure names the key, the word found and the word to use.
import { describe, expect, it } from 'vitest'
import { DICTS } from '../shell/i18n'

type Lang = 'hi' | 'mr'
// a whole Devanagari word: not preceded or followed by another Devanagari letter or sign
const word = (w: string) => new RegExp(`(?<![\\u0900-\\u097F])${w}(?![\\u0900-\\u097F])`)

interface Rule { find: RegExp; use: string }
const SPELLING: Rule[] = [
  { find: /[क़-ज़फ़य़]|[कखगजफय]़/, use: 'the letter without the nukta (फ, ज, ख, ग, क, य)' },
  { find: /ँ/, use: 'anusvara (ं) for the chandrabindu' },
]
const WORDS: Record<Lang, Rule[]> = {
  hi: [
    { find: /भट्ठ|भट्ट/, use: 'फर्नेस' },
    { find: /(?<!परि)योजना/, use: 'प्लान (masculine: का प्लान, नया प्लान)' },
    { find: word('मांग(ों)?'), use: 'डिमांड (the noun; the verb मांगना is fine)' },
    { find: /कृत्रिम/, use: 'सिंथेटिक (or सिम्युलेटेड where the English says simulated)' },
    { find: /पर्यवेक्षक/, use: 'सुपरवाइजर' },
    { find: word('सांच[ेा]'), use: 'मोल्ड' },
    { find: /मेल्ट/, use: 'पिघलाना (पिघलाने की क्षमता, पिघलाते समय)' },
    { find: word('सौर'), use: 'सोलर' },
    { find: /निर्यात/, use: 'एक्सपोर्ट' },
    { find: /अगर ऐसा हो/, use: 'क्या हो अगर' },
  ],
  mr: [
    { find: /भट्ट/, use: 'फर्नेस' },
    { find: /नियोजन/, use: 'प्लॅन (masculine: प्लॅन बदलला, नवीन प्लॅन)' },
    { find: /योजना/, use: 'प्लॅन (masculine)' },
    { find: /मागणी/, use: 'डिमांड' },
    { find: /कृत्रिम/, use: 'सिंथेटिक (or सिम्युलेटेड where the English says simulated)' },
    { find: /पर्यवेक्षक/, use: 'सुपरवायझर' },
    { find: word('साच[ेा]'), use: 'मोल्ड' },
    { find: /मेल्ट/, use: 'वितळवणे (वितळवण्याची क्षमता, वितळवताना)' },
    { find: word('सौर'), use: 'सोलर' },
    { find: /निर्यात/, use: 'एक्सपोर्ट' },
    { find: /असं झालं तर|असे झाले तर/, use: 'काय झाले तर' },
  ],
}
// Keys where a retired word is right in its own sense. Say why, one line each.
const ALLOWED: Record<Lang, Record<string, string>> = {
  hi: {},
  mr: {},
}

function offences(lang: Lang): string[] {
  const out: string[] = []
  for (const [key, text] of Object.entries(DICTS[lang])) {
    for (const r of SPELLING) {
      const m = text.match(r.find)
      if (m) out.push(`${lang} ${key}: "${m[0]}" in "${text}"; use ${r.use}`)
    }
    if (key.startsWith('bill.') || key in ALLOWED[lang]) continue
    for (const r of WORDS[lang]) {
      const m = text.match(r.find)
      if (m) out.push(`${lang} ${key}: "${m[0]}" is retired; use ${r.use}`)
    }
  }
  return out
}

describe('hi and mr glossary (18 Nov 2026)', () => {
  for (const lang of ['hi', 'mr'] as const) {
    it(`${lang} uses the decided spelling and words`, () => {
      expect(Object.keys(DICTS[lang]).length).toBeGreaterThan(100)
      expect(offences(lang)).toEqual([])
    })
  }

  it('catches what it is meant to catch, and leaves the native letters and the bill screen alone', () => {
    const found = (lang: Lang, text: string, key = 'x.y') =>
      [...SPELLING, ...(key.startsWith('bill.') ? [] : WORDS[lang])].some((r) => r.find.test(text))
    expect(found('hi', 'शिफ़्ट')).toBe(true)
    expect(found('hi', 'महँगा')).toBe(true)
    expect(found('hi', 'आंकड़े और पढ़ें')).toBe(false)
    expect(found('hi', 'कल की योजना')).toBe(true)
    expect(found('hi', 'परियोजना से पहले')).toBe(false)
    expect(found('hi', 'बिल की गई मांग')).toBe(true)
    expect(found('hi', 'प्रमाण मांगता है')).toBe(false)
    expect(found('hi', 'अधिकतम मांग', 'bill.md')).toBe(false)
    expect(found('mr', 'नवीन नियोजन')).toBe(true)
    expect(found('mr', 'नियोजित हीट')).toBe(false)
    expect(found('mr', 'दिवसाचे बिल')).toBe(false)
    expect(found('mr', 'कमाल मागणी', 'bill.md')).toBe(false)
  })
})
