# Galai dashboard

Static React app. It reads `data/results.json` from the simulator at build time (`npm run data` copies it into `src/data/`), so the hosted site needs no server.

## Hosting

Any static host works. The build uses relative paths, so a sub-path such as GitHub Pages is fine.

| Host | Settings |
|---|---|
| Vercel | Root directory `web`, build `npm run build`, output `dist` |
| Netlify | Base `web`, build `npm run build`, publish `web/dist` |
| GitHub Pages | Run `npm run build`, publish the `web/dist` folder |
| Anything else | Upload the contents of `web/dist` |

## Languages

`src/locales/en.ts` is the source; `hi.ts` and `mr.ts` must have the same keys (TypeScript enforces it). The Hindi and Marathi text should be read once by a native speaker before a foundry sees it.
