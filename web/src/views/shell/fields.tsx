// Form pieces: every question has a label, a line of help, an error, and where
// the owner may not know, an "I don't know" box that shows the default used.
import { useId, type ReactNode } from 'react'
import { useI18n } from '../../shell/i18n'
import { UNKNOWN, type Answer } from './onboarding/form'

export function Field({ label, help, error, children, id }: { label: ReactNode; help?: ReactNode; error?: string | false; children: ReactNode; id: string }) {
  return (
    <div className={`g-field${error ? ' g-field-bad' : ''}`}>
      <label htmlFor={id}>{label}</label>
      {children}
      {help && <p className="g-help" id={`${id}-help`}>{help}</p>}
      {error && <p className="g-field-error" role="alert">{error}</p>}
    </div>
  )
}

export function NumberAnswer({ label, help, value, onChange, unit, fallback, error, min, step = 'any' }: {
  label: ReactNode; help?: ReactNode; value: Answer<number>; onChange: (v: Answer<number>) => void
  unit?: string; fallback?: ReactNode; error?: string | false; min?: number; step?: string | number
}) {
  const { t } = useI18n()
  const id = useId()
  const unknown = value === UNKNOWN
  return (
    <Field id={id} label={label} help={help} error={error}>
      <div className="g-input-row">
        <input id={id} type="number" inputMode="decimal" min={min} step={step} disabled={unknown}
          aria-describedby={help ? `${id}-help` : undefined} aria-invalid={!!error}
          value={unknown || value === '' ? '' : value}
          onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))} />
        {unit && <span className="g-unit">{unit}</span>}
      </div>
      {fallback !== undefined && (
        <label className="g-check">
          <input type="checkbox" checked={unknown} onChange={(e) => onChange(e.target.checked ? UNKNOWN : '')} />
          {t('wizard.dontKnow', { v: String(fallback) })}
        </label>
      )}
    </Field>
  )
}

export function Choice<T extends string>({ label, help, value, options, onChange, fallback, error }: {
  label: ReactNode; help?: ReactNode; value: Answer<T>; options: Array<{ value: T; label: ReactNode }>
  onChange: (v: Answer<T>) => void; fallback?: ReactNode; error?: string | false
}) {
  const { t } = useI18n()
  const name = useId()
  return (
    <fieldset className={`g-field g-choice${error ? ' g-field-bad' : ''}`}>
      <legend>{label}</legend>
      <div className="g-choice-opts">
        {options.map((o) => (
          <label key={o.value} className="g-pill">
            <input type="radio" name={name} checked={value === o.value} onChange={() => onChange(o.value)} />
            <span>{o.label}</span>
          </label>
        ))}
        {fallback !== undefined && (
          <label className="g-pill">
            <input type="radio" name={name} checked={value === UNKNOWN} onChange={() => onChange(UNKNOWN)} />
            <span>{t('wizard.dontKnowShort')}</span>
          </label>
        )}
      </div>
      {help && <p className="g-help">{help}</p>}
      {value === UNKNOWN && fallback !== undefined && <p className="g-help">{t('wizard.weUse', { v: String(fallback) })}</p>}
      {error && <p className="g-field-error" role="alert">{error}</p>}
    </fieldset>
  )
}
