// The frame around every screen: the header (main menu, language, account), the demo's one line,
// and inside a unit its tabs in four groups. On a desktop the groups sit in a bar under the header;
// on a phone the header is one row (the menu behind a button), the unit's name and a four-part
// switch open the page, and the chosen group's tabs stay at the bottom of the screen.
import { Fragment, useState } from 'react'
import { useLoad, useUnit } from './data'
import { LANGS, useI18n, type Lang } from './i18n'
import { shortName, unitName } from './names'
import { allowed, TOP_MENU, UNIT_GROUPS, type GroupKey } from './nav'
import { fill, match, navigate, useHash } from './router'
import { useSession } from './session'
import { ProvChip } from './ui'
import type { UnitSummary } from './api/types'

/** The header: brand, main menu, language and account. `bare` (share links) keeps brand and language. */
export function TopBar({ bare = false }: { bare?: boolean }) {
  const { t, lang, setLang } = useI18n()
  const { role, session, logout, api } = useSession()
  const { path } = useHash()
  // the phone menu stays open only on the screen it was opened on: following a link closes it
  const [openOn, setOpenOn] = useState<string | null>(null)
  const open = openOn === path
  // the static demo opens a signed-in screen as the demo auditor, as the tour's links do
  const demoAs = api.mode === 'mock' && !session ? '?as=auditor' : ''
  const account = session
    ? <button type="button" className="g-btn g-btn-quiet g-btn-small" onClick={() => { logout(); navigate('/login') }}>{t('app.signOut')}</button>
    : <a className="g-btn g-btn-quiet g-btn-small" href="#/login">{t('auth.signIn')}</a>
  return (
    <header className="g-top">
      <div className="g-top-inner">
        <a className="g-brand" href="#/">Gal<i>ai</i></a>
        {!bare && (
          <nav id="g-menu" className="g-nav" data-open={open || undefined} aria-label={t('app.menu')}>
            {TOP_MENU.map((it) => {
              if (it.href) return <a key={it.key} href={it.href} target="_blank" rel="noreferrer">{t(it.key)}</a>
              const m = match(it.path!)
              if (!m) return null
              const href = `#${it.path}${allowed(m.route, role) ? '' : demoAs}`
              return <a key={it.key} href={href} aria-current={path === it.path ? 'page' : undefined}>{t(it.key)}</a>
            })}
            <span className="g-nav-account">{account}</span>
          </nav>
        )}
        <div className="g-top-right">
          {bare && api.mode === 'mock' && <a className="g-top-home" href="#/">{t('app.demoHome')}</a>}
          <label className="g-sr" htmlFor="g-lang">{t('app.language')}</label>
          <select id="g-lang" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
            {(Object.keys(LANGS) as Lang[]).map((l) => <option key={l} value={l} lang={l}>{LANGS[l]}</option>)}
          </select>
          {!bare && <span className="g-account">{account}</span>}
          {!bare && (
            <button type="button" className="g-menu-btn" aria-expanded={open} aria-controls="g-menu" onClick={() => setOpenOn(open ? null : path)}>
              <span aria-hidden="true">☰</span><span className="g-sr">{t('app.menuButton')}</span>
            </button>
          )}
        </div>
      </div>
    </header>
  )
}

interface Tab { key: string; href: string }
interface Group { key: GroupKey; tabs: Tab[] }

/** The unit's tabs the viewer may open, by group, with the group the current screen is in. */
function useGroups(params: Record<string, string>): { groups: Group[]; active: Group | null } {
  const { role } = useSession()
  const { path } = useHash()
  const groups = UNIT_GROUPS.map((g) => ({
    key: g.key,
    tabs: g.tabs.flatMap((tab) => {
      const href = fill(tab.path, params)
      const m = match(href)
      return m && allowed(m.route, role) ? [{ key: tab.key, href }] : []
    }),
  })).filter((g) => g.tabs.length > 0)
  return { groups, active: groups.find((g) => g.tabs.some((x) => x.href === path)) ?? null }
}

