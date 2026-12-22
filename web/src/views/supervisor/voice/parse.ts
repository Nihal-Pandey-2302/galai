// "Say what changed" (row X4): a supervisor's sentence, spoken or typed, in English, Hindi, Marathi or the
// mix of them a shop floor speaks, read into one of the four changes the re-plan takes. Deterministic: word
// lists and a few rules, no model, no network. A field the sentence does not give is left out and listed in
// `missing`, so the screen asks for it; nothing is guessed. Two kinds of change in one sentence, or none, is
// a refusal: say one change at a time.
//
// Times: a clock time ("2 baje", "3 pm", "साडे तीन", "दोन वाजता") is placed on the plan's day (the shift
// window, which may run past midnight), on the side of noon nearest the plan's clock for a start and the first
// one after the start for an end; one outside the day is not used (the screen asks). A length ("1 ghante",
// "for 30 minutes", "अर्धा तास") ends the change that long after its start; "after 20 minutes" starts it then.
// With no start given, the change starts now, as on the form.
import type { ChangeKind } from '../types'

export type Field = 'furnace' | 'from' | 'until' | 'n'
export type ParseContext = {
  /** the plan's clock, minutes on its timeline (past midnight = 1440 + ..., as the plan's slots x 15) */
  now: number
  /** the plan's day: first and last minute on the same timeline */
  window: [number, number]
  /** the unit's furnace ids */
  furnaces: string[]
}
export type Parsed =
  | { ok: true; kind: ChangeKind; furnace?: string; from?: string; until?: string; n?: number; missing: Field[] }
  | { ok: false; reason: 'unclear' | 'two_kinds' | 'empty' }

// ---------------------------------------------------------------- word lists
/** Devanagari as the parser compares it: decomposed, nukta dropped (speech services write ढ़ either way). */
const norm = (s: string) => s.normalize('NFD').replace(/\u093C/g, '').normalize('NFC')
const set = (s: string) => new Set(norm(s).split(/\s+/).filter(Boolean))
const keyed = <T,>(o: Record<string, T>): Record<string, T> => Object.fromEntries(Object.entries(o).map(([k, v]) => [norm(k), v]))
const FURNACE = set('furnace furnaces furnance furnes bhatti bhatthi bhati bhatee भट्टी भट्ठी भट्टि भट्ठि भट्टीत फर्नेस फरनेस फर्नस फर्नेसवर')
const DOWN = set(`down trip tripped trips band bandh bund off stopped stop stops kharab breakdown broke broken failed fail
  ruki ruka ruk gayi bighadli bighadla padi padli बंद खराब ट्रिप रुकी रुका रुक बिघडली बिघडला पडली पड़ी`)
const LINE = set('line lines लाइन लाईन mould moulding mold molding मोल्डिंग मोल्ड साचा साचे sancha साँचा साँचे')
const STOP = set(`${[...DOWN].join(' ')} thambli thambla थांबली थांबला थांबलेली`)
const POWER = set('power light lights bijli bijlee electricity current batti बिजली बिजलि लाइट लाईट वीज पावर पॉवर करंट बत्ती')
const GONE = set(`cut cuts gone gayi gai gaya chali off out band gul nahi nahin outage failure shedding
  गई गयी गया गेली गेलं गेले कट गुल नहीं नही नाही बंद jayegi jaayegi jaegi janar jaanar जाएगी जायेगी जाणार जाईल`)
const POWER_ALONE = set('powercut पावरकट पॉवरकट शटडाउन shutdown loadshedding')
const HEAT = set('heat heats हीट हिट हीटें हीट्स melt melts मेल्ट')
const MORE = set('extra more aur aor और अधिक आणखी aankhi ankhi jyada zyada ज्यादा ज़्यादा add additional another वाढवा badhao बढ़ाओ')

