#!/usr/bin/env python3
"""Generate a Mach-O linker order from a matching first-hit trace or historical seed."""
import argparse
import bisect
import hashlib
import json
from pathlib import Path
import re
import subprocess


SYMBOL = re.compile(
    r'^([0-9a-fA-F]+) \(__TEXT,__text\) '
    r'(?:non-external|external|private external|weak external|weak private external) '
    r'(?:\(was a private external\) )?(.+)$'
)


def parse_symbol(line):
    match = SYMBOL.match(line.rstrip())
    return (int(match[1], 16), match[2]) if match else None


def parse_text_bounds(dump):
    match = re.search(
        r'sectname __text\s+segname __TEXT\s+addr (0x[0-9a-fA-F]+)\s+size (0x[0-9a-fA-F]+)', dump
    )
    if not match:
        raise ValueError('Cannot find __TEXT,__text section')
    start, size = (int(s, 16) for s in match.groups())
    return start, start + size


def select_uuid(dump, arch):
    matches = re.findall(r'UUID: ([A-Fa-f0-9-]+) \(([^)]+)\)', dump)
    values = [uuid.upper() for uuid, architecture in matches if architecture == arch]
    if len(values) != 1:
        raise ValueError(f'Expected exactly one UUID for architecture {arch}')
    return values[0]


def select_seed(lines, defined):
    return list(dict.fromkeys(s for s in lines if s in defined))


def resolve(pcs, symbols, bounds=None, exclude_prefixes=()):
    addresses = [a for a, _ in symbols]
    result = []
    for pc in pcs:
        point = pc - 1  # Return address can equal the next function's start.
        if bounds and not bounds[0] <= point < bounds[1]:
            raise ValueError(f'PC outside __TEXT,__text: {pc:#x}')
        index = bisect.bisect_right(addresses, point) - 1
        if index < 0:
            raise ValueError(f'PC before first code symbol: {pc:#x}')
        result.append(symbols[index][1])
    prefixes = ('___LOScheduleExport_block_invoke', *exclude_prefixes)
    return list(dict.fromkeys(s for s in result if not s.startswith(prefixes)))


def run(*args):
    return subprocess.check_output(args, text=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True, help='Unstripped image from the capture build')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--trace', type=Path)
    source.add_argument('--seed', type=Path, help='Historical input; output will be marked candidate')
    parser.add_argument('--arch', choices=('arm64', 'x86_64'), help='Defaults to trace architecture or arm64 for legacy traces/seeds')
    parser.add_argument('--exclude-prefix', action='append', default=[])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text()) if args.trace else None
    if trace is not None:
        if trace.get('format') != 1 or type(trace.get('dropped')) is not int or trace['dropped'] != 0:
            raise ValueError('Unsupported trace format, missing loss count, or collector overflow')
        if not isinstance(trace.get('pcs'), list) or not trace['pcs']:
            raise ValueError('A nonempty PC trace is required')
    arch = args.arch or (trace.get('architecture', 'arm64') if trace else 'arm64')
    if arch not in ('arm64', 'x86_64'):
        raise ValueError(f'Unsupported architecture: {arch}')
    if trace and trace.get('architecture', arch) != arch:
        raise ValueError('Trace architecture does not match --arch')
    binary = args.binary.resolve(strict=True)
    uuid = select_uuid(run('xcrun', 'dwarfdump', '--uuid', str(binary)), arch)
    if trace and trace['uuid'].upper() != uuid:
        raise ValueError('Trace UUID mismatch; use the exact capture image')
    bounds = parse_text_bounds(run('xcrun', 'otool', '-arch', arch, '-l', str(binary)))
    symbols = []
    with subprocess.Popen(['xcrun', 'nm', '-arch', arch, '-nm', str(binary)], stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            symbol = parse_symbol(line)
            if symbol:
                symbols.append(symbol)
        status = proc.wait()
    if status != 0 or not symbols:
        raise ValueError('Cannot read code symbols; use an unstripped capture image')
    symbols.sort(key=lambda item: item[0])
    metadata = {'binary': str(binary), 'uuid': uuid, 'architecture': arch}
    if args.seed:
        lines = args.seed.read_text().splitlines()
        order = select_seed(lines, {s for _, s in symbols})
        metadata.update(kind='historical-seed-candidate', seed=str(args.seed), input_lines=len(lines), removed=len(lines)-len(order))
    else:
        order = resolve([int(pc, 16) for pc in trace['pcs']], symbols, bounds, args.exclude_prefix)
        metadata.update(kind='runtime-first-hit', trace=str(args.trace), pcs=len(trace['pcs']),
                        capture_window=trace.get('capture_window'), dropped=0,
                        excluded_other_images=trace.get('excluded_other_images'))
    if not order:
        raise ValueError('Refusing to write an empty order file')
    metadata_path = args.output.with_suffix(args.output.suffix + '.json')
    reserved = {binary, *(p.resolve() for p in (args.trace, args.seed) if p)}
    if args.output.resolve() in reserved or metadata_path.resolve() in reserved:
        raise ValueError('Output must not overwrite the binary or input data')
    content = '\n'.join(order) + '\n'
    metadata.update(symbols=len(order), order_sha256=hashlib.sha256(content.encode()).hexdigest())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(content)
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
