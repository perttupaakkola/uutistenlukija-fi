"""A long browser check lets go of the pages it has left.

On 24 December 2026 one check held 3 GB in processes of pages it had already finished with."""
import os
from pathlib import Path
import tempfile
import unittest
from ops import browser_check, reader_check as reader
from ops.browser_check import browser, guard_requests


def page_processes():
    """This test's own Chromium page processes."""
    parents, pages = {}, set()
    for folder in Path('/proc').glob('[0-9]*'):
        try:
            parents[int(folder.name)] = int((folder/'stat').read_text().rsplit(')', 1)[1].split()[1])
            if b'--type=renderer' in (folder/'cmdline').read_bytes():
                pages.add(int(folder.name))
        except OSError:
            continue
    def ours(pid):
        while pid > 1:
            pid = parents.get(pid, 0)
            if pid == os.getpid():
                return True
        return False
    return sum(map(ours, pages))


@unittest.skipUnless(Path(reader.CHROMIUM).is_file(), 'Configured Chromium is not installed')
class PagesAreLetGo(unittest.TestCase):
    def test_visiting_more_pages_does_not_hold_more_pages(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for number in range(7):
                (folder/f'{number}.html').write_text('<!doctype html><meta charset="utf-8"><title>Sivu</title><main>'
                                                     + '<p>Juttu</p>'*3000 + '</main>')
            with browser_check.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                processes, nodes = [], []
                for number in range(7):
                    reader.navigate(cdp, f'{base}/{number}.html', 390, 'light')
                    processes.append(page_processes())
                    nodes.append(cdp.call('Memory.getDOMCounters')['nodes'])
                self.assertGreater(processes[0], 0)
                self.assertLessEqual(max(processes), processes[0]+1, processes)
                self.assertLess(nodes[-1], 2*nodes[0], nodes)

    def test_both_browser_starters_use_the_same_setting(self):
        for name in ('browser_check.py', 'reader_check.py'):
            source = Path(reader.__file__).with_name(name).read_text()
            self.assertEqual(source.count("'--headless=new'"), 1, name)
            started = source[source.index("'--headless=new'"):].split("'about:blank'")[0]
            self.assertIn('ONE_PAGE_AT_A_TIME', started, name)


if __name__ == '__main__':
    unittest.main()
