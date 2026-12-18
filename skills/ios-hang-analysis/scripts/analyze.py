#!/usr/bin/env python3
"""Analyze suspected main-thread stalls without inventing CPU or lock evidence."""
import argparse
import json
import re
import subprocess
from xml.etree.ElementTree import ParseError

from trace_reader import correlate, load, ms

SCHEMAS = ("potential-hangs", "hangs", "main-thread-hang", "hang")
WAITS = re.compile(r"semaphore_wait|__ulock_wait|mutex_lock|__psynch|dispatch_group_wait|"
                   r"dispatch_sync|dispatch_semaphore_wait|os_unfair_lock_lock", re.I)


def duration(value):
    if value is None:
        return None
    match = re.fullmatch(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(ms|s|secs?|seconds?)", str(value).strip())
    if not match:
        raise ValueError("Unknown hangDuration unit, expected ms or seconds")
    return ms(float(match[1].replace(",", "")) * (1 if match[2] == "ms" else 1000))


def diagnostic(item):
    meta = item.get("diagnosticMetaData") or item.get("metaData") or {}
    stacks = item["callStackTree"]["callStacks"]
    attributed = [s for s in stacks if s.get("threadAttributed") is True]
    paths = []
    for thread in attributed:
        pending = [(node, []) for node in thread["callStackRootFrames"]]
        while pending:
            node, path = pending.pop()
            path = path + [{k: node[k] for k in ("binaryName", "binaryUUID", "address",
                            "offsetIntoBinaryTextSegment", "symbol", "sampleCount") if k in node}]
            if node.get("subFrames"):
                pending.extend((child, path) for child in node["subFrames"])
            else:
                paths.append(path)
    return dict(duration_ms=duration(meta.get("hangDuration", item.get("hangDuration"))),
                build=meta.get("appBuildVersion"), attributed_threads=len(attributed),
                paths=paths, warnings=[] if len(attributed) == 1 and paths else ["Ambiguous or missing attribution"])


def dependency_chain(event):
    # A snapshot describes synchronous waiters at one instant, with at most one owner each.
    owners = event.get("waits_for", {})
    chain = []
    node = event.get("main_thread", "main")
    while node in owners:
        if node in chain:
            return chain + [node], True
        chain.append(node)
        node = owners[node]
    return chain + [node] if chain else [], False


def analyze(data):
    if "hangDiagnostics" in data or "callStackTree" in data:
        items = data.get("hangDiagnostics", [data])
        if not items:
            raise ValueError("No hang diagnostics")
        if "hangDiagnostics" not in data and not any(
                "hangDuration" in record for record in (data, data.get("diagnosticMetaData", {}), data.get("metaData", {}))):
            raise ValueError("Standalone MetricKit record missing hangDuration")
        return {"source": "MetricKit", "incidents": [diagnostic(item) for item in items]}
    events = data.get("events")
    if not events:
        raise ValueError("No hang intervals supplied")
    correlate(events, data.get("samples", []), WAITS)
    for event in events:
        chain, cycle = dependency_chain(event)
        event["dependency_chain"] = chain
        event["cycle_candidate"] = cycle
        states = {s.lower() for s in event["states"]}
        event["wait_frames"] = event.pop("matching_frames")
        wait = chain or event["wait_frames"] or states.intersection(("blocked", "waiting"))
        running = "running" in states
        if cycle:
            hint = "check_wait_cycle"
        elif wait and running:
            hint = "mixed_running_and_wait_evidence"
        elif wait:
            hint = "inspect_wait_owner"
        elif running:
            hint = "inspect_running_samples"
        else:
            hint = "insufficient_evidence"
        event["next_check"] = hint
    return dict(process=data.get("process"), count=len(events),
                incidents=sorted(events, key=lambda e: -e["duration_ms"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--process")
    parser.add_argument("--interval-ms", nargs=2, type=float, metavar=("START", "END"))
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(load(args.path, SCHEMAS, args.run, args.process, args.interval_ms)),
                         ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, AttributeError, TypeError, OSError, ParseError, subprocess.SubprocessError) as e:
        parser.error(str(e))
