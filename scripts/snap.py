#!/usr/bin/env python3
"""snap.py - print a compact digest of one snapshot, and say what is abnormal.

Reads the KEY=VALUE stream that `collect.sh` + `collect_charging.py` produce, plus a
few probes those two cannot see (raw battery registers, the RAM sampler's own health,
sleep-block shape, diagnostic stores, du baseline delta), and prints ~12 lines.

The point is triage, not archiving: the `flags` line is empty on a normal day, so a
routine run only has to read the digest and act on the flags. Everything below is
read-only and emits nothing identifying (no host name, no process names, no serials).

Usage:
    snap.py --kv /tmp/mcs-2026-12-03.kv --since "2026-12-02 20:12:35" --until "2026-12-03 09:13:27"
"""
import argparse
import csv
import os
import re
import statistics
import subprocess
from datetime import datetime

RAM_CSV = os.path.expanduser("~/.local/share/mcs/ram.csv")
REPORTS = ["/Library/Logs/DiagnosticReports", os.path.expanduser("~/Library/Logs/DiagnosticReports")]
SLEEP_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) [+-]\d{4} (Sleep|Wake|DarkWake)\s+(.*)$")


def sh(cmd, timeout=30):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def read_kv(path):
    d = {}
    for line in open(path, errors="replace"):
        if "=" in line:
            k, v = line.rstrip("\n").split("=", 1)
            d[k] = v
    return d


def fnum(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def battery_raw():
    out = sh("ioreg -r -c AppleSmartBattery")

    def g(k):
        # ioreg is inconsistent about spacing: `"StateOfCharge"=84` on one key and
        # `"AppleRawCurrentCapacity" = 3333` on the next, in the same dump.
        m = re.search(r'"%s"\s*=\s*(-?\d+)' % k, out)
        return int(m.group(1)) if m else None

    return {
        "cur": g("CurrentCapacity"),
        "raw": g("AppleRawCurrentCapacity"),
        "rawmax": g("AppleRawMaxCapacity"),
        "soc": g("StateOfCharge"),
        "temp": g("Temperature"),
        "ext": g("ExternalConnected"),
        "charging": g("IsCharging"),
    }


def ram_stats(since, until):
    rows = []
    try:
        with open(RAM_CSV) as fh:
            for r in csv.reader(fh):
                if len(r) < 6 or r[0] == "epoch":
                    continue
                try:
                    rows.append((datetime.fromisoformat(r[1]), float(r[2]), float(r[3])))
                except ValueError:
                    continue
    except FileNotFoundError:
        return None
    if not rows:
        return None
    sel = [r for r in rows if since <= r[0] <= until]
    last = rows[-1]
    return {
        "in_window": len(sel),
        "mean_gb": sum(r[1] for r in sel) / len(sel) if sel else None,
        "mean_pct": sum(r[2] for r in sel) / len(sel) if sel else None,
        "last_t": last[0],
        "last_gap_h": (until - last[0]).total_seconds() / 3600,
        "total_rows": len(rows),
    }


def sampler_health():
    out = sh("launchctl print gui/$(id -u)/local.mcs.ramsampler 2>/dev/null")
    runs = re.search(r"runs = (\d+)", out)
    exit_ = re.search(r"last exit code = (\d+)", out)
    return (int(runs.group(1)) if runs else None, int(exit_.group(1)) if exit_ else None)


def sleep_stats(since, until):
    blocks, cur = [], None
    for line in sh("pmset -g log").splitlines():
        m = SLEEP_RE.match(line)
        if not m:
            continue
        t = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        if not (since <= t <= until):
            continue
        kind, msg = m.group(2), m.group(3)
        if kind == "Sleep" and "Entering Sleep state" in msg:
            cur = t
        elif kind in ("Wake", "DarkWake") and "Wake from" in msg and cur:
            blocks.append((t - cur).total_seconds())
            cur = None
    if cur:
        blocks.append((until - cur).total_seconds())
    tot = sum(blocks)
    return {
        "n": len(blocks),
        "hours": tot / 3600,
        "share": tot / max((until - since).total_seconds(), 1) * 100,
        "median_min": statistics.median(blocks) / 60 if blocks else 0.0,
    }


def health_counts():
    jetsam = 0
    diag = 0
    for d in REPORTS:
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            p = os.path.join(d, name)
            try:
                age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(p))).total_seconds()
            except OSError:
                continue
            if age > 86400:
                continue
            if name.startswith("JetsamEvent-") and name.endswith(".ips"):
                jetsam += 1
            elif name.endswith(".diag"):
                diag += 1
    panics = len([p for p in __import__("glob").glob("/Library/Logs/DiagnosticReports/*.panic")])
    stores = sum(1 for d in REPORTS if os.path.isdir(d))
    return panics, jetsam, diag, stores


