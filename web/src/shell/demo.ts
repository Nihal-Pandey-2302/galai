// The static demo's data: web/public/demo, written by `galai demo-data` (row 10a)
// and copied into the build by Vite. Everything in it was computed by the model
// beforehand; screens that show it say so ("Precomputed demo").
//   index.json        dates, units, the scripted faults
//   units/<key>.json  unit, today's and tomorrow's plans (PlanOut), re-plans for the
//                     scripted faults, the scripted day's MD alerts
//   units/<key>.<kind>.json  a labelled what-if of the unit's plans (units/<key>.json what_ifs)
//   bill_check.json   the public MSEDCL bills checked line by line; units/<key>.mv.json savings reports
//   rig/<key>.json    the scripted meter day, one frame per simulated 15 min
//   pilot.json        the simulated pilot (P17) as GET /pilot, when it has run

/** The public repository. */
export const REPO = 'https://github.com/Nihal-Pandey-2302/galai'
/** The demo video (YouTube). */
export const VIDEO = 'https://youtu.be/N5JG1GZEt2I'
/** Where the live system's run instructions are. */
export const RUN_LOCALLY = `${REPO}/blob/main/deploy/README.md#2-the-full-live-system-locally`
/** The repository's docs folder (the method behind every figure: METHODOLOGY.md, VALIDATION.md). */
export const DOCS = `${REPO}/blob/main/docs`

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>

export interface DemoIndex {
  precomputed: true
  date_today: string
  date_tomorrow: string
  /** fleet key -> the unit's files, in the fleet's order (heats: the measured day, once `galai demo-data` has written it) */
  units: Record<string, { name: string; file: string; rig?: string; heats?: string | null; [k: string]: unknown }>
  faults: Array<{ kind: 'furnace_trip' | 'power_cut' | 'mould_line_stop'; at: string; minutes: number }>
  /** the simulated pilot's file (P17), null until `galai pilot` has run */
  pilot?: string | null
  /** the public bills checked line by line (s18) */
  bill_check?: string
  /** units with a savings verification report: fleet key -> file (s18) */
  mv?: Record<string, string>
}

export interface DemoReplan { fault: 'furnace_trip' | 'power_cut' | 'mould_line_stop'; now: string; minutes: number; change: Json; plan: Json | null; error?: string }
export interface DemoUnit { date: string; unit: Json; today: Json; tomorrow: Json; replans: DemoReplan[]; md_alerts: Json[]; what_ifs?: DemoWhatIfRef[] }
/** A labelled what-if beside a unit's plans (P16): the same unit with something added, e.g. the
 *  recommended rooftop solar. Never a change to the unit itself; the default view stays the unit as is. */
export interface DemoWhatIfRef { kind: 'solar'; kwp: number; arrangement: 'btm_zero_export' | 'net_metering'; site?: string; file: string }
export interface DemoWhatIf { date: string; unit: Json; today: Json | null; tomorrow: Json | null; what_if: Json }
export interface DemoRig {
  label: string
  scenario: Json | null
  unit: string
  date: string
  frame_every_min: number
  register_table: Json[]
  plans: Json[]
  md_alerts: Json[]
  frames: Array<{ state: Json; registers: Array<[number[], number | string | null]> }>
}

const cache = new Map<string, Promise<unknown>>()
function load<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    cache.set(path, fetch(`${import.meta.env.BASE_URL}demo/${path}`).then((r) => {
      if (!r.ok) throw new Error(`demo/${path}: ${r.status}`)
      return r.json()
    }).catch((e) => { cache.delete(path); throw e }))
  }
  return cache.get(path) as Promise<T>
}

export const demoIndex = () => load<DemoIndex>('index.json')
export const demoUnit = (key: string) => load<DemoUnit>(`units/${key}.json`)
/** The public MSEDCL bills, every line against the engine's (s18, /demo/bill). */
export const demoBillCheck = () => demoIndex().then((i) => load<Json>(i.bill_check ?? 'bill_check.json'))
/** The bill reader on public bills and inputs made from their pages, recorded SIE responses (row X2, /demo/bill). */
export const demoBillReader = () => load<Json>('bill_reader.json')
/** A unit's savings verification report, or null where the demo has none (s18, /u/:unit/mv). */
export const demoMv = (key: string) => demoIndex().then((i) => (i.mv?.[key] ? load<Json>(i.mv[key]) : null))
export const demoWhatIf = (file: string) => load<DemoWhatIf>(file)
export const demoRig = (key: string) => load<DemoRig>(`rig/${key}.json`)
export const demoPilot = (file: string) => load<Json>(file)
/** One day of measured heats (P10): GET /units/{id}/heats?date= for the demo date */
export const demoHeats = (key: string) => load<Json>(`heats/${key}.json`)

/** Playback: 2 s of real time per recorded frame (15 simulated minutes), 8 s on a frame where
 * something happens (a demand alert, a fault, a re-plan) so it can be read. The day starts two
 * frames before its first demand alert and loops. */
export const PLAYBACK_S = 2
export const EVENT_S = 8

function eventful(rig: DemoRig, i: number): boolean {
  const s = rig.frames[i].state, p = i > 0 ? rig.frames[i - 1].state : null
  return !!s.md_alert || (s.faults?.length ?? 0) > (p?.faults?.length ?? 0) || (s.replans?.length ?? 0) > (p?.replans?.length ?? 0)
}

const started = new Map<string, number>()
export function frameIndex(rig: DemoRig, now = Date.now()): number {
  const n = rig.frames.length
  const firstAlert = rig.frames.findIndex((f) => f.state.md_alert)
  const from = firstAlert > 1 ? firstAlert - 2 : 0
  const order = [...Array(n).keys()].map((k) => (from + k) % n)
  const lengths = order.map((i) => (eventful(rig, i) ? EVENT_S : PLAYBACK_S) * 1000)
  const loop = lengths.reduce((a, b) => a + b, 0)
  if (!started.has(rig.unit)) started.set(rig.unit, now)
  let t = (now - started.get(rig.unit)!) % loop
  for (let k = 0; k < n; k++) {
    if (t < lengths[k]) return order[k]
    t -= lengths[k]
  }
  return order[n - 1]
}

/** A frame as GET /rig/state: the plan views put back from plans[]. */
export function rigState(rig: DemoRig, i: number): Json {
  const s = rig.frames[i].state
  const view = (x: unknown) => (typeof x === 'number' ? rig.plans[x] : x)
  return { ...s, plan_original: view(s.plan_original), plan_current: view(s.plan_current), precomputed: true }
}

/** A frame as GET /rig/registers: each register row with its raw words and decoded value. */
export function rigRegisters(rig: DemoRig, i: number): Json[] {
  return rig.register_table.map((row, j) => {
    const [words, value] = rig.frames[i].registers[j] ?? [[], null]
    return { ...row, words, value }
  })
}
