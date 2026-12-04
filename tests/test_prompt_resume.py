import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from news_mvp import live


# Real result printed by the 19:30 UTC tick on 4 Dec 2026 (article 3a630e30).
REAL_BUDGET_STOP = {
    "status": "preparation_continues",
    "job_id": "3a630e30c1b769ae242510dc208070b09260b92637d21297fe9ace69cbd1220c",
    "reason": "Tick time budget reached during blob upload; resuming next tick",
}


class PromptResume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config = root / 'config.json'
        self.config.write_text(json.dumps({'enabled': True, 'backend': 'fixture',
                                           'state_dir': str(root / 'state'),
                                           'output_dir': str(root / 'private')}))
        self.calls = []

    def run_(self, result):
        def runner(cmd, **kw):
            self.calls.append(cmd)
            return SimpleNamespace(returncode=0, stderr='')
        return live.schedule_prompt_resume(result, self.config, runner=runner)

    def test_budget_stop_books_one_prompt_resume_of_the_sole_publisher(self):
        out = self.run_(REAL_BUDGET_STOP)
        self.assertEqual(out, {'scheduled': True, 'attempt': 1})
        cmd = self.calls[0]
        self.assertEqual(cmd[:2], ['systemd-run', '--user'])
        self.assertEqual(cmd[-3:], ['start', '--no-block', 'uutistenlukija-mvp.service'])
        self.assertIn('uutistenlukija-mvp.service', cmd)
        self.assertIn(f'--on-active={live.RESUME_DELAY_SECONDS}', cmd)
        self.assertLess(live.RESUME_DELAY_SECONDS, 120)

    def test_bounded_per_article(self):
        outs = [self.run_(REAL_BUDGET_STOP) for _ in range(live.RESUME_TICKS_PER_JOB + 2)]
        self.assertEqual(len(self.calls), live.RESUME_TICKS_PER_JOB)
        self.assertFalse(outs[-1]['scheduled'])
        # distinct unit names, so a pending timer never collides with the next one
        units = [a for c in self.calls for a in c if a.startswith('--unit=')]
        self.assertEqual(len(set(units)), len(self.calls))

    def test_other_results_do_not_resume(self):
        for result in ({'status': 'deployed', 'job_id': 'ab'},
                       {'status': 'preparation_continues', 'job_id': 'ab', 'reason': 'Upstream outage: x'},
                       {'status': 'idle'}, None):
            self.assertIsNone(self.run_(result))
        self.assertEqual(self.calls, [])

    def test_scheduler_failure_never_breaks_the_tick(self):
        def boom(cmd, **kw):
            raise FileNotFoundError('systemd-run')
        out = live.schedule_prompt_resume(REAL_BUDGET_STOP, self.config, runner=boom)
        self.assertFalse(out['scheduled'])


if __name__ == '__main__':
    unittest.main()
