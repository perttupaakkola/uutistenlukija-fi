"""The green gate must report genuine failures and enforce its isolation limits."""
import json
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from ops import test as runner


class TestRunner(unittest.TestCase):
    def test_source_changes_invalidate_a_run_while_ignored_results_do_not(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / '.gitignore').write_text('.test-results/\n')
            file = root / 'test_example.py'
            file.write_text('reviewed input')
            before = runner.source_fingerprint(root)
            file.write_text('changed during execution')
            self.assertNotEqual(before, runner.source_fingerprint(root))
            file.write_text('reviewed input')
            (root / '.test-results').mkdir()
            (root / '.test-results/result.json').write_text('{}')
            self.assertEqual(before, runner.source_fingerprint(root))
            (root / 'test_new.py').write_text('new test file')
            self.assertNotEqual(before, runner.source_fingerprint(root))

    def test_low_memory_is_a_clear_red_exit_before_starting_workers(self):
        output = io.StringIO()
        with patch.object(runner, 'available_mib', return_value=0), contextlib.redirect_stdout(output):
            self.assertEqual(runner.main([]), 1)
        self.assertIn('RED resource check: need at least', output.getvalue())

    def test_worker_budget_leaves_headroom_and_rejects_oversubscription(self):
        self.assertEqual(runner.worker_count(2048, 4), 3)
        self.assertEqual(runner.worker_count(2048, 4, 2), 2)
        self.assertEqual(runner.worker_count(1000, 4), 1)
        self.assertEqual(runner.worker_count(2048, 1), 1)
        for available, cpus, requested in ((800, 4, None), (1000, 4, 2), (2048, 4, 4), (2048, 4, 0)):
            with self.subTest(available=available, requested=requested), self.assertRaises(ValueError):
                runner.worker_count(available, cpus, requested)

    def test_shuffle_preserves_every_file_and_is_reproducible(self):
        paths = [Path(f'test_{i}.py') for i in range(10)]
        timings = {paths[0].name: {'seconds': 100}}
        self.assertEqual(runner.file_order(paths, timings)[0], paths[0])
        self.assertCountEqual(runner.file_order(paths, timings, 42), paths)
        self.assertEqual(runner.file_order(paths, timings, 42), runner.file_order(paths, timings, 42))
        self.assertNotEqual(runner.file_order(paths, timings, 42), runner.file_order(paths, timings, 17))

    def probe(self, code, offset=0):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'test_probe.py'
            path.write_text(code)
            return runner.run_file(path, offset, threading.Event())

    def test_error_and_subtest_failure_names_survive_process_boundary(self):
        result = self.probe('''import unittest
class Probe(unittest.TestCase):
    def test_failure(self):
        with self.subTest(row='changed'):
            self.assertEqual(1, 2)
    def test_error(self):
        raise ValueError('synthetic fault')
''')
        self.assertEqual(result['tests'], 2)
        self.assertCountEqual(result['failures'], [
            'test_probe.Probe.test_error', "test_probe.Probe.test_failure (row='changed')"])
        self.assertIn('synthetic fault', result['log'])

    def test_crashed_process_cannot_report_green(self):
        result = self.probe('import os; os._exit(7)')
        self.assertTrue(result['failures'])
        self.assertIn('worker exit 7', '; '.join(result['failures']))

    def test_skipped_and_expected_failure_cases_cannot_report_green(self):
        result = self.probe('''import unittest
class Probe(unittest.TestCase):
    @unittest.skip('synthetic omitted check')
    def test_skip(self): pass
    @unittest.expectedFailure
    def test_red(self): self.fail('synthetic red')
''')
        self.assertEqual(result['tests'], 2)
        self.assertEqual(len(result['failures']), 2)
        self.assertIn('skipped', '; '.join(result['failures']))
        self.assertIn('expected failure', '; '.join(result['failures']))

    def test_worker_blocks_production_files_and_network(self):
        result = self.probe(f'ROOT = {str(runner.ROOT.resolve())!r}\n' + '''import os, socket, sqlite3, unittest
from pathlib import Path
class Probe(unittest.TestCase):
    def test_boundaries(self):
        # The edit checkout is off limits, except when this suite is running inside it.
        checkout = os.environ.get('UUT_TEST_LIVE_CHECKOUT', '/home/pertt/work/uutistenlukija')
        paths = ['/home/pertt/.local/share/uutistenlukija/jobs.sqlite']
        if os.path.realpath(checkout) != ROOT:
            paths.append(checkout + '/config.json')
        for path in paths:
            with self.assertRaisesRegex(PermissionError, 'Production files forbidden'):
                Path(path).read_bytes()
        with self.assertRaisesRegex(PermissionError, 'Production files forbidden'):
            sqlite3.connect('file:/home/pertt/.local/share/uutistenlukija/jobs.sqlite?mode=ro', uri=True)
        with self.assertRaisesRegex(PermissionError, 'Network forbidden'):
            socket.getaddrinfo('example.invalid', 443)
''')
        self.assertEqual(result['failures'], [], result['log'])
        self.assertEqual(result['tests'], 1)

    def test_shifted_wall_clock_reaches_python_cli_children(self):
        result = self.probe('''import datetime, json, subprocess, sys, time, unittest
class Probe(unittest.TestCase):
    def test_clock(self):
        import sitecustomize as clock
        import os, tempfile
        from pathlib import Path
        shifted = datetime.datetime.now(datetime.timezone.utc)
        self.assertAlmostEqual(shifted.timestamp() - clock.real_time(), 10 * 86400, delta=2)
        self.assertEqual(datetime.date.today(), shifted.astimezone().date())
        self.assertAlmostEqual(time.time() - clock.real_time(), 10 * 86400, delta=2)
        stamp = float(subprocess.check_output([sys.executable, '-B', '-c', 'import time; print(time.time())']))
        self.assertAlmostEqual(stamp - clock.real_time(), 10 * 86400, delta=2)
        stamp = float(subprocess.check_output(['node', '-p', 'Date.now()'])) / 1000
        self.assertAlmostEqual(stamp - clock.real_time(), 10 * 86400, delta=2)
        self.assertEqual(time.strftime('%Y-%m-%d', time.gmtime()), shifted.date().isoformat())
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'fresh.txt'
            path.write_text('fresh')
            self.assertAlmostEqual(path.stat().st_mtime, time.time(), delta=2)
            old = time.time() - 3600
            os.utime(path, (old, old))
            info = path.stat()
            self.assertAlmostEqual(info.st_mtime, old, delta=.01)
            self.assertAlmostEqual(info.st_mtime_ns / 1e9, old, delta=.01)
            self.assertEqual(info.st_size, 5)
            with path.open('rb') as stream:
                self.assertAlmostEqual(os.fstat(stream.fileno()).st_mtime, old, delta=.01)
''', offset=10)
        self.assertEqual(result['failures'], [], result['log'])

    def test_memory_pressure_stops_the_file_with_a_named_failure(self):
        with patch.object(runner, 'available_mib', return_value=0):
            result = self.probe('import time; time.sleep(20)')
        self.assertTrue(result['failures'])
        self.assertIn('memory pressure', '; '.join(result['failures']))
