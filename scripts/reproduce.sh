#!/usr/bin/env bash
# Reproduce every number in this repository from a clean clone.
#
#   scripts/reproduce.sh [--pilot] [--e2e] [--no-identity]
#
# Steps, in order, stopping at the first failure:
#   1. Python environment (uv sync, from sim/uv.lock) and the test suite (pytest)
#   2. every data file: galai simulate, co2-hourly, fleet, views, heats-validate, the simulated pilot
#      (--pilot: the registered re-run, about 1 h 15 min; default: the committed data/pilot.json is
#      kept and checked against the code it depends on), then the static demo (demo-data)
#   3. the web app's copy of the data (web/src/data)
#   4. the web app: npm ci, build, lint, unit tests (vitest); --e2e adds the Playwright tests
#   5. byte identity: step 2 again into a temporary folder, every data file compared with
#      the first run (wall-clock timing files are excluded and named; --no-identity skips it)
#   6. a summary: tool versions, commit, wall time per step, files that differ
#
# Environment: GALAI_WORKERS (processes per step, default 6), NICE (niceness, default 10).
# Needs: bash (3.2 or later), git, uv, Node 24 with npm; for --e2e, Playwright's browsers (npx playwright install).
# Takes a little over 3 h with --e2e on a 12-thread laptop (Intel i5-1235U, 6 workers, nice 10), about half of it
# the second data run (measured times: docs/VALIDATION.md, "Run everything"); --pilot adds about 1 h 15 min.

set -euo pipefail

PILOT=0; E2E=0; IDENTITY=1
for a in "$@"; do
  case "$a" in
    --pilot) PILOT=1 ;;
    --e2e) E2E=1 ;;
    --no-identity) IDENTITY=0 ;;
    -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
    *) echo "unknown option: $a (see --help)" >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export GALAI_WORKERS="${GALAI_WORKERS:-6}"
NICE="${NICE:-10}"
N="nice -n $NICE"
DATA="$ROOT/data"
DEMO="$ROOT/web/public/demo"
TIMING=(results_timing.json fleet_timing.json)       # wall-clock seconds: vary run to run by design
TMP=""
declare -a STEPS=() SECS=()
cleanup() { if [ -n "$TMP" ]; then rm -rf "$TMP"; fi; }   # an if, not &&: under set -e a false test here would become the exit status
trap cleanup EXIT

step() {                       # step "name" command...: run, time, stop on failure
  local name="$1"; shift
  local t0=$SECONDS
  echo; echo "== $name"
  if ! "$@"; then
    echo; echo "FAILED: $name (after $((SECONDS - t0)) s)" >&2
    exit 1
  fi
  STEPS+=("$name"); SECS+=($((SECONDS - t0)))
}

galai() { (cd "$ROOT/sim" && $N uv run --frozen galai "$@"); }

# Is the committed pilot file from today's code? Preferred: the file's design.source_sha256 against the
# digest of the pilot's sources recomputed here (galai.pilot.source_sha256 over galai.pilot.PILOT_SOURCES).
# Fallback, for a file written before it carried the digest: if any of that code has a commit newer than
# the file's, the file is from older code and needs the re-run (--pilot).
PILOT_CODE=(sim/src/galai/pilot.py sim/src/galai/pilot_day.py sim/src/galai/simulator.py sim/src/galai/planning.py
            sim/src/galai/milp.py sim/src/galai/rules.py sim/src/galai/shop.py sim/src/galai/evaluate.py
            sim/src/galai/losses.py sim/src/galai/params.py sim/src/galai/profile.py sim/src/galai/fleet.py
            sim/src/galai/tariff.py sim/src/galai/baselines.py sim/src/galai/heats.py sim/src/galai/scenarios.py
            sim/src/galai/solar.py sim/src/galai/tariffs)
PILOT_NOTE=""
check_pilot() {
  [ -f "$DATA/pilot.json" ] || { echo "data/pilot.json is missing: run with --pilot"; return 1; }
  local want have
  want=$(cd "$ROOT/sim" && uv run --frozen python - "$DATA/pilot.json" <<'PY' 2>/dev/null || true
import json, sys
print(json.load(open(sys.argv[1])).get("design", {}).get("source_sha256") or "")
PY
)
  have=$(cd "$ROOT/sim" && uv run --frozen python -c "from galai.pilot import source_sha256; print(source_sha256())" 2>/dev/null || true)
  if [ -n "$want" ] && [ -n "$have" ]; then
    if [ "$want" = "$have" ]; then PILOT_NOTE="kept: its source digest matches today's code (${have:0:12})"
    else PILOT_NOTE="stale: its source digest (${want:0:12}) differs from today's code (${have:0:12}): kept as committed; run with --pilot to bring it up to date"
    fi
    echo "data/pilot.json $PILOT_NOTE"; return 0
  fi
  if ! git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
    PILOT_NOTE="kept (no source digest in the file and not a git checkout: its code could not be dated)"; echo "$PILOT_NOTE"; return 0
  fi
  local fp fc newer
  fp=$(git -C "$ROOT" log -1 --format=%ct -- data/pilot.json)
  fc=$(git -C "$ROOT" log -1 --format=%ct -- "${PILOT_CODE[@]}")
  if [ -z "$fp" ]; then PILOT_NOTE="kept (not committed, no source digest)"
  elif [ "$fc" -gt "$fp" ]; then
    newer=$(git -C "$ROOT" log --format='%h %s' --since="@$fp" -- "${PILOT_CODE[@]}" | head -5)
    PILOT_NOTE="stale (no source digest in the file; by git dates, the code it depends on changed after it was committed): kept as committed; run with --pilot to bring it up to date. Newer commits:
$newer"
  else PILOT_NOTE="kept: no source digest in the file, but by git dates no code it depends on changed since it was committed ($(git -C "$ROOT" log -1 --format=%h -- data/pilot.json))"
  fi
  echo "data/pilot.json $PILOT_NOTE"
}

