// The row 6 API (FastAPI). Paths and bodies follow web/src/api/openapi.json.
import { dateFor, staticResults, type Api, type Id } from './client'
import { ApiError } from './types'

/** onExpired: the server said the token is no longer good (401): sign the user out. */
export function httpApi(base: string, token: () => string | null, onExpired?: () => void): Api {
  const root = base.replace(/\/$/, '')

  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {}
    const tk = token()
    if (tk) headers.Authorization = `Bearer ${tk}`
    let payload: BodyInit | undefined
    if (body instanceof FormData) payload = body
    else if (body !== undefined) {
      headers['Content-Type'] = 'application/json'
      payload = JSON.stringify(body)
    }
    let res: Response
    try {
      res = await fetch(`${root}${path}`, { method, headers, body: payload })
    } catch {
      throw new ApiError('network', 'The server could not be reached.')
    }
    if (!res.ok) {
      let code = `http_${res.status}`
      let msg = res.statusText
      try {
        const j = await res.json()
        code = j.code ?? code
        // FastAPI validation errors are a list of {loc, msg}: say them in words
        msg = typeof j.detail === 'string' ? j.detail
          : Array.isArray(j.detail) ? j.detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`).join('; ')
          : j.message ?? JSON.stringify(j.detail ?? msg)
      } catch { /* not JSON */ }
      if (res.status === 401 && tk) {
        onExpired?.()
        throw new ApiError('expired', msg, 401)
      }
      if (res.status === 429) {
        throw new ApiError('busy', msg, 429, Number(res.headers.get('Retry-After')) || undefined)
      }
      throw new ApiError(code, msg, res.status)
    }
    return res.status === 204 ? (undefined as T) : res.json()
  }

  const u = (id: Id) => `/units/${encodeURIComponent(String(id))}`
  const p = (id: Id) => `/plans/${encodeURIComponent(String(id))}`
  const s = (t: string) => `/share/${encodeURIComponent(t)}`
  return {
    mode: 'http',
    auth: {
      login: (username, password) => call('POST', '/auth/login', { username, password }),
      logout: async () => { /* stateless bearer token: the client forgets it */ },
    },
    units: {
      list: () => call('GET', '/units'),
      get: (id) => call('GET', u(id)),
      create: (form) => call('POST', '/units', form),
      bills: {
        list: (id) => call('GET', `${u(id)}/bills`),
        upload: (id, pdf, extra) => {
          const fd = new FormData()
          fd.append('file', pdf)
          if (extra?.tonnage != null) fd.append('tonnage', String(extra.tonnage))
          if (extra?.operating_days != null) fd.append('operating_days', String(extra.operating_days))
          return call('POST', `${u(id)}/bills/pdf`, fd)
        },
        add: (id, entry) => call('POST', `${u(id)}/bills`, entry),
        scan: (files) => {
          const fd = new FormData()
          for (const f of files) fd.append('files', f)
          return call('POST', '/bills/scan', fd)
        },
        scanStatus: (scanId) => call('GET', `/bills/scan/${encodeURIComponent(scanId)}`),
        storeScan: (id, scanId, extra) => {
          const fd = new FormData()
          if (extra?.tonnage != null) fd.append('tonnage', String(extra.tonnage))
          if (extra?.operating_days != null) fd.append('operating_days', String(extra.operating_days))
          return call('POST', `${u(id)}/bills/scan/${encodeURIComponent(scanId)}`, fd)
        },
        patch: (id, billId, body) => call('PATCH', `${u(id)}/bills/${encodeURIComponent(String(billId))}`, body),
      },
      meter: (id, csv, stamp = 'end') => {
        const fd = new FormData()
        fd.append('file', csv)
        fd.append('stamp', stamp)
        return call('POST', `${u(id)}/meter`, fd)
      },
      calibrate: (id) => call('POST', `${u(id)}/calibrate`, {}),
      calibration: (id) => call('GET', `${u(id)}/calibration`),
      mv: (id) => call('GET', `${u(id)}/mv`),
      // the API needs a month: without one, the latest bill's
      savings: async (id, month) => {
        let m = month
        if (!m) {
          const bills = await call<Array<{ month: string }>>('GET', `${u(id)}/bills`)
          m = bills.map((b) => b.month).sort().at(-1)
          if (!m) throw new ApiError('no_bills', 'This unit has no bill yet.', 404)
        }
        return call('GET', `${u(id)}/savings?month=${encodeURIComponent(m)}`)
      },
      audit: (id) => call('GET', `${u(id)}/audit`),
      heats: (id, q) => {
        const qs = new URLSearchParams(Object.entries(q ?? {}).filter(([, v]) => v) as [string, string][]).toString()
        return call('GET', `${u(id)}/heats${qs ? `?${qs}` : ''}`)
      },
    },
    tariffs: { list: () => call('GET', '/tariffs') },
    plans: {
      create: (unit, body) => call('POST', `${u(unit)}/plans`, body),
      forDay: (unit, day) => call('POST', `${u(unit)}/plans`, { date: dateFor(day), inputs: {} }),
      get: (id) => call('GET', p(id)),
      replan: (id, body) => call('POST', `${p(id)}/replan`, body),
      tap: (id, body) => call('POST', `${p(id)}/taps`, body),
    },
    share: {
      get: (t) => call('GET', s(t)),
      plan: (t, body) => call('POST', `${s(t)}/plans`, body),
      replan: (t, id, body) => call('POST', `${s(t)}/plans/${encodeURIComponent(String(id))}/replan`, body),
      tap: (t, id, body) => call('POST', `${s(t)}/plans/${encodeURIComponent(String(id))}/taps`, body),
    },
    rig: {
      state: () => call('GET', '/rig/state'),
      registers: () => call('GET', '/rig/registers'),
      fault: (body) => call('POST', '/rig/fault', body),
    },
    whatif: (body) => call('POST', '/whatif', body),
    results: () => staticResults(),
    fleet: () => call('GET', '/fleet'),
    cluster: () => call('GET', '/cluster'),
    pilot: () => call('GET', '/pilot'),
  }
}
