// The first dashboard's views call t(section, key); their strings now live in
// locales/<lang>/demo.ts, so a key is 'demo.<section>.<key>'.
import { useI18n as useShell } from '../../shell/i18n'

export function useI18n() {
  const { t, lang, setLang } = useShell()
  return { lang, setLang, t: (section: string, key: string, vars?: Record<string, string | number>) => t(`demo.${section}.${key}`, vars) }
}
