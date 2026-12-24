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
// The Schneider product classes the auditor's findings map to (hand-written, cited, in docs/).
const classes = new URL('../../docs/schneider_classes.json', import.meta.url)
if (existsSync(classes)) {
  copyFileSync(classes, new URL('../src/data/schneider_classes.json', import.meta.url))
  console.log('copied docs/schneider_classes.json')
} else {
  console.log('docs/schneider_classes.json not found; using committed src/data/schneider_classes.json')
}
