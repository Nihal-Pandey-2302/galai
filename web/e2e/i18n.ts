// The app's own strings, so every selector reads what a user in that language reads.
import { readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

type Tree = { [k: string]: string | Tree }
export type Lang = 'en' | 'hi' | 'mr'
const root = fileURLToPath(new URL('../src/locales/', import.meta.url))
const dicts: Record<string, Record<string, string>> = {}

function flatten(tree: Tree, prefix: string, out: Record<string, string>) {
  for (const [k, v] of Object.entries(tree)) {
    if (typeof v === 'string') out[`${prefix}${k}`] = v
    else flatten(v, `${prefix}${k}.`, out)
  }
}

export async function strings(lang: Lang): Promise<(key: string, vars?: Record<string, string | number>) => string> {
  if (!dicts[lang]) {
    const out: Record<string, string> = {}
    for (const l of ['en', lang]) {
      for (const f of readdirSync(root + l).filter((x) => x.endsWith('.ts'))) {
        const mod = await import(`${root}${l}/${f}`)
        flatten(mod.default, `${f.replace(/\.ts$/, '')}.`, out)
      }
    }
    dicts[lang] = out
  }
  const d = dicts[lang]
  return (key, vars) => {
    let s = d[key]
    if (s === undefined) throw new Error(`no string ${key}`)
    for (const [k, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${k}}`, String(v))
    return s
  }
}
