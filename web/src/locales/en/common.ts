// Words every screen uses: markers, loading, errors, tariff zone names.
export default {
  loading: 'Loading',
  range: '{lo} to {hi}',
  runLocally: 'How to run it locally',
  retry: 'Try again',
  marker: {
    model: 'model',
    modelTip: 'Worked out by our model. A bill will measure it.',
    measured: 'measured',
    measuredTip: 'Read from the unit\'s own bill or meter.',
    synthetic: 'synthetic',
    syntheticTip: 'A made-up unit built from published cluster studies, not a real foundry.',
    assumption: 'assumed',
    assumptionTip: 'No source found. We use this value and test what changes if it is wrong.',
  },
  error: {
    needs_server: 'This step needs the live system, which runs locally (it works out plans and reads bills in the request).',
    network: 'The server could not be reached. Check the connection and try again.',
    not_found: 'Not found.',
    bad_login: 'Wrong username or password.',
    read_only: 'The demo units cannot be changed.',
    zones_dont_add_up: 'The zone units do not add up to the bill total.',
    expired: 'Your session ended. Sign in again.',
    busy: 'Many plans are being worked out right now. Try again in {s} seconds.',
    no_bills: 'This unit has no bill yet. Add one to see the monthly check.',
    crash: 'This screen hit a problem. The rest of Galai still works; try again or open another screen.',
    other: 'Something went wrong.',
  },
  zone: {
    normal: 'Normal', peak: 'Peak', solar: 'Solar hours', night: 'Night', offpeak: 'Off-peak',
    morning: 'Morning', day: 'Day', peak1: 'Morning peak', peak2: 'Evening peak',
  },
}
