// Sign in (owner, auditor). Supervisors use the unit's share link instead.
import { useEffect, useId, useState, type FormEvent } from 'react'
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from '../../shell/api/mock'
import { useI18n } from '../../shell/i18n'
import type { ViewProps } from '../../shell/router'
import { useApi, useSession } from '../../shell/session'
import { Button, Card, ErrorBox, KCard, Page } from '../../shell/ui'

export function Login({ query, navigate }: ViewProps) {
  const { t } = useI18n()
  const { login, session } = useSession()
  const api = useApi()
  const id = useId()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  // already signed in (another tab, a reload): carry on to where the user was going
  useEffect(() => { if (session) navigate(query.get('next') ?? '/') }, [session, query, navigate])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await login(username, password)
      navigate(query.get('next') ?? '/')
    } catch (x) { setErr(x) } finally { setBusy(false) }
  }

  // the static demo: an account signs in with one tap (its password is shown), then carries on
  async function demo(username: string) {
    setBusy(true)
    setErr(null)
    try {
      await login(username, DEMO_PASSWORD)
      navigate(query.get('next') ?? '/units')
    } catch (x) { setErr(x) } finally { setBusy(false) }
  }

  const form = (
    <Card>
      <form onSubmit={submit} className="g-form">
        <div className="g-field">
          <label htmlFor={`${id}-u`}>{t('auth.username')}</label>
          <input id={`${id}-u`} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </div>
        <div className="g-field">
          <label htmlFor={`${id}-p`}>{t('auth.password')}</label>
          <input id={`${id}-p`} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        {err !== null && <ErrorBox error={err} />}
        <Button type="submit" disabled={busy}>{busy ? t('auth.signingIn') : t('auth.signIn')}</Button>
      </form>
    </Card>
  )

  return (
    <Page title={t('auth.title')} sub={t('auth.sub')}>
      {query.get('expired') && <p className="g-warn" role="status">{t('auth.expired')}</p>}
      {api.mode === 'mock' && (
        <KCard title={t('auth.demoTitle')}>
          <p className="g-help">{t('auth.demoHelp', { password: DEMO_PASSWORD })}</p>
          <div className="g-actions">
            {Object.entries(DEMO_ACCOUNTS).map(([u, a]) => (
              <Button key={u} disabled={busy} onClick={() => { void demo(u) }}>{t(`auth.as.${a.role}`)}</Button>
            ))}
          </div>
        </KCard>
      )}
      {form}
      <p className="g-help">{t('auth.supervisorNote')}</p>
    </Page>
  )
}
