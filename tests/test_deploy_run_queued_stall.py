"""Real case 20 Dec 2026: deploy run 50691569578 sat 'queued' at GitHub for 37 min."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from news_mvp import publish

RUN_ID = 50691569578
CREATED = '2026-12-20T22:57:00Z'
NOW = datetime(2026, 12, 20, 23, 34, tzinfo=timezone.utc)
# Shape of GitHub's answer during the stall (job not yet created / no runner).
QUEUED_JOBS = {'jobs': [{'status': 'queued', 'runner_name': '', 'started_at': '2026-12-20T23:34:09Z', 'steps': []}]}
RAN_JOBS = {'jobs': [{'status': 'completed', 'runner_name': 'GitHub Actions 1',
                      'steps': [{'name': 'Deploy to Cloudflare Pages', 'conclusion': 'cancelled'}]}]}


class Fake:
    def __init__(self, states, jobs=QUEUED_JOBS):
        self.states = list(states)
        self.jobs = jobs
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ('gh', 'api') and args[2].endswith('/jobs'):
            return json.dumps(self.jobs)
        if args[:2] == ('gh', 'api'):
            state = self.states[0] if len(self.states) == 1 else self.states.pop(0)
            return json.dumps(dict(state, created_at=CREATED))
        if args[:3] in (('gh', 'run', 'cancel'), ('gh', 'run', 'rerun')):
            return ''
        raise AssertionError(args)

    def actions(self):
        return [a[:3] for a in self.calls if a[:2] == ('gh', 'run')]


QUEUED = {'status': 'queued', 'conclusion': None, 'run_attempt': 1}
CANCELLED = {'status': 'completed', 'conclusion': 'cancelled', 'run_attempt': 1}


class QueuedStallTests(unittest.TestCase):
    def rescue(self, fake, run_status='queued', conclusion='', now=NOW):
        with patch('news_mvp.publish.cmd', side_effect=fake):
            return publish.rescue_queued_run({'databaseId': RUN_ID, 'status': run_status, 'conclusion': conclusion},
                                             now=now, sleep=lambda s: None)

    def test_real_stall_is_cancelled_and_rerun_once(self):
        fake = Fake([QUEUED, QUEUED, CANCELLED])
        self.assertEqual(self.rescue(fake), 'rerun')
        self.assertEqual(fake.actions(), [('gh', 'run', 'cancel'), ('gh', 'run', 'rerun')])

    def test_young_queued_run_is_left_alone(self):
        fake = Fake([QUEUED])
        self.assertIsNone(self.rescue(fake, now=datetime(2026, 12, 20, 23, 5, tzinfo=timezone.utc)))
        self.assertEqual(fake.actions(), [])

    def test_second_attempt_is_never_rescued_again(self):
        fake = Fake([dict(QUEUED, run_attempt=2)])
        self.assertIsNone(self.rescue(fake))
        self.assertEqual(fake.actions(), [])

    def test_slow_cancel_reruns_next_tick(self):
        fake = Fake([QUEUED, dict(QUEUED, status='in_progress')])
        self.assertEqual(self.rescue(fake), 'cancelling')
        fake2 = Fake([CANCELLED])
        self.assertEqual(self.rescue(fake2, run_status='completed', conclusion='cancelled'), 'rerun')
        self.assertEqual(fake2.actions(), [('gh', 'run', 'rerun')])

    def test_cancel_after_job_ran_is_not_rerun_here(self):
        fake = Fake([CANCELLED], jobs=RAN_JOBS)
        self.assertIsNone(self.rescue(fake, run_status='completed', conclusion='cancelled'))
        self.assertEqual(fake.actions(), [])

    def test_successful_run_costs_no_api_call(self):
        fake = Fake([QUEUED])
        self.assertIsNone(self.rescue(fake, run_status='completed', conclusion='success'))
        self.assertEqual(fake.calls, [])

    def test_watch_is_bounded(self):
        import subprocess
        def slow(*a, **k):
            raise subprocess.TimeoutExpired(a[0], k.get('timeout'))
        with patch('news_mvp.publish.subprocess.run', side_effect=slow) as run:
            publish.watch_run(RUN_ID)
        self.assertEqual(run.call_args.kwargs['timeout'], publish.WATCH_TIMEOUT_SECONDS)
        src = open(publish.__file__).read()
        self.assertNotIn("cmd('gh','run','watch'", src)


if __name__ == '__main__':
    unittest.main()
