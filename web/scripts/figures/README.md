# Figure check

Compares every number the static demo shows, route by route, between two builds of the web app. It is how a
change to the screens is checked for a figure that went missing or changed without a reason. It is not part of
the test suite: it needs a browser, two builds and about 25 minutes.

- `crawl.cjs` visits every route in `routes.json` (public, auditor and owner; 186 in all) in English, Hindi and
  Marathi, at 390 x 844 (phone) and 1440 x 900 (desk). It opens every `<details>` box, then saves the visible text
  and every number with its nearest label (a table's column header and first cell, or the smallest block around
  the number that has words). One JSON file per language and width: `<lang>_<view>.json`. Each route starts as a
  new visitor (storage cleared but the language) in a fresh document, and the clock is fixed at
  2026-11-18 10:30 IST (`--clock`), so two crawls of the same build give the same figures.
- `diff.cjs` compares two crawl folders.

## Run it

From `web/` after `npm ci`: the scripts load Playwright from `web/node_modules` and drive the system Google Chrome,
as the end-to-end config does (`E2E_CHANNEL` picks another channel). Serve both builds on the same port, one after
the other: the share link printed on each unit's Overview includes the port, so two ports would show as changed
figures.

```bash
# 1. the earlier commit: build it as the static demo in its own worktree, serve it, crawl it
git worktree add --detach ../../galai-before a567745
(cd ../../galai-before/web && npm ci && npx vite build --outDir .dist-figs --emptyOutDir)
node_modules/.bin/vite preview --outDir ../../galai-before/web/.dist-figs --port 4820 --strictPort --base /galai/ &
node scripts/figures/crawl.cjs scripts/figures/out/a567745 --port 4820
kill %1    # check the port is free before the next build: ss -ltn | grep 4820

# 2. this checkout, the same way
npx vite build --outDir scripts/figures/out/build --emptyOutDir
node_modules/.bin/vite preview --outDir scripts/figures/out/build --port 4820 --strictPort --base /galai/ &
node scripts/figures/crawl.cjs scripts/figures/out/now --port 4820
kill %1

# 3. the diff: one summary line per language and width, then what differs per route
node scripts/figures/diff.cjs scripts/figures/out/a567745 scripts/figures/out/now > scripts/figures/out/diff.txt
grep '^==' scripts/figures/out/diff.txt
```

`out/` is not committed. Faster runs while working: `--langs en --views phone`, `--only /workbench` (a part of
the path), `--roles auditor`; then `diff.cjs ... --lang en --view phone --route workbench`. `--discover` also
lists routes the app links to that `routes.json` lacks, and the other way round.

## Reading the diff

| Section | Meaning |
|---|---|
| changed | a number gone and another come under the same label (numbers in the label read as #) |
| GONE FROM APP | the number is nowhere in the new crawl for that language and width |
| moved to, moved from | gone from one route, come on another that did not have it |
| gone here, still elsewhere | gone from this route; the number is still shown elsewhere |
| NEW TO APP | the number was nowhere in the earlier crawl; it must come from the data |
| new here, also elsewhere | come here; already shown elsewhere |

- Numbers are compared with commas, currency and Devanagari digits taken out, so `Rs 4,961`, `4961` and `४,९६१`
  are the same; order and whitespace do not count.
- Small numbers (1, 2, 3) often land in "gone here" and "new here": read their labels.
- Chart text (SVG ticks and labels) is left out unless `--svg`, because tick values follow a chart's size.
- A disclosure built with a button (`aria-expanded="false"`) is not opened; the crawl counts them per route
  (`closedButtons`).
- `--max N` lines per section (default 40); `--json FILE` writes the full result. The exit code is 1 if anything
  is "changed" or "GONE FROM APP", else 0.

What it does not cover: the live system (only the static build), chart ticks, text with no number in it, and
whether a number is right. The numbers' sources are checked by the tests and the data files.
