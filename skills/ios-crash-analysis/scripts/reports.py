"""Local crash formats. Preserve image indexes and thread boundaries."""
from __future__ import annotations

import base64
import json
import re


def number(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"0[xX][\da-fA-F]+|\d+", value):
        return int(value, 16 if value.lower().startswith("0x") else 10)
    return None


def address(value):
    return hex(value) if value is not None else None


def first(pattern, text):
    match = re.search(pattern, text, re.M | re.I)
    return match.group(1).strip() if match else ""


def frame(module, pc, symbol="", image=None, offset=None):
    image = image or {}
    base = number(image.get("base"))
    size = number(image.get("size"))
    if base is not None and offset is None and pc is not None:
        offset = pc - base
    valid = offset is not None and offset >= 0 and (size is None or offset < size)
    if valid and base is not None and pc is None:
        pc = base + offset
    if re.match(r"^(?:\?+|0x[\da-f]+(?:\s|$)|\+\s*\d+|<redacted>|___lldb_unnamed_symbol)", symbol, re.I):
        symbol = ""
    return dict(module=module, pc=address(pc), offset=address(offset), symbol=symbol or None,
                base=address(base) if valid else None, uuid=image.get("uuid"), arch=image.get("arch"))


def registers(state):
    values = {k: state.get(k) for k in ("pc", "lr", "sp", "fp", "far", "esr", "rip", "cr2")}
    values.update({f"x{i}": v for i, v in enumerate(state.get("x", [])[:29])})
    result = {}
    for key, value in values.items():
        if isinstance(value, dict):
            if key == "esr" and value.get("description"):
                result["esr_description"] = value["description"]
            value = value.get("value")
        if number(value) is not None:
            result[key] = address(number(value))
    return result


def link_register(regs, images):
    """Map a saved return address, without treating it as a call site or frame."""
    lr = number(regs.get("lr"))
    if not lr:
        return []
    hits = []
    for image in images:
        if not image:
            continue
        base, size = number(image.get("base")), number(image.get("size"))
        if base is not None and size and base <= lr < base + size:
            hits.append(frame(image.get("name"), lr, image=image))
    return hits if len(hits) == 1 else []


def ips(body, header):
    threads = body.get("threads") or []
    images = body.get("usedImages") or []
    exc = body.get("exception") or {}
    if not (threads or exc or body.get("termination") or body.get("lastExceptionBacktrace")):
        raise ValueError("No crash fields (unsupported report or truncated IPS)")
    warnings = []
    triggered = [i for i, t in enumerate(threads) if t.get("triggered") is True]
    idx = number(body.get("faultingThread"))
    if idx is not None and not 0 <= idx < len(threads):
        warnings.append("Invalid faultingThread index")
        idx = None
    if idx is None:
        idx = triggered[0] if len(triggered) == 1 else None
    if triggered and triggered != [idx]:
        warnings.append("Conflicting thread markers")
        idx = None
    thread = threads[idx] if idx is not None else {}

    def stack(items):
        frames = []
        for item in items or []:
            index = number(item.get("imageIndex"))
            image = images[index] if index is not None and 0 <= index < len(images) else {}
            if not image:
                warnings.append(f"Missing image at index {index}")
                image = {}
            module = image.get("name") or (image.get("path") or "").split("/")[-1]
            f = frame(module, number(item.get("instructionAddr")), item.get("symbol") or "",
                      image, number(item.get("imageOffset")))
            if f["base"] and number(f["base"]) + number(f["offset"]) != number(f["pc"]):
                f["base"] = None
                warnings.append("Inconsistent frame address and image offset")
            if f["base"] is None and image:
                warnings.append(f"Missing or invalid address range for {module}")
            f["symbol_offset"] = number(item.get("symbolLocation"))
            frames.append(f)
        return frames

    bundle = body.get("bundleInfo") or {}
    state = thread.get("threadState") or {}
    word = None
    stream = (body.get("instructionByteStream") or {}).get("atPC")
    if stream and idx is not None:
        try:
            raw = base64.b64decode(stream, validate=True)
            if len(raw) >= 4:
                word = raw[:4].hex()
        except (ValueError, TypeError):
            warnings.append("Invalid instruction byte stream")
    regs = registers(state)
    return dict(format="ips", process=body.get("procName") or header.get("app_name"),
                version=bundle.get("CFBundleShortVersionString") or header.get("app_version"),
                build=bundle.get("CFBundleVersion") or header.get("build_version"),
                os=body.get("osVersion") or header.get("os_version"), exception=exc,
                termination=body.get("termination"), reason=[body.get("asi"), body.get("asiBacktraces"),
                body.get("exceptionReason"), body.get("applicationSpecificInformation")],
                vm=body.get("vmRegionInfo") or body.get("vmregioninfo"),
                thread=idx, queue=thread.get("queue") or thread.get("name"),
                registers=regs, state_flavor=state.get("flavor"), pc_bytes=word,
                saved_lr=link_register(regs, images),
                frames=stack(thread.get("frames")), last_exception=stack(body.get("lastExceptionBacktrace")),
                warnings=warnings)