/** The unit's short name as a switcher: the same screen on another unit. */
function UnitSwitch({ params, id }: { params: Record<string, string>; id: string }) {
  const { t } = useI18n()
  const { api } = useSession()
  const { path } = useHash()
  const list = useLoad(() => api.units.list(), [api])
  const unit = useUnit(params.unit)
  const cur = params.unit
  const byId = /^\d+$/.test(cur)                       // keep the link's own form: '/u/1' or '/u/kolhapur_medium'
  const val = (u: { id: number; fleet_key?: string | null }) => (byId ? String(u.id) : (u.fleet_key ?? String(u.id)))
  const here = unit.data
  const units: Pick<UnitSummary, 'id' | 'name' | 'fleet_key'>[] = list.data ?? (here ? [here] : [])
  const options = here && !units.some((u) => val(u) === cur) ? [here, ...units] : units
  const pattern = match(path)?.route.path
  return (
    <div className="g-unitname">
      <label className="g-sr" htmlFor={`g-unit-${id}`}>{t('app.unitSwitch')}</label>
      <select id={`g-unit-${id}`} value={cur} onChange={(e) => { if (pattern) navigate(fill(pattern, { ...params, unit: e.target.value })) }}>
        {!options.some((u) => val(u) === cur) && <option value={cur}>{cur}</option>}
        {options.map((u) => <option key={u.id} value={val(u)}>{shortName(unitName(t, u.fleet_key, u.name))}</option>)}
      </select>
      {here?.synthetic && <ProvChip kind="synthetic" />}
    </div>
  )
}

/** Desktop: the unit's name and its tabs in four labelled groups, under the header. */
export function UnitBar({ params }: { params: Record<string, string> }) {
  const { t } = useI18n()
  const { path } = useHash()
  const { groups } = useGroups(params)
  if (!groups.length) return null
  return (
    <nav className="g-unitbar" aria-label={t('app.unitMenu')}>
      <div className="g-unitbar-in">
        <UnitSwitch params={params} id="bar" />
        <div className="g-groups">
          {groups.map((g) => (
            <div className="g-group" key={g.key}>
              <span className="g-group-name">{t(`app.group.${g.key}`)}</span>
              <div>
                {g.tabs.map((tab) => <a key={tab.href} href={`#${tab.href}`} aria-current={path === tab.href ? 'page' : undefined}>{t(tab.key)}</a>)}
              </div>
            </div>
          ))}
        </div>
      </div>
    </nav>
  )
}

/** Phone: the unit's name and the four-part switch open the page (UnitPhoneNav); the chosen group's tabs stay
 *  at the bottom of the screen (UnitTabBar), rendered after the page so the keyboard reaches the page first. */
export function UnitPhoneNav({ params }: { params: Record<string, string> }) {
  const { t } = useI18n()
  const { groups, active } = useGroups(params)
  if (!groups.length) return null
  return (
    <>
      <div className="g-unithead">
        <UnitSwitch params={params} id="phone" />
        <nav className="g-seg4" aria-label={t('app.unitMenu')} style={{ gridTemplateColumns: `repeat(${groups.length}, minmax(0, 1fr))` }}>
          {groups.map((g) => (
            <a key={g.key} href={`#${g.tabs[0].href}`} aria-current={active?.key === g.key ? 'true' : undefined}>{t(`app.group.${g.key}`)}</a>
          ))}
        </nav>
      </div>
    </>
  )
}

export function UnitTabBar({ params }: { params: Record<string, string> }) {
  const { t } = useI18n()
  const { path } = useHash()
  const { active } = useGroups(params)
  return (
    <>
      {active && (
        <nav className="g-tabbar" aria-label={t(`app.group.${active.key}`)} style={{ gridTemplateColumns: `repeat(${active.tabs.length}, minmax(0, 1fr))` }}>
          {active.tabs.map((tab) => (
            <Fragment key={tab.href}><a href={`#${tab.href}`} aria-current={path === tab.href ? 'page' : undefined}>{t(tab.key)}</a></Fragment>
          ))}
        </nav>
      )}
    </>
  )
}
