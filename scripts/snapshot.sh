#!/bin/bash
# snapshot.sh - ONE call that does the whole routine collection.
#
#   bash scripts/snapshot.sh              # collect + digest, write nothing
#   bash scripts/snapshot.sh --append     # ... and append the CSV row + du baseline
#
# Why this exists: the daily run used to spend ~40 tool calls re-deriving the same
# numbers, and every call re-uploads the whole conversation. This collapses the
# routine part into one call whose output is ~1 KB, and derives the interval from
# the last CSV row instead of from hand arithmetic.
#
# The interval is the gap between the previous row's timestamp and now, so the
# script never has to be told a window. If the previous row is in the future or
# unparseable it falls back to 24 h.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

DATE=""
APPEND=0
FAST=0
for arg in "$@"; do
  case "$arg" in
    --append) APPEND=1 ;;
    --fast) FAST=1 ;;
  esac
done

DATE=$(date '+%Y-%m-%d')
NOW=$(date '+%Y-%m-%d %H:%M:%S')

prev=$(awk -F, 'NR>1 && $1 ~ /^[0-9]{4}-/ {print $1" "$2}' data/history.csv 2>/dev/null | tail -1 | sed 's/ [A-Z][A-Z][A-Z]$//')
if [ -z "$prev" ] || ! date -j -f "%Y-%m-%d %H:%M:%S" "$prev" +%s >/dev/null 2>&1; then
  prev=$(date -v-24H '+%Y-%m-%d %H:%M:%S')
fi
# A previous row must precede now; otherwise the window would be negative.
if [ "$(date -j -f "%Y-%m-%d %H:%M:%S" "$prev" +%s)" -ge "$(date +%s)" ]; then
  prev=$(date -v-24H '+%Y-%m-%d %H:%M:%S')
fi

OUT="/tmp/mcs-$DATE.kv"
NOTE=""
SRC=""
# macOS has no `timeout(1)`; perl's alarm is the portable cap. A working `log show`
# query over a long window takes 2-4 minutes, so the cap is 240 s: past that the
# pmset rebuild is worth more than the wait.
cap() { perl -e 'alarm shift; exec @ARGV' "$@"; }

bash scripts/collect.sh > "$OUT"

if [ "$FAST" -eq 0 ]; then
  cap 240 python3 scripts/collect_charging.py --since "$prev" --until "$NOW" >> "$OUT" 2>/dev/null
  grep -q '^AC_PLUGS=' "$OUT" && SRC="powerd"
fi

# `log show` is intermittently unavailable to a sandboxed run ("Cannot run while
# sandboxed") - it has flipped several times in two days on the same build - and it
# is slow when it does work. Both failures land here: no AC_PLUGS key.
# The pmset rebuild agrees with the powerd log on 6 of the 7 charging columns; the
# one it cannot produce is CHARGE_SESSIONS, which needs `Charging Completed` records
# the power log does not keep. It therefore reads 0, not "no sessions".
if [ -z "$SRC" ]; then
  python3 scripts/charging_from_pmset.py --since "$prev" --until "$NOW" > "/tmp/mcs-charge-$DATE.txt" 2>/dev/null
  python3 scripts/collect_charging.py --from-file "/tmp/mcs-charge-$DATE.txt" --since "$prev" --until "$NOW" >> "$OUT" 2>/dev/null
  if grep -q '^AC_PLUGS=' "$OUT"; then
    SRC="pmset"
    NOTE="note      charging from pmset (log show unusable this run) - charge_sessions will read 0"
  else
    NOTE="note      charging UNAVAILABLE - leave those columns blank, do not write zeros"
  fi
fi
[ -n "$NOTE" ] && echo "$NOTE"

# The du baseline is recorded *before* the digest on purpose: snap.py's du line
# diffs the last two rows of data/du-baseline.csv, so appending afterwards made it
# print the previous interval's delta again (2026-12-04: printed +404, real +2809).
if [ "$APPEND" -eq 1 ]; then
  du_before=$(wc -l < data/du-baseline.csv 2>/dev/null || echo 0)
  python3 scripts/du_baseline.py >/dev/null 2>&1
  du_after=$(wc -l < data/du-baseline.csv 2>/dev/null || echo 0)
fi

python3 scripts/snap.py --kv "$OUT" --since "$prev" --until "$NOW" --source "$SRC"

if [ "$APPEND" -eq 1 ]; then
  if [ "$du_after" -gt "$du_before" ]; then
    echo "du        baseline row added ($du_after rows)"
  else
    # du_baseline.py skips a day it already recorded; the delta above is then the
    # same one the previous run wrote, so say so rather than pretending it moved.
    echo "du        baseline already had $DATE, not re-recorded"
  fi
  python3 scripts/append_csv.py < "$OUT"
fi