const NUM: Record<string, number> = {}
const words = (n: number, s: string) => norm(s).split(/\s+/).forEach((w) => { NUM[w] = n })
words(1, 'one ek एक'); words(2, 'two do don दो दोन'); words(3, 'three teen tin तीन'); words(4, 'four char chaar चार')
words(5, 'five paanch panch pach पांच पाँच पाच'); words(6, 'six chhe che chah chhah saha छह छः छे सहा')
words(7, 'seven saat sat सात'); words(8, 'eight aath ath आठ'); words(9, 'nine nau नौ नऊ'); words(10, 'ten das daha दस दहा')
words(11, 'eleven gyarah gyara akra ग्यारह अकरा'); words(12, 'twelve barah bara बारह बारा')
words(15, 'fifteen pandrah पंद्रह पंधरा'); words(20, 'twenty bees बीस वीस'); words(30, 'thirty tees तीस')
words(40, 'forty chalis चालीस चाळीस'); words(45, 'paintalis पैंतालीस पंचेचाळीस')
const HALVES: Record<string, number> = keyed({ dhai: 2.5, 'ढाई': 2.5, 'अडीच': 2.5, adich: 2.5, dedh: 1.5, 'डेढ़': 1.5, 'डेढ': 1.5, 'दीड': 1.5,
                                          half: 0.5, aadha: 0.5, adha: 0.5, 'आधा': 0.5, 'आधे': 0.5, 'अर्धा': 0.5, 'अर्ध्या': 0.5, ardha: 0.5 })
const PLUS: Record<string, number> = keyed({ saade: 0.5, sade: 0.5, saadhe: 0.5, 'साढ़े': 0.5, 'साढे': 0.5, 'साडे': 0.5, sawa: 0.25, sava: 0.25,
                                       'सवा': 0.25, 'सव्वा': 0.25, paune: -0.25, pone: -0.25, 'पौने': -0.25, 'पावणे': -0.25, pavne: -0.25 })
const LETTER: Record<string, string> = keyed({ a: 'A', b: 'B', c: 'C', d: 'D', bee: 'B', 'ए': 'A', 'बी': 'B', 'सी': 'C', 'डी': 'D' })
// How speech services write a furnace letter (Chrome hears "furnace B" as "furnace beast", "फर्नेस बीस्ट", "फर्नेस बीस").
// A sound-alike names a furnace only right after the furnace word and only for a letter the unit has; a plain letter
// the unit lacks is still asked for. "बीस"/"bees" is also twenty: followed by a time word ("बीस मिनट") it stays a number.
const SOUNDS: Record<string, string> = keyed({ ay: 'A', ae: 'A', 'ऐ': 'A', 'एय': 'A', 'ऍ': 'A', 'ॲ': 'A',
                                         be: 'B', bi: 'B', bea: 'B', beast: 'B', bees: 'B', bhi: 'B', bhee: 'B', 'भी': 'B', 'बि': 'B', 'बीस्ट': 'B', 'बीस': 'B',
                                         see: 'C', sea: 'C', si: 'C', cee: 'C', 'सि': 'C', dee: 'D', 'डि': 'D' })
const TWENTY = new Set(['bees', norm('बीस')])

const CLOCK_UNIT = set('baje baj bje bajke बजे बज बजके वाजता वाजे वाजल्या am pm oclock clock')
const HOUR_UNIT = set('ghante ghanta ghantey ghnte hour hours hr hrs घंटे घंटा घण्टे घंटों तास तासा तासां तासांनी तासानंतर तासाने तासभर')
const MIN_UNIT = set('minute minutes min mins minat मिनट मिनिट मिनिटे मिनिटं मिनिटांनी मिनिटानंतर')
const UNTIL_AFTER = set('tak tk तक पर्यंत paryant')
const FROM_AFTER = set('se से सें pasun पासून')
const OFFSET_AFTER = set('baad bad बाद nantar नंतर later')
const FROM_BEFORE = set('from since starting at')
const UNTIL_BEFORE = set('till until untill upto to by')
const OFFSET_BEFORE = set('in after')
const RANGE = set('to - ते and')
const PM_WORDS = set('dopahar dopehar दोपहर दुपारी dupari shaam sham शाम संध्याकाळी sandhyakali evening afternoon')
const AM_WORDS = set('subah सुबह सकाळी sakali morning')
const NIGHT_WORDS = set('raat रात रात्री ratri night')
const NOW_WORDS = set('abhi अभी आत्ता atta now')

