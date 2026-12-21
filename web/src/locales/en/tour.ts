// "Start here" (s18): the guided tour of the static demo. hi/tour.ts and mr/tour.ts carry the same keys.
export default {
  title: 'Start here',
  lead: 'The screens below run in this browser from precomputed files; Plan it live and Something changed solve on a hosted server. The five units are synthetic, built from published cluster studies; step 1 uses real public MSEDCL bills.',
  hide: 'Hide the tour',
  show: 'Show the guided tour',
  start: 'Start the tour',
  bar: { label: 'Guided tour', count: 'Tour {n} of {total}', back: 'Back', next: 'Next', finish: 'Finish', end: 'End' },
  step: {
    bill: {
      title: 'The public bill, to the paisa',
      what: "MSEDCL's own sample bills: every line rebuilt by our bill engine and compared with the print.",
      label: 'Real public bills',
    },
    plan: {
      title: "Tomorrow's heat plan",
      what: 'When each furnace switches on, against the cheap and dear hours of the tariff. Select a heat to see why it is at that time. Plan it live solves the day again on a hosted server.',
      label: 'Synthetic unit, precomputed plan',
    },
    alert: {
      title: 'A demand alert, and what came of it',
      what: "The meter replays a scripted day. When a heat would raise the month's highest demand, the screen offers a short wait, then shows what that did to the demand charge.",
      label: 'Simulated meter day',
    },
    heats: {
      title: 'Measured heats',
      what: "On the workbench, the Measured heats card: each heat's kWh per tonne against the furnace norm, its likely cause, and the avoidable kWh per tonne.",
      label: 'Simulated meter data',
    },
    solar: {
      title: 'Rooftop solar, as a what-if',
      what: "On today's plan, switch on \"With recommended rooftop solar\" to see the same day planned around the sun.",
      label: 'What-if, labelled as such',
    },
    pilot: {
      title: 'The simulated pilot',
      what: 'Units run with and without Galai over the same simulated months, with confidence intervals on the savings.',
      label: 'Simulated',
    },
    mv: {
      title: 'Checking savings against the bills',
      what: 'The report a foundry would get: a baseline from past bills, the savings with their uncertainty, the published checks, passed or not, and an invoice on the lower bound.',
      label: 'Simulated bills',
    },
    docs: {
      title: 'How it works, and how we checked it',
      what: 'Methodology: the model, the tariffs and every source. Validation: what was tested and how.',
      label: 'Documents on GitHub',
      also: 'Validation',
    },
  },
}
