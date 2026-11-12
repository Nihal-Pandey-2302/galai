// The live step's meter: `galai rig --scenario demo` at 20x. The rig places the scripted overrun
// from the day's plan (the first heat due beside another furnace's whose alert can wait), so its
// time moves when the plan does. The rig is booted once to read that cue, then started 15 minutes of
// day before it (about 45 s at 20x), so the demand alert is live while the screen is open
// (it stays up about 45 s). Stopped afterwards (this process's own child only).
import { spawn, type ChildProcess } from 'node:child_process'
import { E2E } from './env'

export interface Rig { proc: ChildProcess; stop: () => Promise<void> }

const LEAD_MIN = 15                                       // day minutes between the start and the cue: one slot (the rig
                                                         // starts on a 15-minute slot, and the cue falls on one)

function spawnRig(start: string): Rig {
  const proc = spawn('uv', ['run', 'galai', 'rig', '--scenario', 'demo', '--start', start, '--speed', '20',
    '--http', String(E2E.rigHttp), '--port', String(E2E.rigModbus), '--out', `${E2E.tmp}/rig`],
  { cwd: E2E.sim, stdio: 'ignore', detached: true })     // its own process group: uv and the python it starts
  const group = (sig: NodeJS.Signals) => { try { process.kill(-proc.pid!, sig) } catch { /* already gone */ } }
  const stop = () => new Promise<void>((resolve) => {
    if (proc.exitCode !== null) { group('SIGTERM'); return resolve() }
    proc.once('exit', () => resolve())
    group('SIGTERM')
    setTimeout(() => group('SIGKILL'), 5000)
  })
  return { proc, stop }
}

/** Polls the rig's state until `ok` holds; null after `seconds`. */
async function poll<V>(seconds: number, ok: (s: Record<string, unknown>) => V | undefined): Promise<V | null> {
  for (let i = 0; i < seconds; i++) {
    try {
      const v = ok(await (await fetch(`${E2E.rig}/state`)).json())
      if (v !== undefined) return v
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 1000))
  }
  return null
}

const minus = (hhmm: string, min: number) => {
  const t = (Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5)) - min + 1440) % 1440
  return `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`
}

export async function startRig(): Promise<Rig> {
  try {                                                  // a rig left on the port by an earlier run would answer instead
    await fetch(`${E2E.rig}/state`)
    throw new Error(`port ${E2E.rigHttp} is taken by another rig: stop it first`)
  } catch (e) { if (e instanceof Error && e.message.startsWith('port')) throw e }
  const probe = spawnRig('06:00')                        // only to read where the rig places today's overrun
  const due = await poll(60, (s) => (s.scenario as { overrun?: { due?: string } } | undefined)?.overrun?.due)
  await probe.stop()
  if (!due) throw new Error('the demo rig did not report its overrun cue')
  for (let i = 0; i < 15; i++) {                         // the probe's ports free before the rig takes them
    try { await fetch(`${E2E.rig}/state`) } catch { break }
    await new Promise((r) => setTimeout(r, 1000))
  }
  const rig = spawnRig(minus(due, LEAD_MIN))
  if (await poll(120, (s) => (s.md_alert ? true : undefined))) return rig   // the overrun heat is due beside the other furnace's
  await rig.stop()
  throw new Error(`the demo rig never raised its demand alert (cue ${due})`)
}
