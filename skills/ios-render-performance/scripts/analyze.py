#!/usr/bin/env python3
"""Measure recorded hitch intervals or frame cadence against changing budgets."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from xml.etree.ElementTree import ParseError

from trace_reader import correlate, load, ms

SCHEMAS = ("hitches", "animation-hitches", "animation-hitch")


def read(path, run, process):
    if Path(path).suffix.lower() == ".csv":
        if process or run != 1:
            raise ValueError("Do not use trace filters for a frame CSV")
        with open(path, encoding="utf-8-sig", newline="") as source:
            return {"frames": [dict(start_ms=float(r["start_ms"]), duration_ms=float(r["duration_ms"]),
                                    budget_ms=float(r["budget_ms"])) for r in csv.DictReader(source)]}
    return load(path, SCHEMAS, run, process)


def analyze(data, window_ms=None):
    cadence = "frames" in data
    if cadence and "events" in data:
        raise ValueError("Keep cadence samples and recorded hitches separate")
    events = data.get("frames" if cadence else "events")
    if not events:
        raise ValueError("No frame or hitch records")
    previous_end = None
    active = 0
    late = []
    for event in sorted(events, key=lambda e: ms(e["start_ms"])):
        start, duration = ms(event["start_ms"]), ms(event["duration_ms"])
        if duration == 0 or (previous_end is not None and start < previous_end - 0.001):
            raise ValueError("Expected positive nonoverlapping intervals from one stream")
        previous_end = start + duration
        active += duration
        if cadence:
            budget = ms(event["budget_ms"])
            if not budget:
                raise ValueError("A per-frame budget is required")
            # Sub-microsecond differences often come from timestamp rounding.
            if duration <= budget + 0.001:
                continue
            event["excess_ms"] = duration - budget
        late.append(event)
    correlate(late, data.get("samples", []))
    metric = "excess_ms" if cadence else "duration_ms"
    total = sum(e[metric] for e in late)
    result = dict(mode="frame_cadence" if cadence else "recorded_hitches",
                  process=data.get("process"), count=len(late), total_ms=total,
                  worst=sorted(late, key=lambda e: -e[metric])[:10])
    if cadence:
        if window_ms is not None:
            raise ValueError("--window-ms applies only to recorded hitches")
        durations = sorted(e["duration_ms"] for e in events)
        result.update(frames=len(events), sampled_ms=active,
                      over_budget_fraction=len(late)/len(events),
                      p95_frame_ms=durations[math.ceil(len(durations)*0.95)-1])
    elif window_ms is not None:
        span = previous_end - min(e["start_ms"] for e in events)
        if not ms(window_ms) or window_ms + 0.001 < span:
            raise ValueError("Recording window cannot be shorter than the observed interval span")
        result["hitch_ms_per_recorded_second"] = total * 1000 / window_ms
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--process")
    parser.add_argument("--window-ms", type=float)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(read(args.path, args.run, args.process), args.window_ms),
                         ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, AttributeError, TypeError, OSError, ParseError, subprocess.SubprocessError) as e:
        parser.error(str(e))
