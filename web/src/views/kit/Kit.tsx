// Dev-only preview of the design kit (#/kit, `npm run dev`; see routes.tsx). Every value below is a
// placeholder (1,234, 56%, "Label"), never one of Galai's figures: the page shows how the pieces look,
// in light and dark, and nothing else.
import { useState } from 'react'
import {
  DemoStrip, HowWeKnow, KCard, LeadCard, LinkButton, MeterBar, PageHeader, ProvChip, RangeBar, RankedBars,
  SectionIndex, StatTile, StateChip, Tiles,
} from '../../shell'

const NOTE = 'Placeholder values: this preview shows the pieces, not results.'
const n = (v: number) => v.toLocaleString('en-IN')

export function Kit() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? '')
  const flip = (v: string) => {
    if (v) document.documentElement.dataset.theme = v
    else delete document.documentElement.dataset.theme
    setTheme(v)
  }
  return (
    <section className="g-page" style={{ maxWidth: 1200 }}>
      <DemoStrip />
      <PageHeader eyebrow="Label" title="Design kit preview" sub={NOTE} chips={<><ProvChip kind="synthetic" /><ProvChip kind="model" /></>}
        actions={<>
          <button type="button" className="g-btn g-btn-quiet g-btn-small" aria-pressed={theme === 'light'} onClick={() => flip('light')}>Light</button>
          <button type="button" className="g-btn g-btn-quiet g-btn-small" aria-pressed={theme === 'dark'} onClick={() => flip('dark')}>Dark</button>
          <button type="button" className="g-btn g-btn-quiet g-btn-small" aria-pressed={theme === ''} onClick={() => flip('')}>System</button>
        </>} />
      <SectionIndex items={[
        { id: 'k-lead', label: 'Lead card' }, { id: 'k-tiles', label: 'Stat tiles', note: '4' }, { id: 'k-chips', label: 'Chips' },
        { id: 'k-bars', label: 'Range and meter' }, { id: 'k-ranked', label: 'Ranked bars' },
      ]}>
        <div id="k-lead">
          <LeadCard eyebrow="Label" figure="56%" sentence="One sentence that names its reading: Label against Label, when Label."
            chips={<><ProvChip kind="model" /><StateChip tone="ok">Label</StateChip></>}
            how={<><p>{NOTE}</p><p>The method text moves here word for word.</p></>}>
            <LinkButton href="/kit">Label</LinkButton>
            <LinkButton href="/kit" variant="quiet">Label</LinkButton>
          </LeadCard>
        </div>
        <KCard id="k-tiles" title="Stat tiles" chips={<ProvChip kind="model" />}>
          <Tiles>
            <StatTile label="Label" value={`Rs ${n(1234)}`} direction="down" good vs={`Label Rs ${n(5678)}`} tone="galai" />
            <StatTile label="Label" value="1,234 kVA" direction="up" good={false} vs="Label 1,200 kVA" />
            <StatTile label="Label" value="12" direction="flat" vs="Label" />
            <StatTile label="Label" value="1,234" note="Label" tone="base" chip={<ProvChip kind="assumption" />} />
          </Tiles>
        </KCard>
        <KCard id="k-chips" title="Chips and how we know">
          <p className="k-chips"><ProvChip kind="synthetic" /><ProvChip kind="model" /><ProvChip kind="measured" /><ProvChip kind="assumption" />
            <StateChip tone="ok">Label</StateChip><StateChip tone="warn">Label</StateChip><StateChip tone="galai">Label</StateChip><StateChip>Label</StateChip></p>
          <HowWeKnow><p>{NOTE}</p><p>Sources, ranges and method: closed on screen, open on paper.</p></HowWeKnow>
        </KCard>
        <KCard id="k-bars" title="Range and meter">
          <RangeBar low={1234} high={5678} value={3456} mark={{ at: 2345, label: 'Label' }} min={0} max={6000}
            fmt={(v) => n(v)} label="Placeholder range: 1,234 to 5,678, point 3,456, mark 2,345" />
          <MeterBar value={56} max={100} marks={[{ at: 62, label: 'Label' }, { at: 90, label: 'Label', tone: 'warn' }]}
            valueLabel="56%" label="Placeholder meter: 56 of 100, marks at 62 and 90" />
          {/* long labels near the ends and in the middle: each stays inside the bar's box at any width */}
          {[5, 50, 81, 97].map((at) => (
            <RangeBar key={at} low={0} high={at} mark={{ at, label: 'Label label label label label: 1,234' }} min={0} max={100}
              fmt={(v) => n(v)} label={`Placeholder range with a long mark label at ${at}%`} />
          ))}
        </KCard>
        <KCard id="k-ranked" title="Ranked bars">
          <RankedBars head={['Label', 'Label', 'Label', 'Label']} caption="Placeholder rows ranked by value" rows={[
            { key: 'a', label: 'Label A', note: 'Label', value: 5678, display: n(5678), cols: ['1,234', '1.2'] },
            { key: 'b', label: 'Label B', value: 3456, display: n(3456), cols: ['1,234', '3.4'] },
            { key: 'c', label: 'Label C', value: 1234, display: n(1234), cols: ['Label', 'Label'] },
            { key: 'd', label: 'Label D', value: -567, display: n(-567), cols: ['1,234', 'Label'] },
          ]} />
        </KCard>
      </SectionIndex>
    </section>
  )
}
