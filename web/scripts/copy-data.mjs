// Copy the simulator outputs into the app so the build is self-contained.
// If the host only checked out web/, keep the committed copies in src/data/.
import { copyFileSync, existsSync } from 'node:fs'
for (const name of ['results.json', 'fleet.json', 'views.json']) {
  const src = new URL(`../../data/${name}`, import.meta.url)
  if (existsSync(src)) {
    copyFileSync(src, new URL(`../src/data/${name}`, import.meta.url))
    console.log(`copied data/${name}`)
  } else if (existsSync(new URL(`../src/data/${name}`, import.meta.url))) {
    console.log(`data/${name} not found; using committed src/data/${name}`)
  } else {
    console.log(`data/${name} not found; skipped`)
  }
}
