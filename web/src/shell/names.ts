// Names that come from the data files, shown through the locales where a locale has them.
// Every lookup falls back to the data's own text, so a unit, grade or field the locales
// do not know (a unit someone onboarded, a new tariff zone) still reads as the data says.
import { DICTS, type T } from './i18n'

const has = (key: string) => key in DICTS.en

/** The locale's string for `key`, or `fallback` when no locale has that key. */
export const tOr = (t: T, key: string, fallback: string): string => (has(key) ? t(key) : fallback)

/** A unit's display name: the locale's name for a fleet unit (`common.unitName.<fleet key>`),
 *  else the data name. "(synthetic)" is dropped: the synthetic badge beside the name says it. */
export const unitName = (t: T, fleetKey: string | null | undefined, name: string): string =>
  fleetKey ? tOr(t, `common.unitName.${fleetKey}`, stripSynthetic(name)) : stripSynthetic(name)

/** A cluster's name through `wizard.cluster.<place>`, each place of a joined name ("Kolhapur-Sangli") on its
 *  own, else as the data names it. */
export const clusterName = (t: T, cluster: string | null | undefined): string =>
  (cluster ?? '').split('-').map((p) => tOr(t, `wizard.cluster.${p}`, p)).join('-')

/** The name before its first comma ("Kolhapur medium unit"), for charts and short lists. */
export const shortName = (name: string): string => name.split(',')[0]

export const stripSynthetic = (name: string): string => name.replace(/ \(synthetic\)$/, '')

/** A grade's name ("Grey iron") through `common.grade.<grey_iron>`, else as the profile names it. */
export const gradeName = (t: T, grade: string): string =>
  tOr(t, `common.grade.${grade.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_')}`, grade)

/** Zone letters stay as printed (A to D); other tariffs' zone ids are translated where the
 *  locales name them (`common.zone.<id>`), else shown as the tariff calls them. */
export function zoneName(t: T, zone: string): string {
  return /^[A-Z]$/.test(zone) ? zone : tOr(t, `common.zone.${zone}`, zone)
}
