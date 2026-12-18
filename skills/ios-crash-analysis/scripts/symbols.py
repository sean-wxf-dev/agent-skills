"""Optional local symbol lookup, grouped by UUID, slice and load address."""
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import uuid

from reports import number


def identity(value):
    try:
        parsed = uuid.UUID(str(value))
        return parsed.hex if parsed.int else None
    except ValueError:
        return None


def xcrun(*args):
    return subprocess.run(["xcrun", *args], check=True, capture_output=True, text=True, timeout=60).stdout


def index_symbols(paths):
    catalog = defaultdict(dict)
    for path in paths:
        root = Path(path).resolve(strict=True)
        files = [root] if root.is_file() else sorted(root.glob("**/Contents/Resources/DWARF/*"))
        if not files:
            raise ValueError(f"No dSYM DWARF found in {root.name}")
        for file in files:
            if not file.is_file() or file.name.startswith("."):
                continue
            result = xcrun("dwarfdump", "--uuid", str(file))
            for uid, arch in re.findall(r"UUID: ([a-fA-F0-9-]+) \(([\w]+)\)", result):
                if identity(uid):
                    catalog[identity(uid)][arch] = file
    if paths and not catalog:
        raise ValueError("No usable UUIDs found in supplied symbols")
    return catalog


def resolve(report, catalog):
    groups = defaultdict(list)
    for key in ("frames", "last_exception", "saved_lr"):
        for f in report.get(key, []):
            f["status"] = "reported" if f["symbol"] else "unresolved"
            if not catalog:
                continue
            slices = catalog.get(identity(f["uuid"]))
            if not slices:
                f["lookup"] = "uuid_unavailable" if not identity(f["uuid"]) else "no_matching_uuid"
                continue
            arch = f["arch"] or (next(iter(slices)) if len(slices) == 1 else None)
            if arch not in slices:
                f["lookup"] = "slice_mismatch"
                continue
            if not f["base"] or not f["pc"] or not 0 <= number(f["base"]) <= number(f["pc"]) < 2**64:
                f["lookup"] = "invalid_address"
                continue
            groups[slices[arch], arch, f["base"]].append(f)
    for (path, arch, base), frames in groups.items():
        for i in range(0, len(frames), 128):
            batch = frames[i:i+128]
            try:
                names = xcrun("atos", "-o", str(path), "-arch", arch, "-l", base,
                              *(f["pc"] for f in batch)).splitlines()
            except (OSError, subprocess.SubprocessError):
                names = []
            if len(names) != len(batch):
                report["warnings"].append(f"atos output unavailable or ambiguous for {path.name}")
                for f in batch:
                    f["lookup"] = "atos_error"
                continue
            for f, name in zip(batch, names):
                if not name.strip() or re.match(r"\s*(?:0x|\?+|<redacted>|___lldb_unnamed_symbol|atos:)", name):
                    f["lookup"] = "no_symbol"
                    continue
                f.update(status="symbolicated", lookup="matched", resolved=name)
