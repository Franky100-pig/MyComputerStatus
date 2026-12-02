#!/usr/bin/env python3
"""charging_from_pmset.py - Rebuild a powerd-shaped dump from `pmset -g log`.

Why this exists
---------------
`collect_charging.py` reads the charge curve from `log show --predicate
'process == "powerd"'`. On 2026-12-01 and again on 2026-12-02 that call failed with

    log: Cannot run while sandboxed

which is NOT an empty result - it is an instrument that is switched off. Without a
substitute the charging columns silently go blank, and a blank cell in
`history.csv` is supposed to mean "not measured", not "nothing happened".

`pmset -g log` reads `/var/log/powermanagement/*.asl` and keeps working when the
unified log does not. It records the same two facts the curve needs, on every
Sleep/Wake line:

    ... Using Batt (Charge:85%) ...
    ... Using AC (Charge:64%) ...

so charge level and power source can be recovered at every sleep/wake boundary.
This script rewrites those into the exact line shapes `collect_charging.py`
parses, and prints them to stdout. Pipe it in:

    python3 scripts/charging_from_pmset.py --since "2026-12-01 12:00:23" \\
        | python3 scripts/collect_charging.py --from-file /dev/stdin \\
              --since "2026-12-01 12:00:23"

Limitations, stated rather than hidden:
  * Resolution is one sample per sleep/wake boundary, not one per percentage
    point. A charge held all night posts nothing, which is the honest answer.
  * `handleChargingStateUpdate` is powerd-only. `Charging Completed` is therefore
    DERIVED, not observed: one is emitted per AC stretch in which the level
    actually rose. A held charge (level flat on AC, e.g. sitting at an 85 % limit)
    produces no session, which is the same answer powerd would give.
  * The synthetic timestamps carry a zero fraction and a real +0800 offset so
    they match collect_charging.TS.

The offset is read from the log itself; no locale assumption, no host name, no
charger identity. Read-only.
"""
import argparse
import re
import subprocess
import sys

# "2026-12-01 14:30:00 +0800 Sleep   Entering Sleep state due to '...':...
#  Using AC (Charge:64%) 17 secs"
LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (\+|-)(\d{4})\s+\S+.*?Using (AC|Batt) \(Charge:(\d+)%\)"
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=None, help="window start, 'YYYY-MM-DD HH:MM:SS'")
    ap.add_argument("--until", default=None, help="window end, 'YYYY-MM-DD HH:MM:SS'")
    ap.add_argument("--from-file", default=None,
                    help="read a saved `pmset -g log` dump instead of running pmset")
    args = ap.parse_args()

    if args.from_file:
        text = open(args.from_file, encoding="utf-8", errors="replace").read()
    else:
        text = subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True).stdout

    samples, last_src = [], None
    for line in text.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        ts, sign, off, src, pct = m.groups()
        if args.since and ts < args.since:
            continue
        if args.until and ts > args.until:
            continue
        full = f"{ts}.000000{sign}{off}"
        src_norm = "AC" if src == "AC" else "Batt"
        samples.append((ts, full, src_norm, int(pct)))

    if not samples:
        print("charging_from_pmset: no charge records in window", file=sys.stderr)
        return 1

    for ts, full, src, pct in samples:
        # A capacity record carries the source, exactly like powerd's
        # "Battery capacity change posted(...). Capacity:N Source:AC".
        print(f"{full}  Default  0x0  0  0  powerd: "
              f"Battery capacity change posted(0x1000000). Capacity:{pct} Source:{src}")
        # Emit a transition only where the source actually flips. Without this
        # every sleep boundary would look like a plug, and AC_PLUGS would be
        # inflated to the block count.
        if last_src is not None and src != last_src:
            word = "AC" if src == "AC" else "Battery"
            print(f"{full}  Default  0x0  0  0  powerd: "
                  f"Settings change for power source change to {word} Power")
        last_src = src

    # Derive one "Charging Completed" per AC stretch that actually raised the
    # level. collect_charging reads CHARGE_SESSIONS off that event; without it a
    # day that charged normally would publish 0 sessions, which in a column that
    # distinguishes blank-means-unmeasured is a lie, not a gap.
    run = None  # [first_pct, last_pct, last_full_ts]
    def flush(r):
        if r and r[1] > r[0]:
            print(f"{r[2]}  Default  0x0  0  0  powerd: "
                  f"handleChargingStateUpdate State:Charging Completed VBUS")

    for ts, full, src, pct in samples:
        if src == "AC":
            if run is None:
                run = [pct, pct, full]
            else:
                run[1] = max(run[1], pct)
                run[2] = full
        else:
            flush(run)
            run = None
    flush(run)

    print(f"charging_from_pmset: {len(samples)} samples, "
          f"{sum(1 for i in range(1, len(samples)) if samples[i][2] != samples[i-1][2])} "
          f"source changes", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
