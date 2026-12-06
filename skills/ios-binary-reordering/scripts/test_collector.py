"""Real compiler/linker regression for pre-main and first-hit capture on macOS."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from generate import parse_symbol


def run_checked(command, **kwargs):
    """Keep compiler/exporter diagnostics visible when CI differs from the host."""
    kwargs.update(check=True, capture_output=True, text=True)
    try:
        return subprocess.run(command, **kwargs)
    except subprocess.CalledProcessError as error:
        raise AssertionError(
            f"Command failed: {command!r}\nstdout:\n{error.stdout}\nstderr:\n{error.stderr}"
        ) from error


def retrieve_trace(result, destination):
    """Use Foundation's reported path; some macOS versions ignore TMPDIR."""
    logs = result.stdout + '\n' + result.stderr
    matches = re.findall(r'LaunchOrder exported \d+ PCs to (.+)', logs)
    if not matches:
        raise AssertionError(f'Fixture did not report an export:\n{logs}')
    source = Path(matches[-1].strip())
    if not re.fullmatch(r'launch-order-fixture-\d+\.json', source.name):
        raise AssertionError(f'Unexpected fixture output path: {source}')
    if source.resolve() != destination.resolve():
        destination.write_bytes(source.read_bytes())
        source.unlink()


class FixtureTraceLocationTests(unittest.TestCase):
    def test_retrieves_actual_export_outside_requested_temp_directory(self):
        with tempfile.TemporaryDirectory() as actual, tempfile.TemporaryDirectory() as requested:
            source = Path(actual) / 'launch-order-fixture-1234.json'
            source.write_text('{"format":1}')
            destination = Path(requested) / 'launch-order-trace.json'
            result = subprocess.CompletedProcess([], 0, stdout='',
                stderr=f'LaunchOrder exported 6 PCs to {source}\n')
            retrieve_trace(result, destination)
            self.assertEqual(destination.read_text(), '{"format":1}')
            self.assertFalse(source.exists())


@unittest.skipUnless(sys.platform == 'darwin', 'requires Apple clang and Mach-O')
class CollectorIntegrationTests(unittest.TestCase):
    def test_capture_and_link(self):
        tools = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix='am-order-test-') as temp:
            root = Path(temp)
            binary = root / 'fixture'
            flags = ['xcrun', 'clang', '-fobjc-arc', '-fmodules',
                     f'-fmodules-cache-path={root / "modules"}',
                     '-fsanitize-coverage=func,trace-pc-guard', '-framework', 'Foundation',
                     str(tools / 'collector_fixture.m')]
            run_checked([*flags, '-o', str(binary)], check=True, capture_output=True)
            captured = run_checked([str(binary)], check=True, capture_output=True,
                           env={**os.environ, 'TMPDIR': temp + '/'})
            trace = root / 'launch-order-trace.json'
            retrieve_trace(captured, trace)
            order = root / 'launch.order'
            run_checked([sys.executable, str(tools / 'generate.py'), '--binary', str(binary),
                            '--trace', str(trace), '--output', str(order)],
                           check=True, capture_output=True)
            names = order.read_text().splitlines()
            self.assertLess(names.index('+[LOTestLoad load]'), names.index('_main'))
            self.assertLess(names.index('_LOTestBeforeMain'), names.index('_LOTestEarly'))
            self.assertLess(names.index('_LOTestEarly'), names.index('_main'))
            self.assertLess(names.index('_main'), names.index('_LOTestSecond'))
            self.assertNotIn('_LOTestAfterStop', names)
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(json.loads(trace.read_text())['dropped'], 0)
            reordered = root / 'reordered'
            run_checked([*flags, f'-Wl,-order_file,{order}', '-o', str(reordered)],
                           check=True, capture_output=True)
            nm = subprocess.check_output(['xcrun', 'nm', '-nm', str(reordered)], text=True)
            addresses = {s[1]: s[0] for line in nm.splitlines() if (s := parse_symbol(line))}
            actual = [addresses[name] for name in names]
            self.assertEqual(actual, sorted(actual))
            # Exercise the generic public timer API and actual helper exclusion.
            captured = run_checked([str(binary)], check=True, capture_output=True,
                           env={**os.environ, 'TMPDIR': temp + '/', 'LO_TEST_SCHEDULE': '1'}, timeout=15)
            retrieve_trace(captured, trace)
            self.assertIn('timer scheduled', json.loads(trace.read_text())['capture_window'])
            timer_order = root / 'timer.order'
            run_checked([sys.executable, str(tools / 'generate.py'), '--binary', str(binary),
                            '--trace', str(trace), '--output', str(timer_order)],
                           check=True, capture_output=True)
            self.assertNotIn('___LOScheduleExport_block_invoke', timer_order.read_text())
            # A trace from another build must be rejected before an output is written.
            wrong = root / 'wrong.order'
            result = subprocess.run([sys.executable, str(tools / 'generate.py'),
                                     '--binary', str(reordered), '--trace', str(trace),
                                     '--output', str(wrong)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(wrong.exists())


if __name__ == '__main__':
    unittest.main()
