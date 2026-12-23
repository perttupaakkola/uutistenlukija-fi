"""Official figures must match their reviewed copy, row by row.

The 23 Dec 2026 review planted mistakes in the data: a town missing from the winter holiday
guide and a Kela payment date one day off both passed every test, because those tests compared
the page with the same wrong data.
"""
import copy
import json
import unittest

from ops import review_facts


class ReviewedFacts(unittest.TestCase):
    def setUp(self):
        self.reviewed = json.loads(review_facts.REVIEWED.read_text(encoding='utf-8'))['facts']

    def test_figures_match_the_reviewed_copy(self):
        changed = review_facts.differences(self.reviewed, review_facts.current())
        self.assertEqual(changed, [], 'Check these against the official source, then run '
                                      'ops/review_facts.py --reason "..."')

    def test_every_set_is_present_and_finland_has_308_municipalities(self):
        self.assertEqual(set(self.reviewed), {'kuntavero_2027', 'hiihtoloma_2027', 'kuun_vaiheet',
                                              'kela_2026', 'kela_2027', 'pyhapaivat'})
        self.assertTrue(all(self.reviewed.values()))
        self.assertEqual(len(self.reviewed['kuntavero_2027']), 308)

    def test_missing_and_changed_rows_are_named(self):
        now = copy.deepcopy(self.reviewed)
        del now['hiihtoloma_2027']['Kerava']
        day = next(iter(now['kela_2027']))
        now['kela_2027'][day] = ['wrong']
        changed = review_facts.differences(self.reviewed, now)
        self.assertEqual(len(changed), 2)
        self.assertTrue(any('Kerava' in line and '(missing)' in line for line in changed))
        self.assertTrue(any(day in line for line in changed))


if __name__ == '__main__':
    unittest.main()
