// Helpers for the bill reader screens (Reader.tsx): field names, and following a scan to its result.
import { useEffect, useRef, useState } from 'react'
import type { ScanOut } from '../../../shell/api/types'
import { DICTS, type T } from '../../../shell/i18n'
import { useApi } from '../../../shell/session'

/** A bill field's name for the owner: zone units by zone letter, else the bill screen's names. */
export function fieldName(t: T, path: string): string {
  const [head, tail] = path.split('.')
  if (head === 'zone_units' && tail) return t('bill.reader.zoneUnits', { zone: tail })
  if (head === 'charges' && tail && DICTS.en[`bill.line.${tail}`] !== undefined) return t(`bill.line.${tail}`)
  const key = `bill.reader.field.${path.replace(/\./g, '_')}`
  return DICTS.en[key] !== undefined ? t(key) : path
}

/** Scan and wait for the result, reporting progress (no React state: the wizard uses it too). */
export async function scanAndWait(api: ReturnType<typeof useApi>, files: File[], onProgress: (s: ScanOut) => void,
  alive: () => boolean = () => true): Promise<ScanOut> {
  let s = await api.units.bills.scan(files)
  onProgress(s)
  while (s.status === 'reading' && alive()) {
    await new Promise((r) => setTimeout(r, 1000))
    s = await api.units.bills.scanStatus(s.id)
    if (alive()) onProgress(s)
  }
  return s
}

/** Start a scan and follow it: "reading page 2 of 3", then the result. */
export function useScan() {
  const api = useApi()
  const [scan, setScan] = useState<ScanOut | null>(null)
  const [err, setErr] = useState<unknown>(null)
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])
  async function start(files: File[]): Promise<ScanOut | null> {
    setErr(null)
    setScan(null)
    try {
      return await scanAndWait(api, files, setScan, () => alive.current)
    } catch (e) { setErr(e); return null }
  }
  return { scan, err, start, reset: () => { setScan(null); setErr(null) } }
}

