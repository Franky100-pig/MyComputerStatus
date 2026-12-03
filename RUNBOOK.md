# RUNBOOK — the routine run

Read **this** file at the start of a run, not `README.md`. README is the trap
encyclopaedia (64 KB and growing, one section per thing that once went wrong); this is
the checklist. Open README only when a flag needs explaining, and open it by heading
(`grep -n "^### " README.md`) rather than reading the whole file.

## 1. Collect — one call

```bash
bash scripts/snapshot.sh            # collect + digest, ~1 KB out, writes nothing
bash scripts/snapshot.sh --append   # ...and append the CSV row + du baseline
bash scripts/snapshot.sh --fast     # skip `log show`, rebuild charging from pmset (~3 s)
```

The interval is derived from the **last row of `data/history.csv`**, not from hand
arithmetic. `--append` is **not idempotent**: running it twice in one day writes two
rows. Check `tail -1 data/history.csv` before appending.

Timing: a working `log show` query takes 2–4 minutes on a 13-hour window, so the script
caps it at 240 s and spends one tool call waiting rather than forty re-deriving. The
`[pmset]` tag at the end of the `power` line says which source produced the charging
columns; `sessions-unavailable` means `charge_sessions` is a **0 of absence**, not a
measured zero — say so in the report. If the run says `charging UNAVAILABLE`, leave those
cells blank and say so; never write zeros.

## 2. Read the `flags` line

`flags none — routine day` → write the **short** report (below) and stop. Do not open
`log show`, do not parse sleep blocks by hand, do not re-measure what the digest
already printed.

| flag | meaning | what to do |
|---|---|---|
| `battery-gap` | display and raw gauge differ ≥ 2 pts | quote the raw ratio in §3; see README "`battery_pct` is a limit marker" |
| `swap-*mb` / `comp-*gb` | memory tightened | name what grew (the digest's sampler line has the mean); a paging day is worth a paragraph, not a section |
| `jetsam-N` | reaps inside a **rolling** 24 h window | check the file's date before calling it new — a quiet day can still read 1 |
| `diag-N` | failed sysdiagnose burst | count and classify; see README "`DIAG_24H` counts analytics payloads" |
| `no-ram-samples` / `sampler-gap` | launchd does not backfill during sleep | expected after a long sleep; say "N samples, all after wake" instead of quoting a mean as if it covered the interval |
| `sessions-unavailable` | charging came from pmset, which has no `Charging Completed` records | quote the other six charging columns; call `charge_sessions` not measured |
| `sleep-frag` | > 80 blocks | expected: `sleep 1` + the `rtc` cadence. Mention, don't investigate |
| `mostly-asleep` | > 92 % asleep | the kill count and SOC counters describe a sleeping machine, not a healthy one |
| `panic` / `smart` / `thermal` / `stores-missing` | real hardware or log problem | go deep, and open README for the relevant trap |

## 3. Report shape

Short form for a normal day — four sections, ~4 KB:

```
# Daily Computer Status — YYYY-MM-DD
> snapshot line: capture time, uptime, model/chip/RAM/OS
> Report interval: A → B = X h (the script's `interval` line)
> Redaction policy line (copy from the previous day)

## TL;DR          — one table, 🟢/🟡/🔴 per area, notes point at sections
## 1. Battery and charging
## 2. Sleep and memory
## 3. Disk
## 4. Open questions for the next run
```

Use the long form (numbered sections, coverage table, addendum) only when a flag fired
or the day genuinely has a finding. Section numbers must be sequential with no gaps,
and cross-references `§N.M` must match the headings — both are checked in §4.

Never quote a figure the digest did not print unless you measured it in this run, and
mark inference as inference.

## 4. Write, check, push

```bash
bash scripts/verify.sh                 # CSV row shape, section numbering, git state
bash scripts/verify.sh --remote        # ...plus local/remote byte match (after push)
git add data/history.csv && git commit -m "data: append ..."
git add daily/YYYY-MM-DD.md && git commit -m "status: ..."
git push origin main
```

One commit per artefact (CSV, du, README/docs, report) — the history is the point, not
the tidiness.

## 5. Hard rules

- **Never** publish a host name, IP, serial, UUID, or a process/application name. The
  collectors cannot emit them; a report written by hand can. Genericise as "a JVM",
  "a browser", "a container".
- `history.csv` columns are **append-only**. New columns go on the end so old rows stay
  parseable.
- A zero needs to be *earned*: if the instrument was asleep or blocked, it is not a
  zero, it is "not measured".
- Quote a window only if the log still covers it (`pmset` ~65 h, unified log varies).
