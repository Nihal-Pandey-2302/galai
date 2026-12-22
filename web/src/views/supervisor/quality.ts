// How sure a plan is, in the words the screens use. Read from the planner's own solver block: proven,
// within a gap, or unproven; or, when the planner kept a plan that keeps every rule because the solver's
// plan was no cheaper on the evaluator (or there was none), which plan it kept (planning.KEPT).
export type SolverState = { proven_optimal: boolean; mip_gap: number | null; status?: string | null }
export type Quality =
  | { key: 'supervisor.solver.proven' | 'supervisor.solver.gapUnknown'; ok: boolean }
  | { key: 'supervisor.solver.gap'; gap: number; ok: false }
  | { key: `supervisor.solver.kept.${'rules' | 'rulesMoreHeats' | 'current' | 'usual'}`; ok: false }

const KEPT = { kept_rule_plan: 'rules', kept_rule_plan_more_heats: 'rulesMoreHeats', kept_current_plan: 'current',
               kept_usual_day: 'usual' } as const

export function quality(s: SolverState): Quality {
  const kept = s.status ? KEPT[s.status as keyof typeof KEPT] : undefined
  if (kept) return { key: `supervisor.solver.kept.${kept}`, ok: false }
  if (s.proven_optimal) return { key: 'supervisor.solver.proven', ok: true }
  return s.mip_gap == null ? { key: 'supervisor.solver.gapUnknown', ok: false } : { key: 'supervisor.solver.gap', gap: s.mip_gap, ok: false }
}

/** The label for a solver block, in the page's language. */
export function qualityText(s: SolverState, t: (key: string, vars?: Record<string, string | number>) => string,
                            pct: (v: number, d?: number) => string): string {
  const q = quality(s)
  return q.key === 'supervisor.solver.gap' ? t(q.key, { gap: pct(q.gap * 100, 1) }) : t(q.key)
}
