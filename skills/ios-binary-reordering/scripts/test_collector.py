"""Real compiler/linker regression for pre-main and first-hit capture on macOS."""
import json
import os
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
            run_checked([str(binary)], check=True, capture_output=True,
                           env={**os.environ, 'TMPDIR': temp + '/'})
            trace = root / 'launch-order-trace.json'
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
            run_checked([str(binary)], check=True, capture_output=True,
                           env={**os.environ, 'TMPDIR': temp + '/', 'LO_TEST_SCHEDULE': '1'}, timeout=15)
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
