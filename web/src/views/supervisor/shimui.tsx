// TEMPORARY: the row 7 shell's components (see shim.ts). Delete with it.
import type { ReactNode } from 'react'
import { useI18n } from './shim'

export function Marker({ kind }: { kind: 'model' | 'measured' | 'synthetic' }) {
  const { t } = useI18n()
  return <span className={`sv-marker ${kind}`}>{kind === 'measured' ? kind : t(`supervisor.${kind}`)}</span>
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{children}</section>
}

export function Button({ children, variant = 'default', className = '', ...rest }: { children: ReactNode; variant?: 'default' | 'primary' } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={`btn ${variant === 'primary' ? 'primary' : ''} ${className}`} {...rest}>{children}</button>
}
