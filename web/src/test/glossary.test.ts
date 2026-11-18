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
    // the hi/mr read of the redesigned app (18 Nov)
    { find: /इकाई/, use: 'यूनिट (a foundry unit; feminine: दूसरी यूनिट, इस यूनिट की)' },
    { find: /गुंजाइश/, use: 'सुरक्षा सीमा (for the contract-demand headroom; for room or spare capacity say जगह or अतिरिक्त क्षमता)' },
    { find: /वापसी की अवधि|पेबैक/, use: 'लागत वसूली (payback; वापसी-योग्य for a refundable deposit is fine)' },
    { find: /दोबारा प्लान/, use: 'री-प्लान (the noun: रोज री-प्लान, री-प्लान के साथ; "नया प्लान तैयार" is the new plan itself)' },
    { find: word('आम दिन'), use: 'सामान्य दिन (the usual day the plan is compared with)' },
    { find: /छत पर सोलर/, use: 'रूफटॉप सोलर ("छत पर {kwp} kWp" for what fits the roof is fine)' },
    { find: /वर्कबेंच/, use: 'कार्यक्षेत्र (the menu\'s name for the screen)' },
    { find: /सिमुलेटेड/, use: 'सिम्युलेटेड' },
    { find: /मान्यताएं/, use: 'अनुमान (the assumption chip\'s word)' },
    { find: /ASSUMPTION/, use: 'अनुमान (the assumption chip\'s word)' },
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
    // the hi/mr read of the redesigned app (18 Nov)
    { find: /मार्जिन/, use: 'सुरक्षा मर्यादा (feminine: प्लॅनची सुरक्षा मर्यादा, मर्यादेच्या आत)' },
    { find: /परतफेड|पेबॅक/, use: 'खर्च वसुली (payback; "{n} वर्षांत खर्च वसूल" as a verb is fine)' },
    { find: /छतावर सोलर/, use: 'छतावरील सोलर ("छतावर {kwp} kWp बसते" is fine)' },
    { find: /वर्कबेंच/, use: 'कार्यक्षेत्र (the menu\'s name for the screen)' },
    { find: /ASSUMPTION/, use: 'गृहीत (the assumption chip\'s word)' },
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
    // the 18 Nov read: retired, and the neighbours that stay
    expect(found('hi', 'इस इकाई में क्या मिला')).toBe(true)
    expect(found('hi', 'प्लान, बिना दोबारा प्लान')).toBe(true)
    expect(found('hi', 'नया प्लान तैयार')).toBe(false)
    expect(found('hi', 'वापसी की अवधि')).toBe(true)
    expect(found('hi', 'अतिरिक्त, वापसी-योग्य जमानत राशि')).toBe(false)
    expect(found('hi', 'छत पर सोलर')).toBe(true)
    expect(found('hi', 'छत पर 288 kWp आता है')).toBe(false)
    expect(found('hi', 'आम दिन के मुकाबले')).toBe(true)
    expect(found('hi', 'सामान्य दिन के मुकाबले')).toBe(false)
    expect(found('mr', 'प्लॅनचे मार्जिन')).toBe(true)
    expect(found('mr', 'परतफेड')).toBe(true)
    expect(found('mr', '2 वर्षांत खर्च वसूल')).toBe(false)
    expect(found('mr', 'छतावर 288 kWp बसते')).toBe(false)
  })

  // गुंजाइश was also plain "room" (in the demand, in the moulding line's speed): those keys must not become the
  // contract-demand headroom, which a blanket swap of the retired word would do
  it('room and spare capacity are not the contract-demand headroom', () => {
    for (const key of ['auditor.benefit.when.guard', 'auditor.cdCard.notModelledItem.more_room_plans', 'unit.prov.f.shop_floor.mould_cap_factor']) {
      expect(DICTS.hi[key], key).toBeTruthy()
      expect(DICTS.hi[key], key).not.toMatch(/सुरक्षा सीमा/)
      expect(DICTS.mr[key], key).not.toMatch(/सुरक्षा मर्यादा/)
    }
    expect(DICTS.hi['auditor.benefit.when.guard']).toMatch(/जगह/)
    expect(DICTS.hi['unit.prov.f.shop_floor.mould_cap_factor']).toMatch(/अतिरिक्त क्षमता/)
  })
})
