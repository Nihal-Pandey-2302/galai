import { useState } from 'react'
import type { Share } from './api'
import { shareUrl, waLink } from './paths'
import { unitName, useI18n } from '../../shell'

export function ShareButtons({ share, day }: { share: Share; day: 'today' | 'tomorrow' }) {
  const { t } = useI18n()
  const [copied, setCopied] = useState(false)
  const d = day === 'today' ? share.today : share.tomorrow
  if (!d) return null
  const first = [...d.plan.heats].sort((a, b) => a.first_slot - b.first_slot)[0]
  const url = shareUrl(share.token, day)
  const text = t('supervisor.share.text', { unit: unitName(t, share.unit.key, share.unit.name), day: d.plan.date ?? t(`supervisor.day.${day}`), first: first ? first.first : '-', url })
  const copy = async () => {
    try { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { /* no clipboard: the WhatsApp link still works */ }
  }
  return (
    <>
      <a className="btn sv-wa" href={waLink(text)} target="_blank" rel="noopener noreferrer">{t('supervisor.share.button')}</a>
      <button type="button" className="btn" onClick={copy}>{copied ? t('supervisor.share.copied') : t('supervisor.share.copy')}</button>
    </>
  )
}
