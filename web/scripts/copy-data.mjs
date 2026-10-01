// Copy the simulator output into the app so the build is self-contained.
// If the host only checked out web/, keep the committed copy in src/data/.
import { copyFileSync, existsSync } from 'node:fs'
const src = new URL('../../data/results.json', import.meta.url)
if (existsSync(src)) {
  copyFileSync(src, new URL('../src/data/results.json', import.meta.url))
  console.log('copied data/results.json')
} else {
  console.log('data/results.json not found; using committed src/data/results.json')
}