IMAGE = re.compile(r"^\s*(0x[\da-f]+)\s*-\s*(0x[\da-f]+)\s+\+?(.+?)\s+"
                   r"(arm\S*|x86_64\w*|i386)(?:\s+.*?)?\s*<([a-f\d-]+)>", re.I)
FRAME = re.compile(r"^\s*\d+\s+(.+?)\s+(0x[\da-f]+)(?:\s+(.*))?$", re.I)
THREAD = re.compile(r"^Thread (\d+)(?:\s+name:.*)?\s+Crashed(?:::?|\s|$)", re.I)


def legacy(text):
    def field(name):
        return first("^" + re.escape(name) + r":[ \t]*([^\n]+)", text)

    images = []
    sections = {}
    current = None
    queues = {}
    for line in text.splitlines():
        image = IMAGE.match(line)
        if image:
            low, high, name, arch, uuid = image.groups()
            images.append(dict(base=number(low), size=number(high)-number(low)+1,
                               name=name, arch=arch, uuid=uuid))
        crashed = THREAD.match(line)
        state = re.match(r"^Thread (\d+) crashed with .*Thread State", line, re.I)
        if state:
            current = ("state", int(state[1]))
        elif crashed:
            current = int(crashed[1])
            queues[current] = first(r"Dispatch queue:\s*(.*)", line)
        elif plain := re.match(r"^Thread (\d+):", line):
            current = ("plain", int(plain[1]))
        elif line.startswith("Last Exception Backtrace:"):
            current = "last"
        elif line.startswith(("Application Specific Information:", "VM Region Info:", "VM Region Summary:")):
            current = line.split(":")[0]
            sections[current] = [line.partition(":")[2]]
        elif re.match(r"^(?:Thread \d+|Binary Images:|External Modification|Thread State|Last Exception|Application Specific Backtrace|Exception Type:|Termination Reason:|Kernel Triage:)", line):
            current = None
        elif current is not None:
            sections.setdefault(current, []).append(line)
        if current is not None:
            sections.setdefault(current, [])

    def stack(key):
        frames = []
        for line in sections.get(key, []):
            m = FRAME.match(line)
            if m:
                name, pc, sym = m.groups()
                pairs = [(name, number(pc), sym or "")]
            elif key == "last" and line.strip().startswith(("(", "0x")):
                pairs = [("", number(p), "") for p in re.findall(r"0x[\da-fA-F]+", line)]
            else:
                continue
            for name, pc, sym in pairs:
                matches = [im for im in images if im["base"] <= pc < im["base"] + im["size"]
                           and name in ("", "???", im["name"])]
                im = matches[0] if len(matches) == 1 else {}
                frames.append(frame(im.get("name", name), pc, sym.strip(), im))
        return frames

    idx = number(first(r"^(?:Triggered by Thread|Crashed Thread):\s*(\d+)", text))
    marked = [k for k in sections if isinstance(k, int)]
    warnings = []
    if idx is None and len(marked) == 1:
        idx = marked[0]
    if marked and marked != [idx]:
        warnings.append("Conflicting thread markers")
        idx = None
    exception = field("Exception Type")
    if not (exception or marked or "last" in sections or field("Termination Reason")):
        raise ValueError("Expected Apple crash text or an AddressSanitizer report")
    state = "\n".join(sections.get(("state", idx), []))
    key = idx if idx in sections else ("plain", idx)
    regs = dict(re.findall(r"\b(pc|lr|sp|fp|far|esr|x\d+|rip|cr2):\s*(0x[\da-fA-F]+)", state))
    desc = first(r"\besr:\s*0x[\da-f]+\s+([^\n]+)", state)
    if desc:
        regs["esr_description"] = desc
    return dict(format="crash", process=field("Process").split(" [")[0],
                version=field("Version"), os=field("OS Version"),
                exception=dict(type=exception, subtype=field("Exception Subtype"), codes=field("Exception Codes")),
                termination=" ".join([field("Termination Reason"), field("Termination Description")]).strip(),
                reason=[field("Exception Reason"), "\n".join(sections.get("Application Specific Information", []))],
                vm="\n".join(sections.get("VM Region Info", [])), thread=idx, queue=queues.get(idx),
                registers=regs, saved_lr=link_register(regs, images),
                frames=stack(key), last_exception=stack("last"), warnings=warnings)