def du_delta(root):
    try:
        rows = list(csv.DictReader(open(os.path.join(root, "data", "du-baseline.csv"))))
    except Exception:
        return None
    if len(rows) < 2:
        return None
    a, b = rows[-2], rows[-1]
    cols = [c for c in rows[0] if c not in ("date", "time")]
    deltas = {c: int(b[c]) - int(a[c]) for c in cols if b.get(c, "").isdigit() and a.get(c, "").isdigit()}
    top = ["home", "applications", "system_library", "var_folders", "var_db_diagnostics", "var_vm", "swap_volume"]
    return {
        "home": deltas.get("home", 0),
        "net": sum(deltas.get(c, 0) for c in top),
        "top": sorted(((v, k) for k, v in deltas.items() if abs(v) >= 40 and k != "home"), reverse=True)[:3],
        "b": b["date"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kv", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--root", default=os.getcwd())
    ap.add_argument("--source", default="", help="which log the charging columns came from")
    a = ap.parse_args()

    since = datetime.strptime(a.since, "%Y-%m-%d %H:%M:%S")
    until = datetime.strptime(a.until, "%Y-%m-%d %H:%M:%S")
    kv = read_kv(a.kv)
    hours = (until - since).total_seconds() / 3600
    flags = []

    print(f"== SNAPSHOT {kv.get('DATE')} {kv.get('TIME')} ==")
    print(f"interval  {a.since} -> {a.until}  = {hours:.2f} h")

    # memory: live capture + what the sampler saw across the interval
    used, pct, swap = fnum(kv.get("MEM_USED_GB")), fnum(kv.get("MEM_USED_PCT")), fnum(kv.get("SWAP_USED_MB"))
    comp = fnum(kv.get("MEM_COMPRESSOR_PAGES"), 0) * 16384 / 1073741824 if kv.get("MEM_COMPRESSOR_PAGES") else None
    r = ram_stats(since, until)
    if r:
        samp = f"{r['in_window']} samples"
        if r["mean_gb"] is not None:
            samp += f", mean {r['mean_gb']:.2f} GB / {r['mean_pct']:.1f}%"
        samp += f" | last {r['last_t']:%m-%d %H:%M} ({r['last_gap_h']:.1f} h before capture)"
        if r["in_window"] == 0:
            flags.append("no-ram-samples")
            samp += " <-- ZERO samples in window"
        elif r["last_gap_h"] > 2:
            flags.append("sampler-gap")
    else:
        samp = "sampler csv missing"
        flags.append("sampler-missing")
    runs, code = sampler_health()
    print(f"mem       {used} GB {pct}%  swap {swap} MB  comp {comp:.2f} GB" if comp else f"mem  {used} GB {pct}%  swap {swap} MB")
    print(f"          sampler: {samp}  [runs {runs} exit {code}]")
    if swap and swap >= 500:
        flags.append(f"swap-{swap:.0f}mb")
    if comp and comp >= 4:
        flags.append(f"comp-{comp:.1f}gb")

    # battery: display vs the gauge's own registers
    b = battery_raw()
    disp = fnum(kv.get("BATTERY_PCT"))
    gap = None
    if b["raw"] and b["rawmax"]:
        real = b["raw"] / b["rawmax"] * 100
        gap = disp - real if disp is not None else None
        print(f"batt      {kv.get('BATTERY_PCT')}% {kv.get('BATTERY_SOURCE')}  cycles {kv.get('BATTERY_CYCLES')}  "
              f"maxcap {kv.get('BATTERY_MAXCAP_PCT')}%  {kv.get('BATTERY_CONDITION')}  {kv.get('BATTERY_TEMP_C')} C")
        print(f"          raw {b['raw']}/{b['rawmax']} = {real:.1f}%  SoC {b['soc']}  "
              f"gap {gap:+.1f} pts{'  <-- limit-held' if gap and abs(gap) >= 2 else ''}")
        if gap is not None and abs(gap) >= 2:
            flags.append("battery-gap")
    else:
        print(f"batt      {kv.get('BATTERY_PCT')}% {kv.get('BATTERY_SOURCE')}  cycles {kv.get('BATTERY_CYCLES')}  raw unavailable")

    print(f"disk      {kv.get('DISK_USED_GB')}/{kv.get('DISK_TOTAL_GB')} GB {kv.get('DISK_USED_PCT')}%  "
          f"free {kv.get('DISK_FREE_GB')}  SMART {kv.get('SSD_SMART')}")
    if kv.get("SSD_SMART") != "Verified":
        flags.append("smart")
    if (fnum(kv.get("DISK_FREE_GB")) or 999) < 40:
        flags.append("disk-tight")

    src = f"  [{a.source}]" if a.source else ""
    print(f"power     {kv.get('AC_PLUGS')} plugs / {kv.get('CHARGE_SESSIONS')} sessions  "
          f"topoff {kv.get('TOPOFF_PCT')} floor {kv.get('BATT_FLOOR_PCT')}  rate {kv.get('CHARGE_RATE_MAX')} %/h  "
          f"AC {kv.get('TIME_AC_H')} h  batt {kv.get('TIME_BATT_H')} h  bounces {kv.get('CHARGER_BOUNCES')}{src}")
    if a.source == "pmset":
        flags.append("sessions-unavailable")

    panics, jetsam, diag, stores = health_counts()
    print(f"health    panics {panics}  jetsam24h {jetsam}  diag24h {diag}  stores {'present' if stores == 2 else 'one-missing' if stores == 1 else 'ABSENT'}  "
          f"thermal {kv.get('THERMAL_WARNING')}")
    if panics:
        flags.append("panic")
    if jetsam:
        flags.append(f"jetsam-{jetsam}")
    if diag > 5:
        flags.append(f"diag-{diag}")
    if stores < 2:
        flags.append("stores-missing")
    if kv.get("THERMAL_WARNING") not in ("none", None):
        flags.append("thermal")

    load1 = fnum(kv.get("LOAD_1M"))
    print(f"load      {kv.get('LOAD_1M')} {kv.get('LOAD_5M')} {kv.get('LOAD_15M')}  up {kv.get('UPTIME_DAYS')} d")
    if load1 and load1 > 8:
        flags.append("load-high")

    s = sleep_stats(since, until)
    print(f"sleep     {s['n']} blocks  {s['hours']:.2f} h ({s['share']:.1f}%)  median {s['median_min']:.1f} min")
    if s["n"] > 80:
        flags.append("sleep-frag")
    if s["share"] > 92:
        flags.append("mostly-asleep")

    d = du_delta(a.root)
    if d:
        extra = " ".join(f"{k} {v:+d}" for v, k in d["top"])
        print(f"du        home {d['home']:+d} MiB  top-level net {d['net']:+d}  [{extra}]" if extra else
              f"du        home {d['home']:+d} MiB  top-level net {d['net']:+d}")
        if d["home"] > 2000:
            flags.append("du-jump")

    print(f"flags     {' '.join(flags) if flags else 'none — routine day'}")
    print(f"kv        {a.kv}  (pipe into append_csv.py with the charging block)")


if __name__ == "__main__":
    main()
