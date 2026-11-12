// Negative figures: a true minus, before "Rs" for money; never "Rs -" or "-0".
import { describe, expect, it } from 'vitest'
import { makeFmt } from '../shell/fmt'

describe('fmt negatives', () => {
  const f = makeFmt('en')
  it('puts a true minus before Rs', () => {
    expect(f.rs(-1297267)).toBe('−Rs 12,97,267')
    expect(f.lakh(-12.97, 2)).toBe('−Rs 12.97 L')
    expect(f.crore(-1.5)).toBe('−Rs 1.5 cr')
    expect(f.rsT(-120)).toBe('−Rs 120/t')
    expect(f.rs(354798.96, 2)).toBe('Rs 3,54,798.96')
  })
  it('uses a true minus for other units', () => {
    expect(f.kwh(-5393)).toBe('−5,393 kWh')
    expect(f.pct(-2.04, 1)).toBe('−2.0%')
    expect(f.num(-267)).toBe('−267')
  })
  it('never shows a signed zero', () => {
    expect(f.num(-0.004, 2)).toBe('0.00')
    expect(f.rs(-0.4)).toBe('Rs 0')
  })
  it('keeps the dash for a missing value', () => {
    expect(f.num(NaN)).toBe('-')
    expect(f.rs(Number.NaN)).toBe('Rs -')
  })
})
