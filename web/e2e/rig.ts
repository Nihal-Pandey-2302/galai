// The live step's meter: `galai rig --scenario demo` at 20x from 09:44 (it first replays the
// morning, so the alert comes about 50 s after start and stays up about 45 s), started just before the
// scripted overrun so the demand alert is live while the screen is open, and
// stopped afterwards (this process's own child only).
import { spawn, type ChildProcess } from 'node:child_process'
import { E2E } from './env'

export interface Rig { proc: ChildProcess; stop: () => Promise<void> }

export async function startRig(): Promise<Rig> {
  const proc = spawn('uv', ['run', 'galai', 'rig', '--scenario', 'demo', '--start', '09:44', '--speed', '20',
    '--http', String(E2E.rigHttp), '--port', String(E2E.rigModbus), '--out', `${E2E.tmp}/rig`],
  { cwd: E2E.sim, stdio: 'ignore', detached: true })     // its own process group: uv and the python it starts
  const group = (sig: NodeJS.Signals) => { try { process.kill(-proc.pid!, sig) } catch { /* already gone */ } }
  const stop = () => new Promise<void>((resolve) => {
    if (proc.exitCode !== null) { group('SIGTERM'); return resolve() }
    proc.once('exit', () => resolve())
    group('SIGTERM')
    setTimeout(() => group('SIGKILL'), 5000)
  })
  try {                                                  // a rig left on the port by an earlier run would answer instead
    await fetch(`${E2E.rig}/state`)
    await stop()
    throw new Error(`port ${E2E.rigHttp} is taken by another rig: stop it first`)
  } catch (e) { if (e instanceof Error && e.message.startsWith('port')) throw e }
  for (let i = 0; i < 120; i++) {
    try {
      const s = await (await fetch(`${E2E.rig}/state`)).json()
      if (s.md_alert) return { proc, stop }          // the overrun heat is due beside the other furnace's
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 1000))
  }
  await stop()
  throw new Error('the demo rig never raised its demand alert')
}
