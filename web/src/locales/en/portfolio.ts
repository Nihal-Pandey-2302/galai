// The auditor's list of units.
export default {
  title: 'Units',
  sub: '{n} units',
  onboard: 'Add a unit',
  empty: 'No units yet. Add the first one.',
  rsT: 'Whole bill per tonne',
  util: 'Melt capacity used',
  status: 'Status',
  st: { needs_bills: 'Needs bills', calibrated: 'Calibrated', planning: 'Planning' },
  note: 'Whole bill per tonne is the latest bill\'s total, demand charge included, over that month\'s good castings. Melt capacity used is the share of what the furnaces could melt in the shift that the tonnage needs.',
  lowWhy: 'Low confidence: monthly bills alone cannot split base load from melting. Bills at different tonnages, or meter data, raise it.',
}