def asan(text, match):
    traces = {"access": [], "free": [], "allocation": []}
    context = {}
    key = "access"
    for line in text[match.end():].splitlines():
        if "ERROR: AddressSanitizer:" in line or line.startswith("SUMMARY:"):
            break
        if re.match(r"^\s*freed by thread", line, re.I):
            key = "free"
            context[key] = line.strip()
        elif re.match(r"^\s*(?:previously )?allocated by thread", line, re.I):
            key = "allocation"
            context[key] = line.strip()
        elif re.match(r"^\s*Thread .*created by", line):
            key = None
        elif key and re.match(r"^\s*#\d+\s+", line):
            traces[key].append(line.strip())
    return dict(format="asan", error=match[1].removeprefix("attempting "), traces=traces, context=context,
                missing_traces=[k for k, v in traces.items() if not v] if match[1] == "heap-use-after-free" else [],
                access=first(r"^((?:READ|WRITE) of size \d+[^\n]*)", text))


def jetsam(body):
    page = number(body.get("pageSize") or (body.get("memoryStatus") or {}).get("pageSize"))
    victims = []
    for proc in body["processes"]:
        if proc.get("reason"):
            pages = number(proc.get("rpages"))
            victims.append(dict(process=proc.get("name"), reason=proc["reason"], pages=pages,
                                bytes=page * pages if page and pages is not None else None))
    return dict(format="jetsam", victims=victims, page_size=page, largest=body.get("largestProcess"),
                warnings=[] if victims else ["No process with a reported kill reason"])


def metrickit(item):
    meta = item.get("diagnosticMetaData") or item.get("metaData") or {}
    stacks = item["callStackTree"]["callStacks"]
    attributed = [i for i, s in enumerate(stacks) if s.get("threadAttributed")]
    idx = attributed[0] if len(attributed) == 1 else None
    frames, warnings = [], []
    nodes = stacks[idx]["callStackRootFrames"] if idx is not None else []
    while len(nodes) == 1:
        n = nodes[0]
        pc, offset = number(n.get("address")), number(n.get("offsetIntoBinaryTextSegment"))
        base = pc - offset if pc is not None and offset is not None and pc >= offset else None
        image = dict(base=base, uuid=n.get("binaryUUID"), arch=meta.get("platformArchitecture"))
        frames.append(frame(n.get("binaryName"), pc, n.get("symbol") or "", image, offset))
        nodes = n.get("subFrames") or []
    if nodes:
        warnings.append("Branching call tree, only the common prefix is shown")
    return dict(format="metrickit", thread=idx, frames=frames, last_exception=[], registers={},
                version=meta.get("appVersion"), build=meta.get("appBuildVersion"), os=meta.get("osVersion"),
                exception=dict(type=meta.get("exceptionType"), signal=meta.get("signal"),
                               codes=meta.get("exceptionCode")), reason=meta.get("exceptionReason"),
                termination=meta.get("terminationReason"), vm=meta.get("virtualMemoryRegionInfo"), warnings=warnings)


def parse(text):
    text = text.lstrip("\ufeff \r\n\t")
    if not text.startswith("{"):
        match = re.search(r"ERROR: AddressSanitizer: ((?:attempting )?[\w-]+)", text)
        if match and text.count("ERROR: AddressSanitizer:") > 1:
            raise ValueError("Split multiple sanitizer reports before analysis")
        return [asan(text, match) if match else legacy(text)]
    header, end = json.JSONDecoder().raw_decode(text)
    body = json.loads(text[end:]) if text[end:].strip() else header
    if "processes" in body and ("memoryStatus" in body or "pageSize" in body or "largestProcess" in body):
        return [jetsam(body)]
    if "crashDiagnostics" in body:
        if not body["crashDiagnostics"]:
            raise ValueError("No MetricKit crash diagnostics")
        return [metrickit(item) for item in body["crashDiagnostics"]]
    if "callStackTree" in body and "diagnosticMetaData" in body:
        return [metrickit(body)]
    return [ips(body, header)]
