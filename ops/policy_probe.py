"""Run candidate authorization under rehearsal's write/network/model boundary."""
import json
from pathlib import Path
import sys

from rehearsal_worker import install_guards

candidate, config, policy, scratch = map(Path, sys.argv[1:])
install_guards(scratch, 64 * 1024**2)
sys.path.insert(0, str(candidate))
from news_mvp.authorization import authorize, proposed_policy_v2
cfg = json.loads(config.read_text())
cfg['policy_file'] = str(policy)
old = json.loads(policy.read_text())
try:
    authorize(cfg)
    result = {'ok': True}
except ValueError as error:
    expected = proposed_policy_v2()
    expected.update(enabled=True, approved_by='Hermes', review_ref=old.get('review_ref'))
    different = sorted(k for k in set(expected) | set(old) if expected.get(k) != old.get(k))
    result = {'ok': False, 'error': str(error), 'diff': different,
              'expected': {k: expected.get(k) for k in different}}
print(json.dumps(result))
