// Ports and paths for the e2e stack, apart from the usual dev ports.
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
export const E2E = {
  apiPort: 8031,
  webPort: 4331,
  rigHttp: 8785,
  rigModbus: 5041,
  api: 'http://127.0.0.1:8031',
  web: 'http://127.0.0.1:4331',
  staticPort: 4332,
  staticWeb: 'http://127.0.0.1:4332/galai/',
  rig: 'http://127.0.0.1:8785',
  // the hosted live solver as the static build is pointed at in the e2e: nothing listens here; static.spec.ts
  // answers it from the recorded answers in src/fixtures/live (or late, for the fallback)
  liveSolver: 'http://127.0.0.1:4339',
  tmp: `${here}.tmp`,
  sim: `${here}../../sim`,
  billPdf: `${here}../../sim/tests/fixtures/bills/msedcl_ht-ia_2025-12.pdf`,
  oaBillPdf: `${here}../../sim/tests/fixtures/bills/msedcl_ht-ia_2024-11_open-access.pdf`,
  password: process.env.GALAI_DEMO_PASSWORD ?? 'galai-demo',
}
