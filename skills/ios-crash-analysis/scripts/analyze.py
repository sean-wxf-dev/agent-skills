#!/usr/bin/env python3
"""Read one local report per input and emit a JSON array of evidence."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from reports import address, first, number, parse
from symbols import index_symbols, resolve


def strings(value):
    if isinstance(value, dict):
        return " ".join(strings(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(strings(v) for v in value)
    return str(value) if value is not None else ""


def symbol(f):
    return f.get("resolved") or f["symbol"] or ""


def arm64_operand(report, pc, addr):
    """Decode just integer LDR/STR (including B/H) with unsigned immediate."""
    if not report.get("pc_bytes") or not report["frames"] or pc is None:
        return None
    top = report["frames"][0]
    if top["arch"] not in ("arm64", "arm64e") or number(top["pc"]) != pc:
        return None
    word = int.from_bytes(bytes.fromhex(report["pc_bytes"]), "little")
    # Arm A64 unsigned offset, V=0, opc=00 (store) or 01 (load).
    if word & 0x3F800000 != 0x39000000:
        return None
    width = 1 << (word >> 30)
    displacement = ((word >> 10) & 0xfff) * width
    rn = (word >> 5) & 31
    key = {29: "fp", 30: "lr", 31: "sp"}.get(rn, f"x{rn}")
    base = number(report["registers"].get(key))
    if base is None:
        return None
    effective = (base + displacement) % (1 << 64)
    return dict(operation="read" if word & (1 << 22) else "write",
                width=width, register=key, base=address(base), displacement=displacement,
                effective_address=address(effective), matches_exception=effective == addr if addr is not None else None)


def fault(report, top):
    exc, regs = report["exception"], report["registers"]
    info = strings(exc)
    codes = exc.get("rawCodes") or []
    addr = number(codes[1]) if isinstance(codes, list) and len(codes) >= 2 else None
    if addr is None:
        addr = number(first(r"\bat\s+(0x[\da-f]+)", info) or
                      first(r"(?:0x[\da-f]+|\d+)\s*,\s*(0x[\da-f]+)", str(exc.get("codes"))))
    pc = number(regs.get("pc", regs.get("rip")))
    far = number(regs.get("far", regs.get("cr2")))
    evidence = []
    if far is not None and addr is not None and far != addr:
        report["warnings"].append("Fault register and exception address differ")
    access = "unknown"
    if pc is not None and addr is not None:
        access = "instruction_fetch" if pc == addr else "data"
    esr = number(regs.get("esr"))
    # AArch64 ESR_ELx EC values for lower/same EL instruction and data aborts.
    if esr is not None and esr >> 26 in (0x20, 0x21, 0x24, 0x25):
        kind = "instruction_fetch" if esr >> 26 in (0x20, 0x21) else "data"
        if access not in ("unknown", kind):
            report["warnings"].append("ESR conflicts with PC comparison")
            access = "unknown"
        else:
            access = kind
            if kind == "data" and not esr & (1 << 8):
                evidence.append("write" if esr & (1 << 6) else "read")
    operand = arm64_operand(report, pc, addr) if access == "data" else None
    if operand:
        if operand["matches_exception"] is False:
            report["warnings"].append("Operand address differs from exception address")
        elif operand["matches_exception"] and operand["base"] == "0x0":
            evidence.append("zero_base_operand")
        if evidence and operand["operation"] not in evidence:
            report["warnings"].append("Instruction and ESR disagree on access direction")
    if addr is not None and 0 <= addr < 4096:
        evidence.append("low_address")
    if "pointer authentication" in info.lower():
        evidence.append("possible_pac_failure")
    if re.search(r"\bKERN_PROTECTION_FAILURE\b", info):
        evidence.append("protection_fault")
    if re.search(r"\bKERN_INVALID_ADDRESS\b", info):
        evidence.append("unmapped_address")
    if re.search(r"^_?objc_(?:msgSend|retain|release|storeStrong|loadWeak|destroyWeak)", top):
        evidence.append("objc_lifetime_or_corruption")
    if re.search(r"^_?swift_(?:retain|release|unknownObject|unowned|weak)", top):
        evidence.append("swift_lifetime_or_corruption")
    if re.search(r"^_*(?:malloc|free|tiny_free|nanov2|szone|realloc)", top):
        evidence.append("allocator_site")
    if re.search(r"^_*(?:memcpy|memmove|memset|bcopy|strlen|strcmp)", top):
        evidence.append("buffer_operation")
    if re.search(r"--->\s*STACK GUARD", report.get("vm") or "", re.I):
        evidence.append("stack_guard")
    matches = [k for k, v in regs.items() if re.fullmatch(r"x\d+|lr|sp|fp", k)
               and addr and number(v) == addr]
    return dict(address=address(addr), pc=address(pc), far=address(far), access=access,
                signals=evidence, registers_equal_to_address=matches, operand=operand)


def analyze(report, catalog):
    if report["format"] == "jetsam":
        report["category"] = "jetsam_event"
        return report
    if report["format"] == "asan":
        report["category"] = "asan_" + report["error"].replace("-", "_")
        return report

    resolve(report, catalog)
    if report["thread"] is None or not report["frames"]:
        report["warnings"].append("Missing unambiguous faulting thread or stack")
    exc = report["exception"]
    error = strings(exc)
    reason = strings(report.get("reason"))
    termination = strings(report.get("termination"))
    stack = report["frames"]
    top = symbol(stack[0]) if stack else ""
    head = " ".join(symbol(f) for f in stack[:8])
    clues = []
    if exc.get("type") == 1 or exc.get("signal") in (10, 11) or re.search(r"EXC_BAD_ACCESS|SIGSEGV|SIGBUS", error):
        report["fault"] = fault(report, top)
        clues.append("memory_access")
    if re.search(r"\b(?:0x0*8badf00d|2343432205|watchdog transgression)\b", termination, re.I):
        clues.append("watchdog")
    if re.search(r"\bDYLD\b|Library not loaded|Symbol not found", termination, re.I):
        clues.append("dyld")
    if re.search(r"CODESIGNING|Code Signature Invalid", termination, re.I):
        clues.append("code_signing")
    if re.search(r"message sent to deallocated instance", reason, re.I):
        clues.append("zombie_message")
    if re.search(r"double free|pointer being freed was not allocated|corrupt.*heap|incorrect checksum|malloc: .*error", reason, re.I):
        clues.append("allocator_diagnostic")
    if re.search(r"unexpectedly found nil|unwrapping an Optional", reason, re.I):
        clues.append("swift_nil")
    if re.search(r"index out of range|array index is out of range", reason, re.I):
        clues.append("bounds_trap")
    if "unowned" in reason.lower() and "deallocated" in reason.lower():
        clues.append("swift_unowned")
    if re.search(r"uncaught exception of type|__cxa_throw|__cxa_rethrow", reason + " " + head):
        clues.append("cpp_exception_candidate")
    if re.search(r"objc_exception_throw|NS\w+Exception|uncaught exception '", reason + " " + head) or report["last_exception"]:
        clues.append("language_exception")
    if re.search(r"swift_task_checkIsolated|dispatch_assert_queue_fail|swift_task_reportUnexpectedExecutor", head):
        clues.append("isolation_or_queue_assertion")
    if re.search(r"_assertionFailure|swift_reportFatalError|Fatal error:|Precondition failed", head + " " + reason):
        clues.append("runtime_assertion")
    names = []
    for f in stack[:256]:
        location = (f["uuid"], f["offset"]) if f["uuid"] and f["offset"] else None
        names.append(location or symbol(f))
    for width in range(1, min(17, len(names)//5 + 1)):
        if any(all(names[i:i+width]) and names[i:i+width]*5 == names[i:i+width*5]
               for i in range(len(names)-width*5+1)):
            clues.append("repeating_frames")
            break
    for marker, tag in (("EXC_RESOURCE", "resource"), ("EXC_GUARD", "guard"), ("SIGABRT", "abort"),
                        ("SIGTRAP", "trap"), ("SIGILL", "illegal_instruction"), ("SIGKILL", "killed")):
        if marker in error:
            clues.append(tag)
    report["category"] = clues[0] if clues else "unclassified"
    report["observations"] = clues
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", help="Local files or - for stdin")
    parser.add_argument("--symbols", action="append", default=[], help="dSYM, DWARF or archive directory (repeatable)")
    args = parser.parse_args()
    try:
        catalog = index_symbols(args.symbols)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        parser.error(f"Symbol lookup unavailable ({err}). Omit --symbols for parsing only.")
    results = []
    failed = False
    for path in args.reports:
        try:
            text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
            parsed = [analyze(item, catalog) for item in parse(text)]
            json.dumps(parsed, allow_nan=False)
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError) as err:
            failed = True
            parsed = [{"error": f"{type(err).__name__}: {err}"}]
        for item in parsed:
            item["input"] = Path(path).name
            results.append(item)
    print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
