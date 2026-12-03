#!/bin/bash
# verify.sh - post-write checks that used to cost four separate tool calls.
#
#   bash scripts/verify.sh                # CSV shape, report structure, git state
#   bash scripts/verify.sh --remote       # ...plus local/remote byte match (after push)
#   bash scripts/verify.sh --date 2026-12-03
#
# Exit code is the number of failures, so `verify.sh || echo fix it` works.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

DATE=""
REMOTE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --remote) REMOTE=1 ;;
    --date) shift; DATE="${1:-}" ;;
  esac
  shift
done
[ -z "$DATE" ] && DATE=$(date '+%Y-%m-%d')
FAIL=0
ok()   { printf 'ok    %s\n' "$1"; }
bad()  { printf 'FAIL  %s\n' "$1"; FAIL=$((FAIL+1)); }

# ---- 1. CSV: the last row must have the same column count as the header ----
hdr=$(head -1 data/history.csv | awk -F, '{print NF}')
row=$(tail -1 data/history.csv)
got=$(printf '%s' "$row" | awk -F, '{print NF}')
if [ "$hdr" = "$got" ]; then ok "history.csv columns $got/$hdr"; else bad "history.csv has $got columns, header has $hdr"; fi

rowdate=$(printf '%s' "$row" | cut -d, -f1)
if [ "$rowdate" = "$DATE" ]; then ok "last row is $DATE"; else bad "last row is $rowdate, expected $DATE"; fi

# Required cells by column number (1-based), per append_csv.py COLUMNS.
for n in 1 2 7 8 10 12 15 18 19 20; do
  cell=$(printf '%s' "$row" | cut -d, -f"$n")
  if [ -n "$cell" ]; then :; else bad "column $n is empty in the last row"; fi
done
[ "$FAIL" -eq 0 ] && ok "no required column is empty"

# ---- 2. Report structure ----
R="daily/$DATE.md"
if [ ! -f "$R" ]; then
  bad "$R is missing"
else
  ok "$R exists ($(wc -c < "$R" | tr -d ' ') bytes)"
  grep -q "^# Daily Computer Status — $DATE" "$R" && ok "H1 matches $DATE" || bad "H1 does not name $DATE"
  grep -q "^## TL;DR" "$R" && ok "TL;DR present" || bad "no ## TL;DR"

  # Numbered sections must run 1..N with no gaps or duplicates.
  nums=$(grep -oE '^## [0-9]+\.' "$R" | grep -oE '[0-9]+' | tr '\n' ' ')
  list=$(echo "$nums" | tr ' ' '\n' | grep -c .)
  seq=$(seq 1 "$list" 2>/dev/null | tr '\n' ' ')
  if [ "$nums" = "$seq" ]; then ok "sections ${nums% } sequential"; else bad "sections are [${nums% }], expected [${seq% }]"; fi

  # Every §N cross-reference must point at a section that exists.
  for ref in $(grep -oE '§[0-9]+' "$R" | tr -d '§' | sort -un); do
    echo " $nums " | grep -q " $ref " || bad "cross-reference §$ref has no section"
  done
  ok "cross-references resolve"

  # A section heading that still says a stale date is the classic copy-paste bug.
  grep -qE "^## .*20[0-9]{2}-[0-9]{2}-[0-9]{2}" "$R" && \
    { grep -oE '^## .*20[0-9]{2}-[0-9]{2}-[0-9]{2}' "$R" | grep -qv "$DATE" && bad "a heading carries a date other than $DATE"; } || true
fi

# ---- 3. Git state ----
if [ -z "$(git status --porcelain)" ]; then ok "working tree clean"; else
  echo "note  uncommitted:"; git status --short | sed 's/^/      /'
fi
echo "      HEAD $(git log -1 --format='%h %s' | cut -c1-70)"
ahead=$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)
[ "$ahead" = "0" ] && ok "HEAD is on origin/main" || echo "note  $ahead commit(s) not pushed"

# ---- 4. Remote byte match ----
if [ "$REMOTE" = "1" ] && [ -f "$R" ]; then
  local_b=$(wc -c < "$R" | tr -d ' ')
  # raw.githubusercontent goes through a different CDN than the API and is both cached
  # and, on this network, sometimes unreachable (curl reports 000). Asking it first
  # keeps the check independent of the proxy, but a transport failure must not be
  # reported as a content mismatch - fall back to the contents API, which reads git.
  remote_b=$(curl -sL --max-time 20 "https://raw.githubusercontent.com/Franky100-pig/MyComputerStatus/main/$R" \
             -o /tmp/verify-remote.md -w '%{size_download}' 2>/dev/null)
  via="raw"
  if [ -z "$remote_b" ] || [ "$remote_b" = "0" ]; then
    remote_b=$(gh api "repos/Franky100-pig/MyComputerStatus/contents/$R" --jq '.size' 2>/dev/null)
    via="api"
  fi
  if [ -z "$remote_b" ]; then
    echo "note  remote unreachable (neither raw nor API answered) - not counted as a failure"
  elif [ "$local_b" = "$remote_b" ]; then
    ok "remote matches local ($local_b B, via $via)"
  else
    bad "remote $remote_b B vs local $local_b B (via $via)"
    echo "      (raw is cached ~30 s; if it was the API, the push really is short)"
  fi
fi

echo "---"
[ "$FAIL" -eq 0 ] && echo "verify: all checks passed" || echo "verify: $FAIL failure(s)"
exit "$FAIL"
