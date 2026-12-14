"""Offline baseline contract. Exercise discovery output including repeated methods."""
import unittest
from ops import check_regression as gate


def fixture():
    lines = []
    for (outcome, name), case in gate.reference()[1].items():
        selector, _, params = name.partition(' ')
        lines.append(f'{outcome}: {selector.split(".")[-1]} ({selector})' + (f' {params}' if params else ''))
        lines.extend(['-' * 70, 'Traceback (most recent call last):', '    ' + case.get('assertion', ''),
                      case['symptom'], '', '=' * 70])
    return '\n'.join(lines + ['Ran 1314 tests in 152.500s', '', 'FAILED (failures=15, errors=14)'])


class OperationsRegression(unittest.TestCase):
    def test_exact_cases_order_independent_of_module_and_test_count_floor(self):
        log = fixture()
        self.assertEqual(1314, gate.check(log))
        self.assertEqual(1340, gate.check(log.replace('1314', '1340'), minimum=1340))
        for _, name in gate.reference()[1]:
            self.assertIn('-k ' + name.split()[0], gate.reproduce(name))
        self.assertEqual(14, log.count('ERROR:'))
        self.assertEqual(15, log.count('FAIL:'))

    def test_substitution_duplicate_missing_or_changed_outcome_rejected(self):
        log = fixture()
        for bad in [log.replace("mutation='session'", "mutation='foreign'"),
                    log.replace('status=None', 'status=0'), log.replace('ERROR:', 'FAIL:', 1),
                    log.replace('prompt source pin mismatch', 'different fault', 1),
                    log.replace('test_amendment_bundle.', 'test_other.'),
                    log.replace('0 != 1', '1 != 2'), log.replace('TYRES_SECTION', 'OTHER')]:
            with self.assertRaises(ValueError):
                gate.check(bad)

    def test_partial_concatenated_skipped_and_new_run_size(self):
        log = fixture()
        for bad in [log + '\n' + log, log.split('FAILED')[0], log.replace('1314', '1313'),
                    log.replace('errors=14', 'errors=14, skipped=1'),
                    log[log.index('ERROR:', 10):]]:
            with self.assertRaises(ValueError):
                gate.check(bad)
        with self.assertRaises(ValueError):
            gate.check(log, minimum=1315)
