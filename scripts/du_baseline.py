#!/usr/bin/env python3
"""du_baseline.py - Record the size of the directories that could explain disk growth.

`df` says how much the whole volume moved; it never says where. Without a per-directory
baseline, "+1.40 GB today" (2026-11-28) and "+3.78 GB today" (2026-11-29) are numbers with
no way to test an explanation - Downloads, Containers and Application Support all get
reported in prose but only against whatever the previous report happened to quote.

This writes one row per run to data/du-baseline.csv with a *fixed* path list, so the next
run can subtract. Append-only; the daily run adds one row per day.

Usage:
    python3 scripts/du_baseline.py            # append today's row
    python3 scripts/du_baseline.py --dry-run  # print without writing
Sizes are MiB from `du -sxm` (one filesystem, so mounted volumes are not summed twice) -
see README on why macOS `du` counts 512-byte blocks by default and `-m` matters.
"""
import csv
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
OUT = Path(__file__).resolve().parent.parent / "data" / "du-baseline.csv"

# Fixed list. Each entry is (column, path). Adding a column is fine; removing or renaming
# one breaks comparability with earlier rows, so add rather than edit.
PATHS = [
    ("home", HOME),
    ("library", HOME / "Library"),
    ("containers", HOME / "Library" / "Containers"),
    ("app_support", HOME / "Library" / "Application Support"),
    ("caches", HOME / "Library" / "Caches"),
    ("downloads", HOME / "Downloads"),
    ("documents", HOME / "Documents"),
    ("applications", Path("/Applications")),
    ("system_library", Path("/Library")),
    ("var_folders", Path("/private/var/folders")),
    ("var_db_diagnostics", Path("/var/db/diagnostics")),
    # /var/vm holds only the 2 GB sleepimage; the swap pool lives on its own volume,
    # which `df /System/Volumes/Data` does not count at all.
    ("var_vm", Path("/var/vm")),
    ("swap_volume", Path("/System/Volumes/VM")),
]


def du_mib(path: Path) -> str:
    """MiB, or empty when the path is missing / unreadable - never a fake zero.

    `du` exits 1 whenever *any* descendant is unreadable, which on macOS means every
    TCC-protected directory (`~/Pictures/Photos Library.photoslibrary`,
    `~/Library/Application Support/CallHistoryTransactions`, ...). It still prints a
    correct total for everything it could read, so judge success by stdout, not by the
    exit code. The consequence is a small, *consistent* undercount - fine for deltas,
    wrong if quoted as "this directory is exactly N GB".
    """
    if not path.exists():
        return ""
    out = subprocess.run(["du", "-sxm", str(path)], capture_output=True, text=True)
    first = out.stdout.split()[:1]
    if not first or not first[0].isdigit():
        return ""
    return first[0]


def main() -> int:
    now = datetime.now()
    row = {"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M:%S")}
    for col, path in PATHS:
        row[col] = du_mib(path)

    cols = ["date", "time"] + [c for c, _ in PATHS]
    if "--dry-run" in sys.argv:
        print(",".join(row[c] for c in cols))
        return 0

    exists = OUT.exists()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        if not exists:
            w.writeheader()
        w.writerow(row)
    print(f"appended du baseline {row['date']} {row['time']} -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
