// The Schneider product class a finding maps to, from docs/schneider_classes.json (copied into
// src/data by `npm run data`). The wording lives in the locales and says "class": Galai names the
// kind of product a shop could buy and connects to none of them. The link is the row's first public source.
import type { T } from '../../shell'
import { classRow, type ClassId } from './classes'

export function SchneiderClass({ id, t }: { id: ClassId; t: T }) {
  const row = classRow(id)
  if (!row) return null
  return (
    <p className="r9-muted r9-class" data-class={id}>
      {t('auditor.schneider.lead')} {t(`auditor.schneider.${id}`)}. {t('auditor.schneider.note')}{' '}
      <a href={row.citations[0].url} target="_blank" rel="noreferrer">{t('auditor.schneider.source')}</a>
    </p>
  )
}