// ---------------------------------------------------------------- tokens
function tokens(text: string): string[] {
  let s = norm(text).toLowerCase()
    .replace(/[०-९]/g, (d) => String('०१२३४५६७८९'.indexOf(d)))
    .replace(/a\.m\.?/g, ' am ').replace(/p\.m\.?/g, ' pm ').replace(/o'?\s?clock/g, ' oclock ')
    .replace(/[,.;!?।|"“”‘’()]/g, ' ').replace(/'/g, '')
    .replace(/(\d)\s*-\s*(\d)/g, '$1 - $2')
    .replace(/(\d)([a-z\u0900-\u097f])/g, '$1 $2').replace(/([a-z\u0900-\u097f])(\d)/g, '$1 $2')
  // Marathi and Hindi suffixes carried on the word before them
  s = s.replace(/([\u0900-\u097f]+?)(पर्यंत|पासून|नंतर)(?![\u0900-\u097f])/g, '$1 $2')
  return s.split(/\s+/).filter(Boolean)
}

const num = (t: string | undefined): number | null => {
  if (t == null) return null
  if (/^\d{1,2}$/.test(t)) return Number(t)
  return NUM[t] ?? null
}

type Item = { kind: 'clock'; h: number; m: number; ampm: 'am' | 'pm' | 'night' | null; role: 'from' | 'until' | null; at: number }
  | { kind: 'length'; minutes: number; role: 'offset' | null; at: number }

/** The time items in the token list, each with what the words around it say it is (start, end, length). */
function timeItems(tk: string[], letters: Set<number> = new Set()): { items: Item[]; used: Set<number>; now: boolean } {
  const items: Item[] = []
  const used = new Set<number>()
  let period: 'am' | 'pm' | 'night' | null = null
  let between = false
  let nowSaid = false
  for (let i = 0; i < tk.length; i++) {
    const w = tk[i]
    if (letters.has(i)) continue                                            // "फर्नेस बीस": the furnace, not twenty
    if (PM_WORDS.has(w)) { period = 'pm'; continue }
    if (AM_WORDS.has(w)) { period = 'am'; continue }
    if (NIGHT_WORDS.has(w)) { period = 'night'; continue }
    if (NOW_WORDS.has(w)) { nowSaid = true; continue }
    if (w === 'between') { between = true; continue }
    // a number: digits, a word, "2:30", or a half ("dhai", "saade teen", "aadha")
    let value: number | null = null
    let j = i
    let minutes = 0
    const hm = /^(\d{1,2}):(\d{2})$/.exec(w)
    if (hm) { value = Number(hm[1]); minutes = Number(hm[2]) } else if (w in PLUS && num(tk[i + 1]) != null) { value = num(tk[i + 1])! + PLUS[w]; j = i + 1 } else if (w in HALVES) { value = HALVES[w]; if (tk[j + 1] === 'an' || tk[j + 1] === 'a') j++ } else if ((w === 'an' || w === 'a') && HOUR_UNIT.has(tk[i + 1])) { value = 1 } else {
      value = num(w)
      // "twenty two" is 22 in English only: Hindi says बाईस, so "बीस दो" is never a number
      if (value != null && /^[a-z]+$/.test(w) && value >= 20 && value % 10 === 0 && num(tk[i + 1]) != null && num(tk[i + 1])! < 10) { value += num(tk[i + 1])!; j = i + 1 }
    }
    if (value == null) continue
    const next = tk[j + 1]
    const before = tk[i - 1]
    const mark = (k: number) => { for (let x = i; x <= k; x++) used.add(x) }
    const roleAfter = (k: number): 'from' | 'until' | null =>
      UNTIL_AFTER.has(tk[k]) ? 'until' : FROM_AFTER.has(tk[k]) ? 'from' : null
    const roleBefore = (): 'from' | 'until' | null =>
      before === 'back' || (before === 'at' && tk[i - 2] === 'back') ? 'until'     // "back at 1:30"
        : before === 'between' ? 'from'
        : FROM_BEFORE.has(before) ? 'from' : UNTIL_BEFORE.has(before) || (between && before === 'and') ? 'until'
        : RANGE.has(before) && items.some((x) => x.kind === 'clock') ? 'until' : null
    if (HOUR_UNIT.has(next) || MIN_UNIT.has(next)) {                          // a length, or an offset from now
      const unit = HOUR_UNIT.has(next) ? 60 : 1
      let len = Math.round(value * unit + minutes)
      let k = j + 1
      if (unit === 60 && num(tk[k + 1]) != null && MIN_UNIT.has(tk[k + 2])) { len += num(tk[k + 1])!; k += 2 }
      const offset = OFFSET_BEFORE.has(before) || OFFSET_AFTER.has(tk[k + 1]) || /(नी|नंतर|ने)$/.test(tk[k])
      mark(OFFSET_AFTER.has(tk[k + 1]) ? k + 1 : k)
      items.push({ kind: 'length', minutes: len, role: offset ? 'offset' : null, at: i })
      i = k
      continue
    }
    let k = j
    let ampm: 'am' | 'pm' | 'night' | null = period
    let unit = false
    if (CLOCK_UNIT.has(next)) {
      unit = true; k = j + 1
      if (next === 'am' || next === 'pm') ampm = next
      if ((next === 'baj' || next === 'bajke' || next === 'बज' || next === 'बजके') && (tk[k + 1] === 'kar' || tk[k + 1] === 'कर')) k++
      const mins = num(tk[k + 1])
      if ((next.startsWith('baj') || next.startsWith('बज')) && mins != null && MIN_UNIT.has(tk[k + 2])) { minutes += mins; k += 2 }
      if ((tk[k + 1] === 'am' || tk[k + 1] === 'pm')) { ampm = tk[k + 1] as 'am' | 'pm'; k++ }
    }
    const after = roleAfter(k + 1)
    const bare = !unit && !hm
    // a bare number is a time only where the words around it make it one ("2 se 3 baje tak", "from 2 to 3")
    if (bare && !(after || roleBefore() || (RANGE.has(tk[k + 1]) && tk.slice(k + 2).some((x) => CLOCK_UNIT.has(x))))) continue
    if (bare && (HEAT.has(tk[k + 1]) || MORE.has(tk[k + 1]))) continue
    const role = after ?? roleBefore() ?? (RANGE.has(tk[k + 1]) ? 'from' : null)
    items.push({ kind: 'clock', h: Math.floor(value), m: Math.round((value % 1) * 60) + minutes, ampm, role, at: i })
    mark(after ? k + 1 : k)
    i = after ? k + 1 : k
  }
  return { items, used, now: nowSaid }
}

/** A clock time on the plan's day: the candidate (either side of noon, today or past midnight) that the rule
 *  picks, or null when none falls inside the day. */
function place(c: Extract<Item, { kind: 'clock' }>, ctx: ParseContext, after: number | null): number | null {
  let hours: number[]
  const h = c.h % 24
  if (c.ampm === 'am') hours = [h % 12]
  else if (c.ampm === 'pm') hours = [(h % 12) + 12]
  else if (c.ampm === 'night') hours = h >= 7 && h < 12 ? [h + 12] : [h % 12]
  else hours = h > 12 || h === 0 ? [h] : h === 12 ? [12, 0] : [h, h + 12]
  const [lo, hi] = ctx.window
  const cands = hours.flatMap((x) => [x * 60 + c.m, x * 60 + c.m + 1440]).filter((m) => m >= lo && m <= hi)
  if (after != null) {
    const later = cands.filter((m) => m > after).sort((a, b) => a - b)
    return later[0] ?? null
  }
  if (!cands.length) return null
  return cands.sort((a, b) => Math.abs(a - ctx.now) - Math.abs(b - ctx.now) || a - b)[0]
}

const hhmm = (m: number) => `${String(Math.floor(((m % 1440) + 1440) % 1440 / 60)).padStart(2, '0')}:${String(((m % 60) + 60) % 60).padStart(2, '0')}`

// ---------------------------------------------------------------- the change
export function parseChange(text: string, ctx: ParseContext): Parsed {
  const tk = tokens(text)
  if (!tk.length) return { ok: false, reason: 'empty' }
  const has = (s: Set<string>) => tk.some((w) => s.has(w))
  const kinds: ChangeKind[] = []
  const furnaceSaid = has(FURNACE)
  if (furnaceSaid && has(DOWN)) kinds.push('furnace_down')
  if (has(LINE) && has(STOP)) kinds.push('mould_line_stop')
  if ((has(POWER) && has(GONE)) || has(POWER_ALONE) || /power\s+cut|load\s+shedding|light\s+chali/.test(tk.join(' '))) kinds.push('power_cut')
  if (has(HEAT) && (has(MORE) || /\b\d+\s+more\b/.test(tk.join(' ')))) kinds.push('extra_heats')
  // "furnace B band, line bhi" is two changes; "line" that is the power line, or a furnace named with a power cut, too
  if (kinds.length > 1) return { ok: false, reason: 'two_kinds' }
  if (!kinds.length) return { ok: false, reason: 'unclear' }
  const kind = kinds[0]
  const missing: Field[] = []

  if (kind === 'extra_heats') {
    const at = tk.findIndex((w) => HEAT.has(w))
    let n: number | null = null
    for (const d of [-1, -2, 1, 2, -3]) {       // the number next to "heat": "do heat aur", "2 more heats", "heat aur do"
      const v = num(tk[at + d])
      if (v != null) { n = v; break }
    }
    if (n == null && tk.includes('another')) n = 1
    if (n == null || n < 1 || n > 6) missing.push('n')
    return { ok: true, kind, ...(n != null && n >= 1 && n <= 6 ? { n } : {}), missing }
  }

  let furnace: string | undefined
  const letters = new Set<number>()
  if (kind === 'furnace_down') {
    const named = new Set<string>()
    const timeWord = (w: string | undefined) => w != null && (HOUR_UNIT.has(w) || MIN_UNIT.has(w) || CLOCK_UNIT.has(w))
    const letter = (k: number, after: boolean) => {
      const w = tk[k]
      if (w == null) return
      // after the word, or before it ("B furnace"); never English's article ("a furnace tripped")
      if (LETTER[w] && (after || w !== 'a')) { named.add(LETTER[w]); letters.add(k); return }
      const s = SOUNDS[w]
      if (after && s && ctx.furnaces.includes(s) && !(TWENTY.has(w) && timeWord(tk[k + 1]))) { named.add(s); letters.add(k) }
    }
    tk.forEach((w, i) => { if (FURNACE.has(w)) { letter(i + 1, true); letter(i - 1, false) } })
    if (named.size === 1 && ctx.furnaces.includes([...named][0])) furnace = [...named][0]
    else if (named.size === 0 && ctx.furnaces.length === 1) furnace = ctx.furnaces[0]       // the unit's only furnace
    else missing.push('furnace')
  }

  const { items } = timeItems(tk, letters)
  const clocks = items.filter((x): x is Extract<Item, { kind: 'clock' }> => x.kind === 'clock')
  const lengths = items.filter((x): x is Extract<Item, { kind: 'length' }> => x.kind === 'length')
  const offset = lengths.find((x) => x.role === 'offset')
  const length = lengths.find((x) => x.role !== 'offset')
  let fromC = clocks.find((c) => c.role === 'from')
  let untilC = clocks.find((c) => c.role === 'until')
  const loose = clocks.filter((c) => c.role === null)
  if (!fromC && !untilC && loose.length >= 2) { fromC = loose[0]; untilC = loose[1] } else if (!fromC && loose.length && !offset) fromC = loose[0]          // "3 baje light gayi": it went at 3
  else if (!untilC && loose.length) untilC = loose[0]
  if (clocks.length > 2 || lengths.length > 2) return { ok: false, reason: 'unclear' }

  let from: number | null = offset ? ctx.now + offset.minutes : fromC ? place(fromC, ctx, null) : ctx.now
  if (from != null && (from < ctx.window[0] || from > ctx.window[1])) from = null
  let until: number | null = null
  if (untilC) until = place(untilC, ctx, from ?? ctx.now)
  else if (length && from != null) until = from + length.minutes
  if (until != null && until > ctx.window[1]) until = null
  if (from == null) missing.push('from')
  if (until == null) missing.push('until')
  return { ok: true, kind, ...(furnace ? { furnace } : {}), ...(from != null ? { from: hhmm(from) } : {}),
           ...(until != null ? { until: hhmm(until) } : {}), missing }
}

/** Chrome's n-best list (maxAlternatives): its second or third guess often has the furnace letter right when the
 *  first heard "beast". The first alternative that reads as a change with nothing to ask for wins; failing that, the
 *  change with the fewest fields to ask for, the earlier guess winning ties; when none is a change, the first guess
 *  and its refusal. The screen shows the transcript it used. */
export function pickAlternative(alts: string[], ctx: ParseContext): { text: string; parsed: Parsed; index: number } {
  const read = alts.map((text, index) => ({ text, index, parsed: parseChange(text, ctx) }))
  const rank = (p: Parsed) => (p.ok ? p.missing.length : Infinity)
  const best = read.reduce<(typeof read)[number] | null>((b, x) => (b == null || rank(x.parsed) < rank(b.parsed) ? x : b), null)
  return best && rank(best.parsed) < Infinity ? best : read[0] ?? { text: '', index: 0, parsed: parseChange('', ctx) }
}
