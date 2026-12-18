#!/usr/bin/env python3
"""Separate launch timelines, XCTest metrics and launch trace observations."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
from xml.etree.ElementTree import ParseError

from trace_reader import correlate, load, ms

SCHEMAS = ("dyld-activity-interval", "life-cycle-period")
UNITS = {"s": 1000, "sec": 1000, "secs": 1000, "seconds": 1000, "ms": 1, "milliseconds": 1}


def boundary(text):
    match = re.fullmatch(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*([a-z]+)", text.strip())
    if not match or match[2] not in UNITS:
        raise ValueError(f"Unsupported histogram boundary {text}")
    return ms(float(match[1].replace(",", "")) * UNITS[match[2]])


def histograms(metrics):
    result = {}
    for name, histogram in metrics.items():
        if not name.startswith("histogrammed"):
            continue
        values = histogram["histogramValue"]
        if isinstance(values, dict):
            values = values.values()
        buckets = sorted((boundary(b["bucketStart"]), boundary(b["bucketEnd"]), b["bucketCount"])
                         for b in values)
        previous, count = 0, 0
        for start, end, n in buckets:
            if start < previous or end < start or type(n) is not int or n < 0:
                raise ValueError("Overlapping or malformed MetricKit buckets")
            previous = end
            count += n
        if count:
            stats = {"n": count}
            cumulative = 0
            for start, end, n in buckets:
                cumulative += n
                for p in (50, 90):
                    if cumulative * 100 >= p * count:
                        stats.setdefault(f"p{p}_range_ms", [start, end])
            result[name] = stats
    if not result:
        raise ValueError("No nonempty launch histograms")
    return {"metricKit": result}


def read(path, args):
    if Path(path).suffix == ".xcresult":
        if args.process or args.run != 1:
            raise ValueError("Do not use trace filters for an XCTest result")
        return json.loads(subprocess.check_output(
            ["xcrun", "xcresulttool", "get", "test-results", "metrics", "--path", str(Path(path).resolve())],
            timeout=120))
    return load(path, SCHEMAS, args.run, args.process)


def summary(values):
    ordered = sorted(values)
    return dict(n=len(values), median_ms=statistics.median(values),
                p90_ms=ordered[math.ceil(.9 * len(values))-1], min_ms=ordered[0], max_ms=ordered[-1],
                small_sample=len(values) < 10)


def xc_metrics(tests):
    for test in tests:
        for run in test["testRuns"]:
            device = run["device"]
            fingerprint = hashlib.sha256(device["deviceId"].encode()).hexdigest()[:12]
            config = run["testPlanConfiguration"]["configurationName"]
            for metric in run["metrics"]:
                name = metric.get("identifier") or metric["displayName"]
                if "launch" not in (name + metric["displayName"]).lower():
                    continue
                unit = metric["unitOfMeasurement"].lower()
                if unit not in UNITS:
                    raise ValueError(f"Unsupported launch metric unit {unit}")
                os_version = device.get("osVersion") or device.get("operatingSystemVersion") or "OS unknown"
                key = ("XCTest", test["testIdentifier"], config, fingerprint, str(os_version), name)
                for measurement in metric["measurements"]:
                    yield key, ms(measurement) * UNITS[unit]


def milestones(runs):
    for run in runs:
        key = tuple(run[k] for k in ("device", "os", "configuration", "scenario", "kind"))
        if not all(isinstance(k, str) and k.strip() for k in key):
            raise ValueError("Missing cohort label")
        if run["kind"] not in ("cold", "warm", "prewarmed", "resume", "unknown"):
            raise ValueError("Unsupported launch kind")
        previous, previous_time = "origin", 0
        found = False
        for label in ("main", "first_frame", "content", "interactive"):
            if label + "_ms" not in run:
                continue
            time = ms(run[label + "_ms"])
            if time < previous_time:
                raise ValueError(f"{label} precedes {previous}")
            yield (*key, "to_" + label), time
            if previous != "origin":
                yield (*key, previous + "_to_" + label), time - previous_time
            previous, previous_time = label, time
            found = True
        if not found:
            raise ValueError("No launch milestones")


def metrics(data):
    if isinstance(data, dict) and "testRuns" in data:
        data = [data]
    rows = xc_metrics(data) if isinstance(data, list) else milestones(data["runs"])
    grouped = defaultdict(list)
    for key, value in rows:
        grouped[key].append(value)
    if not grouped:
        raise ValueError("No supported launch measurements")
    return {key: summary(values) for key, values in grouped.items()}


def analyze(data, baseline=None):
    if isinstance(data, dict) and "applicationLaunchMetrics" in data:
        if baseline is not None:
            raise ValueError("Inspect histogram ranges separately from exact measurements")
        return histograms(data["applicationLaunchMetrics"])
    if isinstance(data, dict) and "events" in data:
        if baseline is not None:
            raise ValueError("Use repeated measurements for comparison, not trace intervals")
        events = data["events"]
        if not events:
            raise ValueError("Empty launch trace")
        # Nested dyld intervals overlap. Ranking does not imply additive cost.
        top = sorted(events, key=lambda e: -ms(e["duration_ms"]))[:20]
        correlate(top, data.get("samples", []))
        return dict(process=data.get("process"), observed_intervals=len(events), longest_intervals=top)
    current = metrics(data)
    before = metrics(baseline) if baseline is not None else {}
    if before and not current.keys() & before.keys():
        raise ValueError("No comparable cohorts or metric names")
    result = []
    for key, stats in sorted(current.items()):
        row = dict(cohort=list(key[:-1]), metric=key[-1], current=stats)
        if key in before:
            row["baseline"] = before[key]
            for metric in ("median_ms", "p90_ms"):
                ref = before[key][metric]
                change = stats[metric] - ref
                row[metric + "_delta"] = change
                row[metric + "_change_pct"] = 100 * change / ref if ref else None
        result.append(row)
    warnings = []
    if any("OS unknown" in key for key in current):
        warnings.append("XCTest OS version missing. Verify the environment before interpreting differences.")
    return dict(metrics=result, baseline_only=sorted(before.keys() - current.keys()), warnings=warnings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--process")
    parser.add_argument("--baseline")
    args = parser.parse_args()
    try:
        baseline = read(args.baseline, args) if args.baseline else None
        print(json.dumps(analyze(read(args.path, args), baseline), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, AttributeError, TypeError, OSError, ParseError, subprocess.SubprocessError) as e:
        parser.error(str(e))
