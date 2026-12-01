#!/usr/bin/env python3
"""Scheduled import: python -m scripts.update_data [--date YYYY-MM-DD]"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shotboard.ingest import update_all

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--workers", type=int, default=int(os.getenv("SHOTBOARD_WORKERS", "5")))
    ap.add_argument("--seasons", type=int, default=3)
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    opt = ap.parse_args()
    if not (1 <= opt.workers <= 8 and 1 <= opt.seasons <= 5):
        ap.error("workers must be 1-8 and seasons must be 1-5")
    result = update_all(opt.data, today=opt.date, workers=opt.workers, history_seasons=opt.seasons)
    print(json.dumps(result, indent=2))
    # Fail the scheduled run rather than publishing an empty/broken snapshot.
    if not result["active_players"]:
        print("ERROR: no current skaters; keeping previous published version", file=sys.stderr)
        return 1
    # Partial updates are allowed: preserve verified previous observations, signal warning.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