data_run() {                   # data_run OUT_DIR DEMO_DIR: every data file into OUT_DIR, the demo into DEMO_DIR
  local out="$1" demo="$2"
  galai simulate -o "$out/results.json"
  galai co2-hourly --results "$out/results.json" -o "$out/co2_hourly.json"
  galai fleet --workers "$GALAI_WORKERS" -o "$out/fleet.json"
  galai views --fleet "$out/fleet.json" -o "$out/views.json"
  galai heats-validate -o "$out/heats_validation.json"
  if [ "$PILOT" = 1 ]; then
    [ "$out" = "$DATA" ] || cp "$DATA/pilot.json" "$out/pilot.json"     # the re-run keeps the first run beside it
    galai pilot --rerun --workers "$GALAI_WORKERS" -o "$out/pilot.json"
  fi
  galai demo-data -o "$demo"
}

echo "Reproducing from $ROOT"
COMMIT=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo "not a git checkout")
DIRTY=$(git -C "$ROOT" status --porcelain 2>/dev/null | grep -v '^??' | wc -l || true)

# 1. environment and tests
step "uv sync" bash -c "cd '$ROOT/sim' && uv sync --frozen"
step "pytest" bash -c "cd '$ROOT/sim' && $N uv run --frozen pytest -q"

# 2. data, written where the repository keeps it
[ "$PILOT" = 1 ] || step "pilot file check" check_pilot
step "data (simulate, co2-hourly, fleet, views, heats-validate$( [ "$PILOT" = 1 ] && echo ', pilot'), demo-data)" data_run "$DATA" "$DEMO"
REGEN_DIFF=$(git -C "$ROOT" status --porcelain -- data web/public/demo 2>/dev/null | grep -v -E "$(IFS='|'; echo "${TIMING[*]}")" || true)

# 3. the web app's copy
step "copy to web/src/data" bash -c "cd '$ROOT/web' && node scripts/copy-data.mjs"

# 4. web app
step "npm ci" bash -c "cd '$ROOT/web' && $N npm ci --no-audit --no-fund"
step "web build" bash -c "cd '$ROOT/web' && $N npm run build"
step "web lint" bash -c "cd '$ROOT/web' && $N npm run lint"
step "web unit tests" bash -c "cd '$ROOT/web' && $N npm test"
[ "$E2E" = 1 ] && step "web e2e" bash -c "cd '$ROOT/web' && $N npm run e2e"

# 5. byte identity: the data step again, into a temporary folder
IDENT="skipped"
DIFFS=()
if [ "$IDENTITY" = 1 ]; then
  TMP=$(mktemp -d)
  mkdir -p "$TMP/data" "$TMP/demo"
  step "data again (byte identity)" data_run "$TMP/data" "$TMP/demo"
  compare() {                  # compare FIRST SECOND LABEL: every file under FIRST against SECOND
    local first="$1" second="$2" label="$3" f rel
    while IFS= read -r -d '' f; do
      rel="${f#$first/}"
      for t in "${TIMING[@]}"; do [ "$(basename "$rel")" = "$t" ] && continue 2; done
      if [ ! -f "$second/$rel" ]; then DIFFS+=("$label/$rel (missing in the second run)")
      elif ! cmp -s "$f" "$second/$rel"; then DIFFS+=("$label/$rel"); fi
    done < <(find "$first" -type f -print0 | sort -z)
  }
  # the files the data step writes (data/*.json, data/fleet/*.csv) and the demo
  FIRST_DATA=$(mktemp -d)
  for f in results.json fleet.json views.json heats_validation.json pilot.json; do
    [ -f "$TMP/data/$f" ] && cp "$DATA/$f" "$FIRST_DATA/$f"
  done
  [ -d "$TMP/data/fleet" ] && cp -r "$DATA/fleet" "$FIRST_DATA/fleet"
  compare "$FIRST_DATA" "$TMP/data" data
  compare "$DEMO" "$TMP/demo" web/public/demo
  rm -rf "$FIRST_DATA"
  if [ "${#DIFFS[@]}" -eq 0 ]; then IDENT="identical (timing files excluded: ${TIMING[*]})"
  else IDENT="${#DIFFS[@]} file(s) differ"; fi
fi

# 6. summary
echo
echo "================ summary"
echo "commit        $COMMIT$( [ "${DIRTY:-0}" -gt 0 ] && echo " (with $DIRTY uncommitted change(s) before the run)")"
echo "python        $(cd "$ROOT/sim" && uv run --frozen python --version 2>&1)"
echo "uv            $(uv --version)"
echo "node / npm    $(node --version) / $(npm --version)"
echo "workers       $GALAI_WORKERS, nice $NICE"
total=0
for i in ${STEPS[@]+"${!STEPS[@]}"}; do printf "  %-62s %6d s\n" "${STEPS[$i]}" "${SECS[$i]}"; total=$((total + SECS[$i])); done
printf "  %-62s %6d s\n" "total" "$total"
[ "$PILOT" = 1 ] || echo "pilot         $PILOT_NOTE"
if [ -n "$REGEN_DIFF" ]; then
  echo "against the committed files, the data step changed:"; echo "$REGEN_DIFF" | sed 's/^/  /'
else
  echo "against the committed files: no data file changed (timing files excluded)"
fi
echo "byte identity $IDENT"
for d in ${DIFFS[@]+"${DIFFS[@]}"}; do echo "  differs: $d"; done
[ "${#DIFFS[@]}" -eq 0 ]
