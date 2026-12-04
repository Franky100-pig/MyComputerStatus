# MyComputerStatus

A daily health log for my MacBook Air — battery wear, RAM pressure, thermal state, disk
headroom, and anything abnormal (kernel panics, memory-pressure kills, crash reports).

One markdown snapshot per day in [`daily/`](daily/), plus a machine-readable row per day in
[`data/history.csv`](data/history.csv) so trends can be charted over time.

> **Machine:** MacBook Air `Mac16,12` · Apple M4 (10 cores) · 16 GB RAM · macOS 26.5 (25F71)
>
> Only generic hardware facts are published. **No computer name, no network addresses, no serial
> number and no software / process names** appear anywhere in this repository — see
> [Privacy](#privacy).
> Users can change this repo accordingly if they want to establish name, addresses, and so on.
---

## What gets recorded

| Metric | Source |
|---|---|
| Battery charge, source, cycle count, max capacity, condition, temperature | `pmset -g batt`, `ioreg AppleSmartBattery`, `system_profiler SPPowerDataType` |
| **Charging behaviour**: plug-ins, sessions, top-off level, floor, fastest ramp, time on AC vs battery, charger bounces | `log show --predicate 'process == "powerd"'` via `scripts/collect_charging.py` |
| RAM used / pressure / swap / compressor | `vm_stat`, `sysctl vm.swapusage` |
| Load average, core count | `sysctl vm.loadavg`, `hw.ncpu` |
| Thermal throttling warnings | `pmset -g therm` |
| Disk usage, SSD SMART status | `df`, `diskutil info disk0` |
| Anomalies: kernel panics, Jetsam events | `/Library/Logs/DiagnosticReports/` (counted, never named) |
| Top CPU / memory processes | **never recorded** — see [Privacy](#privacy) |

## Layout

```
daily/YYYY-MM-DD.md      Human-readable daily report
data/history.csv         One row per day, stable schema (see header)
data/du-baseline.csv     One row per day, size of the 13 trees that could explain disk growth
scripts/collect.sh       Collects anonymous metrics as KEY=VALUE lines (no sudo needed)
scripts/collect_charging.py
                         Derives charging behaviour from the last N hours of the power log
scripts/charging_from_pmset.py
                         Rebuilds a powerd-shaped dump from `pmset -g log`, for when `log show` is denied
scripts/du_baseline.py   Records those 13 tree sizes (read-only, no sudo)
scripts/append_csv.py    Pipes collect.sh (and optionally collect_charging.py) into history.csv
scripts/show_names.py    LOCAL-ONLY unredacted view — never used by the daily run
```

## Reproducing a run

> **Running this daily?** Read [`RUNBOOK.md`](RUNBOOK.md) instead of this file — it is
> the checklist and it is 10× smaller. One command does the whole routine collection:
> `bash scripts/snapshot.sh` (add `--append` to also write the CSV row and the `du`
> baseline). This section is the long way round, kept because each piece is still
> usable on its own.

```bash
# Print today's metrics (anonymous by design: no names, no IPs, no serials)
bash scripts/collect.sh

# Append today's row to data/history.csv, charging columns included
{ bash scripts/collect.sh; python3 scripts/collect_charging.py; } | python3 scripts/append_csv.py

# Preview without writing
{ bash scripts/collect.sh; python3 scripts/collect_charging.py; } | python3 scripts/append_csv.py --dry-run

# Charging behaviour on its own, over an exact window
python3 scripts/collect_charging.py --since '2026-11-16 11:14:03' --until '2026-11-17 11:38:44'

# When `log show` is blocked ("Cannot run while sandboxed"), rebuild the curve from pmset
python3 scripts/charging_from_pmset.py --since '2026-12-01 12:00:23' > /tmp/synth.txt
python3 scripts/collect_charging.py --from-file /tmp/synth.txt \
    --since '2026-12-01 12:00:23' --until '2026-12-02 20:12:35'
```

**Order matters**: run `collect.sh` **before** any `log show` query. The scanner is a workload, and
it lands in `load_1m` if you take the snapshot while it runs — see
[Your own probes land in the numbers](#your-own-probes-land-in-the-numbers).

`collect.sh` is read-only — it never changes system state. It requires no `sudo`; the one thing
it cannot read without elevation is `powermetrics` sensor data, so thermal state is reported via
`pmset -g therm` instead.

`collect_charging.py` is likewise read-only and takes **2–4 minutes** on a 24-hour window,
because `log show` has to walk the whole unified log. Run it in the background rather than
chaining it behind `collect.sh` inside a timed script. Passing a pre-dumped log with
`--from-file` makes re-runs instant and keeps the numbers reproducible.

## Seeing the full detail locally (`show_names.py`)

The published log is anonymous **on purpose**, so it deliberately leaves out everything that
could identify the machine. If you want that detail for yourself — for troubleshooting, or just
to know what is actually running — use the companion script:

```bash
python3 scripts/show_names.py              # everything
python3 scripts/show_names.py --no-procs   # skip the per-process tables
```

**This script is not part of the daily run.** Nothing calls it, nothing schedules it, it writes
no files and it changes nothing on the system. It simply prints, to your terminal:

| Section | What it adds over the daily log |
|---|---|
| Identity & hardware | Computer name, local host name, model, chip, **full serial number**, hardware UUID |
| Network | every active interface with its IPv4 / IPv6 addresses, the default gateway, the Wi-Fi SSID |
| Battery & power | raw cycle count, design vs. max capacity in mAh, battery temperature |
| Memory | page-level breakdown, swap, compressor |
| Disk | volume usage, SMART status |
| System | boot time, uptime, load, thermal state |
| Processes | top 12 by CPU and by memory, **with real process names**, plus the running application list |

It needs no arguments and no `sudo`. Because the output **does** contain identifying data, treat
it like a password:

- ❌ do not commit it, and do not paste it into this repo, an issue, a gist or a chat
- ❌ do not redirect it into a file inside this working copy
- ✅ it is fine to read it on screen, or to send it to `pbcopy` / a scratch file outside the repo

> The output starts and ends with a `LOCAL-ONLY OUTPUT` banner so a pasted fragment is still
> recognisable for what it is.

## CSV schema

```
date,time,uptime_days,load_1m,load_5m,load_15m,mem_used_gb,mem_used_pct,swap_used_mb,
battery_pct,battery_cycles,battery_maxcap_pct,battery_cond,battery_temp_c,
disk_used_gb,disk_used_pct,disk_free_gb,ssd_smart,thermal_warning,panics,jetsam_24h,
top_cpu,top_mem,
ac_plugs,charge_sessions,topoff_pct,batt_floor_pct,charge_rate_max,time_ac_h,time_batt_h,
charger_bounces
```

The two `top_*` columns are **always empty**: process names are never recorded in this
repository. They are kept so the schema stays stable and historical rows stay comparable.

### Charging columns

Added 2026-11-17 and **appended to the end on purpose**, so the 23 leading columns kept their
positions and every earlier row still parses — those rows simply have blank cells, which is an
honest record of "not measured" rather than a fabricated zero.

| Column | Meaning |
|---|---|
| `ac_plugs` | Transitions **to** AC in the interval. A bouncing plug contributes several, so this is an upper bound on physical plug-ins — 2026-11-21 read `4` for two insertions. Compare with `charger_bounces` |
| `charge_sessions` | **Not** a count of charge sessions — it counts `handleChargingStateUpdate` posts matching `Charging Completed`, and `powerd` emits each post twice from two log sources. 2026-11-22 read `67` for **34** distinct events and **one** actual charge (§[below](#charge_sessions-counts-posts-not-sessions)) |
| `topoff_pct` | Highest charge **observed in the interval** — usually the ceiling a session reached, but on a day spent on battery it is simply the charge carried in from the previous day |
| `batt_floor_pct` | Lowest charge reached |
| `charge_rate_max` | Fastest ramp in one session, percentage points per hour. **Blind on a day with no power-source transition** — 2026-11-22 read `0.0` while the pack gained 5 points (§[below](#charge_rate_max-needs-a-plug-event)) |
| `time_ac_h` | Hours on AC |
| `time_batt_h` | Hours on battery |
| `charger_bounces` | Transitions within 10 s of each other — a contact fault, not a plug |

`time_ac_h + time_batt_h` should equal the report interval. When run without
`--since`/`--until` the script covers the trailing 24 hours at run time, so it can differ from
the report interval by a few minutes; pass both flags to make the arithmetic exact.

### A held charge leaves the charging columns *empty*, not zero

All three signals the collector matches — `Battery capacity change posted`, `Settings change for
power source`, `Charging Completed` — are **events**, and a pack sitting full on the adapter
generates none of them. 2026-11-29 was the first day in this log with the pack at 100 % from the
first minute to the last: **0** capacity records, **0** transitions, **0** charge posts across
24.6 h, against a `powerd` dump of 15 807 lines with 245–1 003 lines in every single hour. The
query was fine; there was nothing to find.

Until 2026-11-29 the collector turned that into `collect_charging: no battery samples in window`
and exited 1, leaving `topoff_pct`, `batt_floor_pct`, `charge_rate_max`, `time_ac_h`,
`time_batt_h` and `charger_bounces` blank with no explanation. A blank cell and a failed query
were indistinguishable. It now continues when **any** signal exists (curve, transitions, or a live
`pmset -g batt`), and:

- takes the initial source from `pmset -g batt` only when there is neither a sample nor a
  transition — the one case where "now" is legitimately also "then";
- **omits** `TOPOFF_PCT` / `BATT_FLOOR_PCT` / `CHARGE_RATE_MAX` when there is no curve, so the CSV
  gets a blank (honest: not measured) rather than a `0` (false: measured as nothing);
- emits `CURVE_SAMPLES` — a key, not a column — so the next reader can see whether a row's
  charging block rests on a curve at all. `append_csv.py` ignores unmapped keys.

Read the three-blank row as "the pack never moved", and check `CURVE_SAMPLES` in the same run's
stdout before assuming the collector failed.

> ⚠️ **A past window is not reproducible.** Re-running the 11-27 window after this patch moved
> `ac_plugs` 3 → 4, `batt_floor_pct` 36 → 35 and `time_batt_h` 18.2 → 18.3, because that window
> has 146 capacity samples and never enters the new branch — the `powerd` store had simply been
> rebuilt since. Quote historical figures **from the CSV**, never from a fresh query.

### `battery_pct` is a limit marker, not a measurement

The 85 % charge limit does not merely cap the charge — it **caps the published percentage**. This is
the second half of the story told in
[`topoff_pct` can be a charge limit](#topoff_pct-can-be-a-charge-limit-not-a-full-charge): there,
the pack is **on the adapter** and 85 % is the real level. Here the pack is **off the adapter**, the
limit is still what gets published, and the real level walks away underneath it.

On 2026-12-03 the machine left the adapter at 23:14 and ran on battery for ten hours; `pmset -g batt`
reported **85 %** at the start and **85 %** at the capture, and every Sleep record in between
carried `Using Batt (Charge:85%)`. The pack was not at 85 %:

| Register | At capture (09:15) | Reading |
|---|---|---|
| `CurrentCapacity` (published) | **85** | the limit |
| `AppleRawCurrentCapacity` | **3 201 mAh** | charge actually in the pack |
| `AppleRawMaxCapacity` | 3 943 mAh | full-charge capacity |
| ratio | **81.2 %** | true state of charge |
| `StateOfCharge` | **81** | agrees with the ratio |
| `DailyMaxSoc` | **84** | the pack's own daily max is below 85 |

Three things make this a real divergence rather than a stale read: the raw pair divides to 81 % and
the gauge's internal `StateOfCharge` says 81; the raw capacity moved **14 mAh in the four minutes
between two reads** (≈210 mA implied, against 390 mA instantaneous), so it is being updated while
the published number sat still; and the pack's own `DailyMaxSoc` is **84**, i.e. it never recorded
the 85 it was showing.

> ⚠️ **The decomposition of the gap is an inference.** The pack was held at the limit on AC until
> 23:14, so it was probably at ≈3 350 mAh (85 % of 3 943) at unplug — but **no raw register was
> read before the window closed**. 3 350 − 3 201 = 149 mAh over 10 h is **0.18 W**, the right order
> for a sleeping M4, which is why the inference is worth making; it is still not a measurement.
> What *is* measured is the endpoint, and it is 4 points below the published value.

Consequences for the columns, all of which are silent:

| Column | What it does on a limit-held day |
|---|---|
| `battery_pct` | reads the limit, so a whole night of drain looks like **no change** |
| `batt_floor_pct` | inherits it — the floor read **85**, the pack was at **81** |
| `charge_rate_max` | no rise ⇒ `0.0`, which is the "held" case below, not a slow charger |
| `topoff_pct` | still honest: the *limit* is a real fact, it just is not a charge level |

**The tell is a long flat run of `battery_pct` while `time_batt_h` climbs.** A pack cannot hold a
level for ten hours on battery; if the column says it did, read the registers:

```bash
ioreg -r -c AppleSmartBattery | grep -E 'AppleRaw(Current|Max)Capacity|CurrentCapacity'
```

Quote `AppleRawCurrentCapacity / AppleRawMaxCapacity` beside `battery_pct` on any day the limit is
on. On a limit-off day the two agree and the extra work is unnecessary — which is why it took a
window that **began on the adapter and ended off it** to see the divergence at all. A field read
only on a limit-off day cannot find it; a field read only while the pack is held shows 85 either
way; and a field read on any single day has nothing to compare against.

> ⚠️ Do not read this as a faulty gauge or a failing battery. The gauge is working: it publishes a
> deliberate ceiling. `MaxCapacity` was still 89 % on its 28th reading, the cycle counter was
> unchanged, and `TimeAtHighSoc` grew **76 s in three days** — a third of the machine agrees the
> pack never came near full.

#### `charge_rate_max = 0.0` with a *visible* curve

The held-charge rule above says a pack sitting on the adapter posts no events, so the columns go
blank. There is a second, narrower case: the pack is held **and the power source changes**, so the
curve has samples and the collector emits `0.0` instead of omitting the key. 2026-12-03 is the
example — `CURVE_SAMPLES = 2`, `topoff_pct = batt_floor_pct = 85`, `charge_rate_max = 0.0`.

A zero here is correct and distinct from both neighbouring meanings:

| Value | Meaning | Check |
|---|---|---|
| blank | not measured — no curve at all | `CURVE_SAMPLES` absent |
| **`0.0`** | **measured, and nothing rose** | **`topoff_pct == batt_floor_pct`** |
| `3.2` – `21.7` | an ordinary ramp | — |
| `28.4` – `73.7` | a short-window or gauge artefact, **not** a charger | read the curve line by line |

### `disk_free_gb` is not the complement of `disk_used_gb`

`disk_used_gb` is measured on `/System/Volumes/Data` (`df -k /System/Volumes/Data`), while
`disk_free_gb` is the container-wide available figure. The two therefore do **not** add up to the
capacity, and they can move in very different directions: on 2026-11-20 the Data volume grew
**5.8 GB** while free space fell **16.1 GB**, because a prepared macOS update had written
**15 GB** into `/System/Volumes/Update` — a different volume in the same container. Reading the
gap as a leak, or as "used" minus "free" as the disk size, will be wrong. Check
`df -h /System/Volumes/Update` before concluding anything from a large free-space drop.

> ⚠️ **`diskutil apfs listSnapshots /System/Volumes/Data` can say "No snapshots" when there
> are three.** The update snapshots belong to the *volume group*, not the Data volume alone;
> `tmutil listlocalsnapshots /` lists them (verified 2026-11-23). Do not read "no snapshots" as
> "the staged update was released".

> ⚠️ **Use `df` or `du -sx`, never `du -sh`.** `/System/Volumes/Update` has two other filesystems
> mounted *inside* it — the sealed system volume (16 GiB) at `Update/mnt1` and a support volume
> (2.1 GiB) at `Update/SFR/mnt1` — and plain `du` follows into them. On 2026-11-22 `du -sh` read
> **15 G** for a volume that `df` measured at **967 MiB**. The number looks exactly like the
> 11-20 update payload and is not.

> ⚠️ **`du` on macOS counts 512-byte blocks by default, not 1 KiB.** `du -sx /System/Volumes/Update`
> prints **1974320**, and that is **964 MiB**, not 1 928 MiB. Six daily reports read the raw count as
> KiB and concluded that `df` and `du` disagreed by 2× on the update volume; corrected 2026-11-27.
> Pass `-m` (megabytes) or set `BLOCKSIZE=1024` if you want a number you can divide by 1024, and
> check the unit before reporting a discrepancy — a 2× gap between two tools measuring the same
> volume is almost always a block-size misreading, not a filesystem fact.

**A rise inside the Data volume has no explanation in this schema.** On 2026-11-28 used went
**287.82 → 289.22 GB** and free **135.93 → 134.53 GB** in the same interval, i.e. **+1.40 GB used
and −1.40 GB free**, with the VM volume unchanged at 2 GB — so the "container moved space between
volumes" reading that explained the previous two days does not apply. `~/Downloads` had **0 files**
modified in 24 h, so downloads were not it; the two largest trees are application containers
(**28.8 GB**) and application support (**21.6 GB**), and neither has a baseline anywhere in this
repo. The CSV's single `disk_used_gb` column cannot attribute a delta, so the honest entry is
"grew, cause unknown" rather than a guess. Re-record `du -sx -m` for the three largest trees
periodically if the number starts moving daily.

**It then moved daily: +1.40 GB on 11-28 and +3.78 GB on 11-29** (289.22 → 293.00 GiB used,
134.53 → 129.75 GiB free). The second day's suspects were all measured and all came back empty —
`~/Downloads` 13.0 GiB with two files touched totalling 3 MB, `~/Library/Containers` 28.4 GiB with
its largest child untouched since 10-11, `/Users/Shared` 44.7 GiB untouched since 07-10 — and the
1 GB the swap pool did grow sits on `/System/Volumes/VM`, which the Data volume does not count. A
prose checklist re-measured from scratch every day cannot answer this, because there is nothing to
subtract from. So 2026-11-29 added the baseline instead of another paragraph:
`scripts/du_baseline.py` writes one row per run to `data/du-baseline.csv` over a **fixed** list of
13 paths (home, Library and its four largest children, Downloads, Documents, `/Applications`,
`/Library`, `/private/var/folders`, `/var/db/diagnostics`, `/var/vm`, the swap volume).

> ⚠️ **`du`'s exit code is not its answer.** `du` returns **1** whenever any descendant is
> unreadable, which on macOS is every TCC-protected directory (`Photos Library.photoslibrary`,
> `CallHistoryTransactions`, `/System/Volumes/Update/Hardware`) — and it still prints a correct
> total for everything it could read. The first version of `du_baseline.py` treated exit 1 as
> failure and wrote eight blanks. Judge success by **stdout**, and treat the result as a small
> **consistent** undercount: fine for day-over-day deltas, wrong if quoted as an exact size.

> ⚠️ **The 13 paths are nested — do not add them up.** `home` contains `Library`, which contains
> `Containers`, `Caches` and `Application Support`. Summing all thirteen counts those bytes up to
> four times, so a "13-tree sum" is an **upper bound, not a size**, and comparing one against a `df`
> delta is comparing a double-counted number to a single-counted one. The addable set is the **top
> level only**: `home`, `Applications`, `/Library`, the four `/var` trees and the swap volume —
> **180 104 → 180 176 MiB, +72 MiB** on 2026-12-02 when the naive sum read +553. Earlier reports
> quote "13-tree sum" figures; read those as directional and use the nested rows only to attribute
> *where* inside `home` a change happened.

> ⚠️ **mtime is not creation time.** Asking "what was written today" with `find -newermt` misses
> every file that arrived inside an archive, because extraction preserves the timestamp stored in
> the `.zip`/`.tar`. On 2026-11-29 that sweep found **16.6 MiB** in the game directory and **no file
> above 200 MiB** anywhere on the Data volume, while the same question asked by **birth time**
> (`st_birthtime`, `stat -f %SB`) returned **3.07 GiB in 37 264 files**. Use birth time for "what
> appeared", mtime for "what was touched", and say which one produced the number.

The 3.07 GiB answer is worth keeping, because it is the shape of this column's growth on any working
day rather than an anomaly: **974 MiB** of it was a Python package cache rebuilt that afternoon
(three throwaway environments, wheels stored twice — once unpacked, once hardlinked), 480 MiB
application containers, 436 MiB system and browser caches, 620 MiB of WorkBuddy session backups,
logs and app state. Where a user suspects a game install instead: the game tree was **1 027 MiB and
two months old**, its `mods/` directory held eight jars totalling **21 MiB**, and **11.3 MiB** of
that was new in the window — 0.3 % of the day's growth. Per-file sums also **double-count
hardlinks**, so the birth-time figure is an upper bound and `du` is the one that matches `df`.

### `charge_rate_max` needs a *rise*, not a plug event

`collect_charging.py` scores a ramp **inside an AC segment**, measured from the charge level in
force at the segment's start to the peak reached before it ends. It does not require a
power-source transition to open that segment: if the machine is already on AC when the window
begins, the segment runs the whole window and is scored all the same.

**This section previously claimed the opposite** — that a machine plugged in for the whole
interval has no segment and therefore reads `0.0`. 2026-11-28 refutes it: `ac_plugs = 0` over
24.2 h AC, and the column read **16.3** from a clean 55 → 100 % ramp inside the single
whole-window segment. The condition that actually produces `0.0` is a segment with **no net rise**
above its starting level, which is what a held charge looks like:

`0.0` therefore means "no ramp was measurable", not "the battery did not charge". On 2026-11-22
`ac_plugs` was `0`, `charge_rate_max` was `0.0`, and the pack still went **80 % → 85 % in 43 m
53 s**: an average of **6.8 pts/h**, with **14.1 pts/h** in the steady part and a **27-minute**
first percent. The peak there was 85 against a start of 85 — the pack refilled to the band it
started in, so there was nothing to score. Never compress a multi-point refill into one rate, and
the first point after a hold costs far more than the rest and drags the average down by a factor
of two.

Seven days of measurements on the same pack and, as far as this collector can see, the same adapter
give **12.0, 15.4, 16.3, 18.9, 20.1, 21.1** pts/h whole-session and **14.6, 22.4, 22.5** pts/h for
the steady middle. The 22.4/22.5 pair looked stable enough on 11-25 to be written down as "the only
stable figure"; 24 hours later the same measurement read **14.6**. A seventh day (11-27) then
produced **20.9, 19.0 and 15.6** in three sessions on the same adapter, at the highest 1-minute load
of the week; an eighth produced **16.3** at a mid-range load. No covariate in this log (time of day,
starting charge, reap activity, load) tracks the spread — 11-24 charged at 21.1 pts/h with a
1-minute load of 1.74 and 11-27 charged at 20.9 with 3.82 — and adapter wattage is deliberately not
read (see [Privacy](#privacy)), so a lower-rated brick or a hub in the path is invisible here.
Treat the column as a **range, not a value**, and do not derive a charging-time estimate from a
single day.

**A third state joined on 2026-11-29: blank.** With no capacity record in the window there is no
start level and no peak, so the honest cell is empty — "not measured" — and the collector leaves it
empty instead of writing `0.0`, which would assert that a pack on AC at 100 % failed to gain a
point. Blank and `0.0` are now different claims: `0.0` = measured, no net rise; blank = nothing to
measure. Today is the first row in the CSV where this column is blank rather than a number.

### The column measures the *gauge*, not the charger

On 2026-11-30 the column read **73.7** — 3.5× the fastest rate in the archive — from a pack that
went **46 → 85 % in 31 m 46 s** (one point every 31–81 s, no plateau at the top). It was not a
fast charger. Three readings taken while the same pack was charging two hours later contradicted
it:

| Check | Reading at 78 % | What 73.7 pts/h would require |
|---|---|---|
| `ChargingCurrent` | **1 324 mA** at 12.4 V ≈ 16 W | ≈ 3 000 mA — 39 % of 4 078 mAh is 1 590 mAh, which 1 324 mA cannot deliver in 32 min |
| `AppleRawCurrentCapacity` | 3 039 → 3 062 mAh in 5 m 40 s ≈ **244 mA** effective | ~50 mAh/min, i.e. 1 590 mAh over the same 32 min |
| `AvgTimeToFull` for 7 points | **2 h 10 m = 3.2 pts/h** | 5 m 40 s |

`CHARGE_RATE_MAX` differences a percentage series, and a percentage series can jump when the gauge
re-anchors — after a long discharge the controller can lift its estimate from 46 % to 85 % in half
an hour without moving 39 points of energy into the pack. The raw-current row is the discriminator:
a figure expressed in percent cannot be checked against a figure expressed in mAh unless you do it,
and when you do, the percentage is the one that is wrong.

So the column's true range is now **3.2 – 73.7**, which is not a range at all: it holds a real
charging speed on most days and a gauge correction on this one. Quote it with `ChargingCurrent`
beside it, and prefer `AvgTimeToFull` when the question is "how long until it is full".

### `batt_floor_pct` can sit 2 points above the register

The floor is taken from the capacity curve, and the curve only moves while the machine is awake —
the same limitation documented above for charging. On 2026-11-30 the lowest record was **46 %** at
14:59:21, while `IORegistry`'s `DailyMinSoc` read **44**. The missing dip fell inside a **5.9-minute
sleep block** (15:02–15:08), so no record was posted for it.

Both numbers are right and they answer different questions: the CSV's `batt_floor_pct` is "lowest
level the system reported while awake", and `DailyMinSoc` is "lowest level the gauge registered".
Quote the column, and check `DailyMinSoc` before claiming a discharge never went lower.

### `ac_plugs = 0` is ambiguous — read `time_ac_h` with it

`ac_plugs` counts transitions **to** AC. Both a day that never left the adapter (2026-11-22:
`0`, 24.3 h AC) and a day with exactly one unplug and no re-plug (2026-11-23: `0`, 9.4 h AC /
16.5 h battery) read `0`. Use the two time columns to tell them apart; their sum should equal
the report interval. 2026-11-28 is a third case of the same `0` — 24.2 h AC, 0.0 h battery — and it
differs from 11-22 in every other column: `topoff_pct` 100 instead of 85, `charge_rate_max` 16.3
instead of 0.0, because one day ran a full charge and the other held a limit. With
`time_batt_h = 0.0` there is no discharge window at all, so no asleep/awake discharge rate is
computable that day — say so rather than dividing by zero.

Until 2026-11-23 those columns could also be flatly wrong. `collect_charging.py` seeded the
pre-transition segment from the **first capacity record**, but a held charge posts no capacity
record until something changes — so on 11-23 that record was the detach itself, marked
`Batt`, and the first 9.4 h on AC were counted as battery (`TIME_AC_H=0.0`, `TIME_BATT_H=25.9`).
The collector now infers the pre-transition source by inverting the first transition when no
capacity record predates it, and clips segments to the requested window (an `--until` before a
transition used to yield a negative duration). Days whose first capacity record predates their
first transition take the unchanged path.

### `topoff_pct` can be a charge limit, not a full charge

On most days `topoff_pct` is simply the highest level a charge session reached. On a machine with
an **85 % charge limit** it is instead the limit itself: on 2026-11-21 the pack was plugged at
89 %, went straight to `Charging Completed Limited`, and sat at exactly **85 % for 86 minutes**
with `ChargingCurrent = 0` and `NotChargingReason = 0x01000000` while `pmset` reported
`AC attached; not charging`. The same machine charged through 85 % to **100 %** on 11-19 and
11-20, because macOS lifts the limit periodically for a full calibration charge. So a flat
`topoff_pct` of 85 is a deliberate hold, not a stuck battery, and the two days cannot be compared
without knowing which state was in force.

On **2026-11-27** the log finally caught the transition itself. The sequence was: `Charging Completed
Limited` at 09:24:26 with the pack at 85 %, unplug at 10:01:04, **plug in at 10:13:55**, then nine
seconds later

```
2026-11-27 10:14:04.492087  [com.apple.powerd:charging] SOC limit disabled
```

followed by fourteen capacity records climbing 86 → **99 %**, where the pack was unplugged at
11:07:19. `DailyMaxSoc` in `IORegistry` independently reads **99**. So the observable for a lifted
limit is that single line in the `powerd` **`charging`** category — not `batterychargingstate`.

Two cautions, both learned the same day:

- **`SOC limit disabled` also prints on battery**, where the limit is simply not in force and the
  line means nothing. It appeared three times in 24 h — 01:10:37 and 10:10:02 (both on battery),
  10:14:04 (charging). Only the third one is evidence.
- **The value is redacted.** The policy arrives as `received SOC limit from <pid>: <private>` and
  `SOC limit policy:<private>`, so "the OS decided to recalibrate" and "the limit was switched off by
  hand" are indistinguishable from the log. Full charges on 11-19, 11-20, 11-21, then five days at
  85, then 11-27 fits a six-day recalibration cadence — but a cadence inferred from four points is a
  hypothesis, not a mechanism.

The cost of a lift is measurable for the first time: on 11-27 the pack sat **above 90 % for 3 h 4 m**
(2 h 1 m awake, 1 h 3 m asleep). `LifetimeData.TimeAtHighSoc` in `IORegistry` now has data to compare
against the next one.

**2026-11-28 settled both open questions, and the cadence was the wrong one.** The limit stayed
off: the pack went **55 → 100 %** in 2 h 45 m and the only state post in 24 h read plain
`Charging Completed` — with **no `Limited` suffix at all**. That absence is better evidence than
the `SOC limit disabled` line, which prints on battery too and whose value is redacted. So read
`topoff_pct = 100` with a missing `Limited` post as "limit off", and `topoff_pct = 85` with a
`Limited` post as "limit on".

The proposed six-day recalibration cadence (`11-19/20/21 → five days at 85 → 11-27`) predicted
the next full charge around 12-02; it arrived the next day. **Two consecutive full charges is not
a cadence**, and the four-point hypothesis is withdrawn. `SOC limit disabled` is a state change,
not a schedule — which also means `topoff_pct` cannot be forecast from its own history.

### The "85 % hold" is a band, not a level

A charge limit is not a flat line. On 2026-11-22 the machine spent the whole 24.3 h interval on AC
with **zero power-source transitions**, and the pack still moved: it drifted **85 % → 80 % over
22 h 22 m** (0.224 pts/h) and was then **re-filled to 85 % in 43 m 53 s**. 80 % is where the
charger re-engages, so the observable is a **hysteresis band 80–85**, not a fixed 85.

Two consequences for anyone reading the curve:

- The drift is not 5 % of the pack's energy. 5 points on a ~47 Wh battery is 2.4 Wh — about twenty
  minutes of idle use — spread over a day in which the system ran from the adapter. It is gauge
  drift under a hold, and the refill is the gauge being re-anchored.
- `batt_floor_pct` on such a day is the **bottom of the band** (80), not a discharge floor. Compare
  it with 2026-11-21's `36`, which was real use, only after checking `time_batt_h`.

**The band is a property of the limited state, not of the pack.** On 2026-11-28 the limit was off
and the machine sat on AC at a reported **100 % for 21 h 25 m** with **no capacity record at all**
— 36 records in 24 h, the last one at 22:55:53 — while `ChargingCurrent` read `0 mA`,
`IsCharging` read `No` and `NotChargingReason` `0x400001`. So:

- **A flat 85 with a `Limited` post** is hysteresis: the charger re-engages at 80.
- **A flat 100 with `Charging Completed`** is charging disabled: the pack is not being topped up
  and there is no band to observe.

The missing 3 points went into the *other* register: `StateOfCharge` reads **97** under a
published `CurrentCapacity` of 100. A flat level therefore never means "nothing happened" — check
which of the two states is in force, and compare `StateOfCharge` before concluding the pack did
not move.

### `charge_sessions` counts posts, not sessions

`powerd` emits each `handleChargingStateUpdate` line **twice** — two log sources carry the same
microsecond timestamp — and it re-asserts the limit state at every maintenance wake. On
2026-11-22 the column read **67** for **34** distinct events: 33 `Charging Completed Limited`
posts (one per dark wake, in step with the 15-minute sleep metronome) plus **one** genuine
`Charging`. So the column is a measure of state-machine activity, not of charging. Read it
alongside `ac_plugs`; when `ac_plugs = 0` there cannot have been more than one session no matter
what this number says.

The inflation is specific to the **limited** state: on 2026-11-28, with the limit off, the column
read **1** for one session across 24.2 h on AC and eleven hours of sleep. So a large
`charge_sessions` under a small number of real sessions is itself evidence that a charge limit is
in force — the re-assertion, not the charging, is what generates the posts.

### Capacity records stop while the machine sleeps

`powerd` posts `Battery capacity change` only when the gauge moves **while awake**. A charge that
happens during sleep therefore appears as a single jump: on 2026-11-21 the curve went **63 % →
72 % in 16 minutes**, which is 34 pts/h — impossible on the 20 W adapter in use, and an artefact
of the maintenance-sleep cycles in between. Never compute a rate across a sleep gap in the
capacity curve. `collect_charging.py` sidesteps this by measuring from the charge level at
plug-in to the peak reached before unplug, both of which are awake endpoints.

### The swap pool shrinks without a reboot

The pool is dynamic in **both** directions, and the daily report once claimed otherwise. On
2026-11-22 macOS grew it from 2 048 MB to 3 072 MB by creating `swapfile2`; the 11-23 report
concluded "the pool never shrinks without a reboot, so 3 072 MB is the new floor until the next
restart". Twenty-four hours later, with the boot epoch unchanged at 17.9 days, `swapfile2` was
**gone** — `/System/Volumes/VM` mtime `22:37:45`, `vm.swapusage` back to `total = 2048.00M`, and
only `swapfile0` / `swapfile1` left. The kernel took the file back because it was entirely unused
(1 237 MB used of 3 072 MB leaves a whole 1 024 MB file empty).

So `swap_used_mb` can fall in two completely different ways, and the sampler's flow counters are
the only way to tell them apart:

- **Paged in.** `swapins` rises by roughly the amount `used` falls. The memory came back.
- **Discarded.** `swapins` and `swapouts` barely move. Pages left swap because the VM objects that
  owned them were destroyed — memory freed, not migrated. On 2026-11-24 `used` fell **1 786 MB**
  while `swapins` moved only **370 MB** and `swapouts` **84 MB**, so ~1.4 GB was discarded.

Read `sysctl vm.swapusage` together with `ls -l /System/Volumes/VM` and the file dates. A pool that
changed size without a boot-epoch change is a shrink or a grow, never a reboot — and a `used` figure
that drops is not automatically a recovery.

The pool then **grew back** on 2026-11-25: `swapfile2` re-created at `13:04:35`, `total` back to
3 072 MB, boot epoch unchanged at 18.9 days. Six days of this column therefore read
2 048 → 3 072 → 2 048 → 3 072 with no restart anywhere, which is the useful conclusion: **the pool
is allocated to fit the working set and returned when a whole file falls idle. It has no floor and
no ceiling worth quoting — track `used`, not `total`.**

It grew once more on **2026-11-26**, to **4 096 MB**, with `swapfile3` created at `12:57`. This
time the ordering is cleaner than "after the plug-in": the sampler rows at 12:51:45 and 13:06:45
bracket the file's birth, and between them swap used rose **502 MB** while **510 MB** was written
out and the compressor fell 0.62 GB. The file was created **inside** an eviction, not after a
power event, which supports the simplest reading of all five changes: the kernel adds a swap file
when it needs the room.

**A release can take two files at once.** At **21:55:12 on 11-26** `/System/Volumes/VM`'s mtime
moved and *both* `swapfile2` and `swapfile3` disappeared, taking the pool from 4 096 MB back to
**2 048 MB** — ten minutes after the 21:44:30 reap burst began (100 idle kills, 21:44:30 →
21:46:10) and inside a 15-minute sampler gap in which swap used fell **2 629 → 1 026 MB**. So the
pool follows the **working set**, in both directions, on a scale of minutes:

| Day | Change | Trigger | Ordering |
|---|---|---|---|
| 11-22 | 2 048 → 3 072 | `swapfile2` born | not established |
| 11-23 | 3 072 → 2 048 | `swapfile2` deleted | file entirely unused |
| 11-25 | 2 048 → 3 072 | `swapfile2` re-born | 14 min after a plug-in, inside a burst |
| 11-26 | 3 072 → 4 096 | `swapfile3` born | inside an eviction |
| **11-27** | **4 096 → 2 048** | **both extra files deleted** | **10 min after a reap burst** |
| **11-28** | **2 048 → 2 048** | **no change** | pool held a second day; no ~13:00 growth |
| **11-29** | **2 048 → 3 072** | **`swapfile2` born 18:53** | **between two 30-min reap episodes** |

**But a reap does not imply a release.** On 2026-11-28 the machine ran the same 100-kill episode
(18:22:27 → 18:24:06) and the pool **did not move** — `/System/Volumes/VM` kept its 11-27 21:46
mtime and `swap_used_mb` fell only 209 MB, of which 47 MB was paged in and 0 MB written out. So the
reaper is *sometimes* the visible half of a refit (11-27) and sometimes an event with no visible
consequence at all (11-28). The 100-kills-in-100-seconds shape is now two for two and looks like a
**cap plus a 1-second pacer**; what fires it is still unknown.

The 11-29 growth is the first one that happened **inside sustained pressure** rather than at a
power event: `swapfile2` was born at 18:53, between the 18:39:11 and 19:47:33 reap episodes, while
the sampler watched swap climb **1 172 → 1 790 MB** across the same minutes. Nothing was plugged
(all day), nothing rebooted (boot epoch unchanged), and the machine had been awake for hours. That
is the third confirmation of "the kernel adds a file when it needs the room", and the cleanest one
yet, because the only variable that moved was the working set.

A fourth direction is worth naming, because it looks like the two above but is not:

- **Evicted.** `swapouts` rises by roughly the amount `used` rises, and the compressor falls.
  On 2026-11-25 the machine wrote **85 660 pages (1.31 GiB)** to disk between 13:00 and 13:15
  while the compressor dropped 7.43 → 6.06 GB and `swapins` moved **85 pages**. That is compressed
  memory moving to disk under real pressure, not a release and not a discard.

### `DIAG_24H` counts analytics payloads, not failures

`.diag` files are not only failed `sysdiagnose` attempts. The per-user diagnostics store also
receives `bug_type 226` health/telemetry summaries, which macOS writes **in a burst of six to
ten files a few seconds after each wake** — expected, benign, and periodic. Because `collect.sh`
can sample mid-burst, the same wake can read as 2 or as 8 depending on which second it was
taken. Treat `DIAG_24H` as "diagnostic payload files touched in the last 24 h", not as an
anomaly counter; real incidents are visible as panics and as `killing_*` records in the log.

The trigger is not always a wake. On 2026-11-24 the two bursts in the interval began **10 s after**
a plug-in at 10:10:04 and **10 s after** a plug-in at 19:43:56, with the machine awake throughout.
Check the power-source transitions before blaming a wake.

**The plug explanation survived four days and then failed its null test.** On 2026-11-28 there was
**no power transition of any kind** in 24.2 h — `AC_PLUGS = 0`, an empty `Settings change for power
source` grep over 15 968 `powerd` lines — and the same **eight `SFA-*` payloads** still arrived, at
19:35:13–17. Four coincidences (10 s, 10 s, 10 s, 8 s after a plug) are not a mechanism; the plug
was a covariate of days on which the machine was being plugged in at all. The burst's real trigger
is unknown, and the honest description is "a burst of 6–10 files a few seconds wide, at a time this
log has not predicted".

There is a third way to read `0`: **the store can be reset out from under you.** On 2026-11-22 the
system-wide directory was re-created at 11:18 and every file in it — including the previous day's
8 — was gone, so `DIAG_24H` and the `.ips` count were both zero with no change in machine health.
Check the directory's own mtime before concluding that nothing was written.

And a fourth, on 2026-11-26: the store can be **deleted outright**, with the parent rebuilt around
an empty `CrashReporter` subdirectory. Both `/Library/Logs/DiagnosticReports` and
`~/Library/Logs/DiagnosticReports` were absent, neither had a `.diag` or `.ips` anywhere under it,
and `/Library/Logs` carried an mtime of 17:00:13 with `~/Library/Logs` at 19:57:03 — each matching
the creation time of the `CrashReporter` directory inside it. `find` on a missing directory returns
nothing, so `PANIC_FILES`, `JETSAM_24H` and `DIAG_24H` all read `0`: a deleted store produces the
same row as a clean day.

`collect.sh` therefore emits a fourth key alongside the counters:

```
DIAG_STORE=present | one-missing | absent
```

It is **not** a CSV column — `append_csv.py` ignores keys it does not map, so historical rows keep
their shape. Read the three zeros as "no events" only when `DIAG_STORE` reads `present`; when it
reads `absent`, the honest value is *unknown*, and the report should say so instead of scoring a
good day. Note that a `per-process-limit` kill still leaves a `killing_specific_process` line in
the kernel stream, so that one check survives the store's disappearance.

**`present` is not the same as "all day".** The stores came back on 2026-11-27 with *birth* times of
15:46:23 (system) and 19:39:23 (user), and every file in them dated from 19:39 — no backfill, no
recovery of the 11-26 window. A store that is 31 minutes old can only report on 31 minutes, so
`present` converts *unknown* into *known-partial*, not into *known-clean*:

```
stat -f "birth=%SB mtime=%Sm %N" ~/Library/Logs/DiagnosticReports
```

Check the birth time alongside `DIAG_STORE`, and state the covered window in the report rather than
the interval. The re-creation was itself done by the post-plug-in `.diag` burst — the same eight
`SFA-*` payloads that appear in `DIAG_24H` are what re-materialised the directory.

### Count kills by `killing_idle_process`, not by `killing`

The kernel writes **two** log lines per reap, about a second apart:

```
memorystatus: killing (idle) <name> [<pid>] due to idle-exit (9)
memorystatus: killing_idle_process pid <pid> [<name>] (idle-exit 0 29294s rf:- type:daemon) 3008KB - memorystatus_available_pages: 424482
```

Grep for `killing` and every kill counts twice — on 2026-11-25 that is 2 233 lines for **1 117**
actual kills, which silently doubles the reported rate to 92/h. Count lines matching
`killing_idle_process` (idle reaps) plus `killing_specific_process` (cap and pressure reaps), and
verify the two halves of an episode pair up. This is the same log-format doubling documented for
`charge_sessions` above, in a different subsystem, and it is the third place in this collector
where counting lines instead of events gives exactly 2×.

A `per-process-limit` kill also produces a `JetsamEvent-*.ips` in
`/Library/Logs/DiagnosticReports` (bug type 298) which macOS later moves to `Retired/`. The
`.ips` and the kernel line describe the same event; count it once.

**But the two do not always both exist.** On 2026-11-28 the kernel stream recorded **two**
`per-process-limit` reaps (22:26:45 and 17:53:02) while `JETSAM_24H` read **0**, because the system
store was rebuilt at **19:51:33** — after both events — and took their reports with it:

| Event | Kernel record | `.ips` |
|---|---|---|
| `per-process-limit` #1 | 11-27 22:26:45, 15 360 KB, 597 782 pages avail. | **destroyed with the old store** |
| `per-process-limit` #2 | 11-28 17:53:02, 15 792 KB, 585 594 pages avail. | **destroyed with the old store** |

So `JETSAM_24H` is a count of **survivors**, not of events, and on a day with two store rebuilds it
is close to meaningless. The kernel line is the durable record: it lives in the unified log, needs
no directory to exist, and carries the available-pages figure the `.ips` was wanted for. Read the
zero as "no report survived" and quote the kernel count alongside it.

**Then the 100-cap became a schedule.** 2026-11-29 recorded **1 734** idle reaps in **20 episodes**
between 10:01:38 and 19:48:56, fourteen of them delivering 99–100 kills in 99–100 seconds — one
kill per second, stopping dead at the cap, never spilling into a 101st. Six episodes started
exactly **30 minutes** apart (14:17:51, 14:47:51, 15:18:46, 15:48:46, 16:18:46, 17:21:24), and the
1 734 kills over 9.79 awake hours work out to **177/h**, fifteen times the 11-25 rate. That is not
a reap, it is a timer. Three candidate explanations died on the same day's evidence:

| Candidate | Refutation |
|---|---|
| Memory scarcity | the one `per-process-limit` line reports **449 393 pages (6.86 GiB) available**; every episode fired with GiB free |
| A plug event | **0** power transitions in 24.6 h — there was no charger activity to follow |
| A sleep boundary | all 20 are inside awake stretches, but the 2 h 8 m awake stretch from 21:34 to 23:42 produced **none** |

Awake is necessary and not sufficient. What survives is a periodic pressure timer that runs while
the machine is up, and why it started at 10:01 — twelve minutes before swap began climbing — is
not answerable from this log. 1 729 of the 1 731 parseable PIDs were distinct, so the population
really does regenerate between episodes rather than the same processes being retried.

### The reaper has two modes, and only one of them is paced

2026-11-30 produced the first episode that breaks the shape described above, and it arrived in two
clearly separated phases:

| Phase | Window | Kills | Rate |
|---|---|---|---|
| paced | 13:44:35 → 13:45:29 | **55** | exactly 1 per second |
| burst | 13:45:30 | 35 | 35 /s |
| burst | 13:45:31 → 13:45:32 | 1 + 6 | — |
| burst | 13:45:33 | 43 | 43 /s |
| burst | 13:45:34 | **100** | **100 /s** |
| burst | 13:45:35 → 13:45:36 | 75 + 52 (2 s) | 64 /s |

**367 kills in 61 seconds**, after which the episode simply stopped. So "100 per episode, one per
second" is not a cap on the mechanism — it is a cap on the *paced phase*. Something switches the
reaper into a purge some time after the paced phase has run, and in that mode 100 processes can go
in a single second.

Two other things are new in that episode and change how the lines should be counted:

| Reason | Count | Process age |
|---|---|---|
| `idle-exit` | 483 | up to 4 655 s |
| **`jettisoned`** | **305** | **115 of them 0 s** |

`jettisoned` is absent from every earlier day in this log, and the zero-second ages mean the
processes were reaped **as they launched** — the kernel refusing to let new helpers start, not
sweeping idle ones. It is the closest this log has come to observing a jetsam policy from the
`memorystatus` stream without a single `.ips`.

And the two-line pairing broke: the episode wrote **367 `killing_idle_process` lines and only 62
`killing (idle)` status lines**, so `grep killing` came to **1 272** for **788** kills — a ratio of
**1.61×**, not the 2.00× documented above. Read the rule as directional rather than exact: the
status line is **not** written for every kill, so counting lines under-reports and counting
`killing_idle_process` is the only authoritative figure.

### A 1-minute sleep timer manufactures the sleep statistics

Four weeks of `daily/` reports describe sleep blocks as if the machine were deciding when to nap.
On **2026-12-03** a `pmset -g custom` check showed why it napped so often:

```
Battery Power:
 sleep                1
AC Power:
 sleep                1
```

**Sixty seconds.** Any pause longer than a minute produces an `Entering Sleep state` record, so the
block count in this log measures the *idle timer*, not user behaviour, and the median block length
measures the **`rtc` wake cadence** that ends it (16.6 min on 12-03). The two settings describe the
same oscillation from opposite ends:

| Setting | Governs | Observable in this log |
|---|---|---|
| idle sleep timer (**1 min**) | when the machine **leaves** | why there are 40–190 blocks a day |
| `rtc/SleepService` cadence (**≈16 min**) | when it **wakes** | the median block length |

Two consequences for reading any sleep section here:

- A "quiet night" and a "chattery night" can be the same machine — only the idle timer and the
  rtc cadence changed.
- A 98 %-asleep night with the lid open is not a user who left; it is one minute of inactivity
  repeated.

Read `pmset -g custom | grep -E "^ ?sleep"` **before** interpreting a block count, and record the
value alongside the numbers the way `time_batt_h` is recorded. Without it, the same 44 blocks can be
read three different ways — a user habit, a hardware fault, or a setting — and only one of those is
testable from the log.

### Check log retention before quoting a window

Both log stores are circular and both shrink without warning. `pmset -g log` held **65.6 h** on
2026-11-21 and **14.4 h** on 2026-11-22, having rotated overnight; the unified `sleepWake` stream
held 24.0 h. Always read the first line of the file you are about to parse, and say which stream
the sleep numbers came from. When both cover the interval, cross-check them: on 11-22 the two
independent sources produced the same **51 blocks** and totals **0.1 min** apart (9.879 vs
9.880 h).

Rotation is not the only way to lose the store. On **2026-11-26** `pmset -g log` printed one
record from 15:29:51 and four minutes later returned `Error - no messages found in PM ASL data
store at: /var/log/powermanagement` — the **directory did not exist**. A rotated store still holds
tens of hours; an empty one holds nothing, and the difference matters because "0 % asleep" is a
very different claim from "no data". Check that the *store exists*, not just that it is old:

```bash
ls -ld /var/log/powermanagement        # a missing dir = pmset is blind
pmset -g log | head -3                 # banner + first record, or the error line
log show --last 24h --predicate 'subsystem == "com.apple.powerd" AND category == "sleepWake"' | head -3
```

On that day the `sleepWake` stream still held the full 24.0 h and was the only usable source for
the sleep numbers — the report says so rather than presenting the two as equivalent.

A store that reappears is **not** a store that came back. On 2026-11-27 `/var/log/powermanagement`
existed again (directory mtime 14:34) but its oldest record was **15:55:30** — 3 h 3 m of a 24.1 h
interval, 12.6 %. The eleven hours of 11-26 that the deletion destroyed were destroyed; the recovery
is always forward-only. Read `pmset -g log | head -3` for the first record, never `ls` alone, and
when the coverage is that thin say so in the header rather than in a footnote.

Retention across seven consecutive runs: **14.4 h → 7.7 h → 35.6 h → 59.7 h → empty → 3 h →
8.5 h**. There is no trend to design around, which is the practical argument for taking sleep
accounting from `sleepWake` every day instead of choosing per run. On 2026-11-28 the 8.5 hours were
enough for the best cross-check in the archive — **5 of 5** blocks matching to within 0.3 s — while
still leaving the night, 65 % of the interval, outside the store's reach.

### The power log outlives the unified log

Since 2026-12-01 the two stores have failed in opposite directions often enough that the *older*
one is now the more reliable: `pmset` retained **52.6 h** on 12-02 while the unified log returned
`Cannot run while sandboxed` for the whole interval. That inverts the usual advice.

`pmset -g log` carries the charge level and the power source on **every Sleep/Wake line**
(`Using Batt (Charge:85%)`), which is the same pair of facts `collect_charging.py` wants from
powerd. `scripts/charging_from_pmset.py` rewrites those into the line shapes it parses, so the
charging columns survive a blocked unified log instead of going blank:

```bash
python3 scripts/charging_from_pmset.py --since '<start>' > /tmp/synth.txt
python3 scripts/collect_charging.py --from-file /tmp/synth.txt --since '<start>' --until '<end>'
```

Two limits, and both are stated in the script rather than left to be discovered:

| Derived | How | Risk |
|---|---|---|
| charge level / source | read, one sample per sleep-wake boundary | sparse: a charge held flat posts nothing |
| `Charging Completed` | **derived** — one per AC stretch whose level rose | a held charge correctly yields no session |
| `killing_*`, `TimeAtHighSoc` | **not derivable** | stay **blank**, never zero |

The sparse resolution is the one that bites. On 12-02 the derived `charge_rate_max` read **28.4**
while the session average was **18.4** — the peak is a slope across one short sample gap inside the
taper, not a faster charger. Whenever this fallback is used, quote the session average next to the
peak or the column will be read as a hardware change.


### A boot epoch cannot drift

`kern.boottime` was quoted as `1793971474` on 11-18 and `1793971475` on 11-19 and 11-26, then read
`1793971472` on 11-28 — with uptime rising by exactly 1.0 d across every one of those runs and no
reboot in any stream. A boot time cannot move three seconds without a restart, so the earlier
figures were **derived** (`now - uptime`) rather than read from the register: an arithmetic result
with the same number of digits looks exactly like a register read, and a 3-second error hides in a
figure nobody checks. `sysctl -n kern.boottime` is the only correct source; convert it to a date
with `date -r <sec>` rather than subtracting uptime.

### Your own probes land in the numbers

`log show` and `softwareupdate -l` are not free. The `pageins` delta includes the reads performed
by the previous run's log scans (1–4 GiB a day), and on 2026-11-22 a single `softwareupdate -l`
issued by the report itself accounted for the largest hourly block of `softwareupdated` activity
in the whole interval (13 921 of 126 328 entries). Note the probe when its subject is the thing
being measured.

The sharpest case is `load_1m`. On 2026-12-01 the row recorded **30.51**, nearly 3× the previous
archive maximum of 10.25 — a number that would have been read as a runaway process. It was
measured while eight `log show` scans over a 26-hour window were running. Eight minutes after they
finished the same machine read **3.88**, and the next day's properly ordered run read **2.28**.
The load was real; the attribution was wrong, and the attribution is the whole value of the column.

> **Take the snapshot first, then query.** `collect.sh` costs milliseconds; a 26-hour unified-log
> scan costs minutes of CPU and disk. Every run in `daily/` now captures the snapshot before the
> first `log show` call, and a `load_1m` above 8 must be explained before it is published.

### Check the instruments, not just the data

A silent collector does not fail — it just stops, and every later report computes a mean over a
shorter window without saying so. On 2026-11-30 the RAM sampler's last row was **13:38**, seven and
a half hours before capture, because the launchd job behind it (`local.mcs.ramsampler`) had been
**removed from the user domain** and its plist was gone from `~/Library/LaunchAgents`. The script
itself was intact; only the scheduler was missing, and nothing in the run reported an error. That
day's mean covered 16.5 of 24.1 hours, and the missing stretch contained the largest purge and the
heaviest swap activity of the day.

Before quoting a mean, check the freshness of the thing that produced it:

```bash
tail -1 ~/.local/share/mcs/ram.csv                              # last row's timestamp
launchctl print gui/$(id -u)/local.mcs.ramsampler | grep state   # "Could not find service" = dead
```

If the last row is older than ~20 minutes, say how much of the interval the mean actually covers,
and restart the agent rather than quoting a number whose window is unknown.

Three refinements from 2026-12-01:

- **`state = not running` is not a dead interval job.** `launchctl print` on a `StartInterval`
  agent always reports `not running` between fires. Read `runs` and `last exit code` instead —
  both were healthy (`2` / `0`) while the CSV had stopped. The trap is the opposite of 11-30:
  last time the service did not exist at all ("Could not find service"); this time it existed and
  looked inactive.
- **A blocked unified log is not an empty window.** `/usr/bin/log show` can be denied by policy,
  returning exit **64**, zero lines, and `log: Cannot run while sandboxed` on stderr. An empty
  window also returns zero lines with exit 0, so **the exit code and stderr must be checked**, not
  just the line count. When the log is blocked, derived cells (`kills`, `jettisoned`,
  `TimeAtHighSoc`, `Charging Completed`) must be **blank**, never zero.
- **A restart resets the flow counters.** `pageins` fell from 118 456 702 to 251 362 in one
  minute on 12-01, and the swap pool went 4 096 → 0 MB. Differencing counters across a boot gives
  a large negative number that is **not** a memory event. Check `BOOT_EPOCH` in `collect.sh`
  output before computing any delta.

Four refinements from 2026-12-02:

- **The sandbox is intermittent, so the verdict cannot be cached.** `log show` worked at 23:30 on
  12-01, was blocked at noon the same day, and blocked again at 20:08 on 12-02. A run cannot
  inherit the previous run's answer — test the instrument every time, and record the *exit code*
  in the report so a blank cell has a provenance.
- **A sampler gap on a sleep-heavy day is sleep, not failure.** 12-02 produced only 8 rows in
  20.4 h, with a 4.65 h gap that looked exactly like the 11-30 outage. It was not: the machine
  was asleep **3.67 h of those 4.65**. `launchd` does not fire a `StartInterval` job while asleep
  and does not back-fill, so a clamshell afternoon silently thins the file. Before blaming the
  agent, sum the `pmset` sleep blocks inside the gap.
- **A non-time-weighted mean must be labelled.** With samples only while awake, `mem_used_gb`'s
  mean is an **awake mean** — it over-weights exactly the hours when memory is highest. Quoting it
  next to a 32-hour interval overstates the load; say which hours it covers.
- **When the unified log is blocked, the jetsam `.ips` is the only direct memory evidence left.**
  Its `memoryStatus` block carries free pages, compressor size and the largest zone at the moment
  of pressure — measured by the kernel, not inferred by this script. On 12-02 it was
  **25 857 free pages (404 MiB)** with a **3.65 GiB** compressor, which is why that day can still
  say something about memory despite `kills` being blank.

### The `du` line was one interval behind

`snap.py`'s `du` line diffs the **last two rows** of `data/du-baseline.csv`. Until 12-04
`snapshot.sh --append` recorded today's row *after* calling `snap.py`, so the line always printed
yesterday's delta — and yesterday's delta is a number that looks entirely plausible. The only
visible symptom is a **byte-identical repeat**: the 12-03 report quoted home `+404 MiB` /
net `+420` (containers +255, downloads +163) and the 12-04 digest quoted the same three figures,
because 12-04's line was still describing 12-02 → 12-03. The real 12-04 delta was **+2809 MiB**,
2048 of it a swap file appearing for the first time in four days.

Two consequences worth remembering:

- The `du-jump` flag (`home > 2000`) sat behind the same bug, so the largest home growth in a week
  raised no flag. A flag that never fires is not evidence of calm.
- `du` and `df` are independent instruments. When `df` loses 5 GB and `du` reports 400 MiB, one of
  them is stale — the ~11 GB gap between `df` free (147 GB) and container free space (158.9 GB)
  is snapshots and purgeable, not a loss.

Fixed by recording the baseline before the digest. To re-derive the delta for a day already
recorded, re-run the digest against its kv file — it reads the CSV, so no re-collection is needed:
`python3 scripts/snap.py --kv /tmp/mcs-YYYY-MM-DD.kv --since "…" --until "…" --source powerd`.

## Privacy

This repo is **public**, so everything in `daily/` is written defensively:

| Data | Policy |
|---|---|
| Computer name / host name | **Never recorded.** Reports say only "MacBook Air (Mac16,12) · Apple M4 · 16 GB · macOS 26.5" |
| IP addresses / network addresses | **Never recorded.** Network is reported as "Wi-Fi active (`en0`)" only |
| Hardware serial number / UUID | **Never recorded.** Not even partially |
| Process / application names | **Never recorded** in the log. `collect.sh` cannot emit them at all; the `top_cpu` / `top_mem` CSV columns stay empty |
| Third-party diagnostics | Described by **category** only ("a cloud-drive sync client", "a browser helper"), never by name |
| Diagnostic file names | Counted, never printed — the file names themselves can embed the host name |
| Charger serial, `gh` tokens, keychain data | Never recorded |
| Charger model / name, USB port path, adapter wattage detail | **Never read.** `collect_charging.py` parses only charge percentages, power-source transitions and timestamps |
| Full `ps` command lines with arguments | Never recorded anywhere in the repo |

The anonymity is **structural, not a switch**: `collect.sh` has no flag that would make it emit
identifying data, so the daily log cannot leak by accident. The unredacted view exists only as
the separate, manually-run `show_names.py` described above.

## Status key

| Emoji | Meaning |
|---|---|
| 🟢 | Normal / healthy — no action needed |
| 🟡 | Watch — worth noting, not urgent |
| 🔴 | Abnormal — investigate |

---

*Collected automatically via WorkBuddy. The daily log is anonymous by design: no computer name,
no network addresses, no serial number, no software names (see [Privacy](#privacy)). For the
unredacted local view, run `python3 scripts/show_names.py`.*
