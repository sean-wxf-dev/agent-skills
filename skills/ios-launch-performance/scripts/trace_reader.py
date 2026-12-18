"""Small, vendored xctrace reader so each performance skill installs independently."""
import bisect
from collections import Counter
import json
import math
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET


def ms(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Expected finite nonnegative milliseconds")
    return value


def load(path, schemas, run=1, process=None, interval=None):
    path = Path(path)
    if path.suffix != ".trace" and run != 1:
        raise ValueError("--run selects a recording only in a .trace bundle")
    if path.suffix == ".trace":
        if run < 1:
            raise ValueError("Run numbers start at 1")
        query = " or ".join(f'@schema="{s}"' for s in (*schemas, "time-profile"))
        xpath = f'/trace-toc/run[@number="{run}"]/data/table[{query}]'
        raw = subprocess.check_output(["xcrun", "xctrace", "export", "--input", str(path.resolve()),
                                       "--xpath", xpath], timeout=180)
    else:
        raw = path.read_bytes()
        if not raw.lstrip().startswith(b"<"):
            if process is not None:
                raise ValueError("--process requires a trace or XML export")
            if interval is not None:
                raise ValueError("--interval-ms requires a trace or XML export")
            return json.loads(raw)
    return read_xml(raw, schemas, process, interval)


def read_xml(raw, schemas, process=None, interval=None):
    root = ET.fromstring(raw)
    events, samples, lanes, processes = [], [], set(), set()
    skipped = 0
    runs = set()
    for node in root.iter("node"):
        runs.update(re.findall(r"""/run\[\s*(?:@number\s*=\s*["']?)?(\d+)["']?\s*\]""",
                               node.get("xpath", "")))
        schema = node.find("schema")
        keys = [e.text for e in node.findall("schema/col/mnemonic")]
        lane = schema.get("name") if schema is not None else None
        if lane:
            lanes.add(lane)
        if len(keys) != len(set(keys)):
            raise ValueError("Ambiguous column names in trace")
        ids = {e.get("id"): e for e in node.iter() if "id" in e.attrib}

        def deref(e):
            return ids[e.get("ref")] if "ref" in e.attrib else e

        for row in node.findall("row"):
            values = [deref(e) for e in row]
            fields = {e.tag: e for e in values}
            fields.update(zip(keys, values))
            is_sample = lane in (None, "time-profile") and "sample-time" in fields and "thread" in fields
            if lane not in schemas and not is_sample:
                continue

            def value(*names, formatted=False):
                for name in names:
                    if name in fields:
                        el = fields[name]
                        return (el.get("fmt") if formatted else None) or el.text or ""
                return ""

            proc = value("process", formatted=True)
            if not proc and "thread" in fields:
                nested = fields["thread"].find("process")
                if nested is not None:
                    proc = deref(nested).get("fmt", "")
            if process and process not in (proc, re.sub(r" \(\d+\)$", "", proc)):
                continue
            if proc:
                processes.add(proc)
            try:
                start = ms(int(value("start", "start-time", "sample-time", "timestamp")) / 1e6)
                if not is_sample:
                    duration = ms(int(value("hitch-duration", "duration")) / 1e6)
            except ValueError:
                skipped += 1
                continue
            if is_sample:
                thread = value("thread", formatted=True)
                if not re.search(r"Main Thread|com\.apple\.main-thread", thread, re.I):
                    continue
                stack = []
                for bt in values:
                    if bt.tag not in ("backtrace", "tagged-backtrace"):
                        continue
                    for frame in bt.iter("frame"):
                        f = deref(frame)
                        stack.append(f.get("name") or f.get("addr") or "?")
                samples.append(dict(at_ms=start, stack=stack, state=value("thread-state", formatted=True)))
            else:
                events.append(dict(start_ms=start, duration_ms=duration, schema=lane,
                                   label=value("hang-type", "hitch-type", "type", "description",
                                               "life-cycle-period", formatted=True),
                                   detail=value("description", "symbol", "library", "narrative", formatted=True)))
    if len(runs) > 1:
        raise ValueError("Export a single run")
    if len(processes) > 1:
        raise ValueError("Multiple processes. Select an exact --process 'Name (PID)'")
    if interval is not None:
        start, end = map(ms, interval)
        if end <= start or not any(start <= s["at_ms"] < end for s in samples):
            raise ValueError("Select an increasing interval containing main-thread samples")
        events = [dict(start_ms=start, duration_ms=end-start, schema="user_window")]
    elif not lanes.intersection(schemas):
        raise ValueError(f"No supported trace table. Expected {schemas}, found {sorted(lanes)}")
    if skipped:
        raise ValueError(f"{skipped} rows lack valid nanosecond timestamps or durations")
    if not events:
        raise ValueError("No matching event rows. Check recording, template, run and process")
    return dict(events=events, samples=samples, tables=sorted(lanes),
                process=next(iter(processes), None))


def correlate(events, samples, frame_pattern=None):
    """Use half-open intervals. Counts describe observations, never CPU percentages."""
    ordered = sorted(samples, key=lambda s: ms(s["at_ms"]))
    for sample in ordered:
        stack = sample.get("stack", [])
        if not isinstance(stack, list) or not all(isinstance(frame, str) for frame in stack):
            raise ValueError("Each stack must be an array of frame strings")
    times = [s["at_ms"] for s in ordered]
    for event in events:
        start = ms(event["start_ms"])
        end = start + ms(event["duration_ms"])
        window = ordered[bisect.bisect_left(times, start):bisect.bisect_left(times, end)]
        stacks = Counter(tuple(s["stack"][:12]) for s in window if s.get("stack"))
        event["main_samples"] = len(window)
        if frame_pattern is not None:
            event["matching_frames"] = sorted({frame for sample in window
                                               for frame in sample.get("stack", [])
                                               if frame_pattern.search(frame)})[:10]
        event["states"] = dict(Counter(s.get("state") or "unknown" for s in window))
        event["top_stacks"] = [{"stack": list(stack), "count": count} for stack, count in stacks.most_common(3)]
