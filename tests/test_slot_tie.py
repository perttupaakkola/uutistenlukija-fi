"""30 Dec 2026, 13:07 UTC: Kuopio's notice of a breach that closed its map service and "missing man found"
both scored 5. The feed order gave the round to the second, which the writer must decline.
The three real releases of that week.
"""
import json
import unittest
from datetime import timedelta
from pathlib import Path

from news_mvp import consequence, selection
from news_mvp.editorial import timestamp

ROWS = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources' / 'slot_tie_20261230.json').read_text())


def decide(packet):
    return consequence.assess(packet, timestamp(packet['sources'][0]['published_at']) + timedelta(hours=20))


def row(name, packet, **changes):
    return (consequence.Decision(**dict(vars(decide(packet)), **changes)), packet, name, name)


class SlotTieTests(unittest.TestCase):
    def test_a_finished_search_for_a_private_person_is_not_picked(self):
        for name in ('found_alive', 'found_dead'):
            source = ROWS[name]['sources'][0]
            self.assertEqual(consequence.police_event(source['title'], source['text']), '', name)
            self.assertFalse(decide(ROWS[name]).eligible, name)
            self.assertEqual(consequence.preview({'url': source['url'], 'provider': 'poliisi-lappi',
                                                  '_headline': source['title']}), 0)

    def test_a_killing_in_the_headline_still_counts(self):
        self.assertEqual(consequence.police_event('Kadonneen miehen katoaminen selvisi: löytynyt, poliisi tutkii henkirikosta'), 'grave')
        self.assertEqual(consequence.police_event('Kadonnut löytyi, poliisi tutkii tapon yritystä'), 'grave')

    def test_equal_scores_go_to_the_more_urgent_story_in_either_order(self):
        breach = row('breach', ROWS['breach'])
        self.assertEqual((breach[0].total, breach[0].pressure[0]), (5, 2))
        # What the old rule made of the finished search.
        found = row('found', ROWS['found_alive'], audience=(2, ''), pressure=(1, ''), addition=(2, ''),
                    action=(0, ''), consequence='x', rejection='')
        self.assertEqual(found[0].total, 5)
        for order in ([found, breach], [breach, found]):
            self.assertEqual([r[2] for r in selection.rank(order)], ['breach', 'found'])

    def test_a_higher_score_still_wins_and_equal_urgency_keeps_the_feed_order(self):
        breach = row('breach', ROWS['breach'])
        better = row('better', ROWS['found_alive'], audience=(2, ''), pressure=(1, ''), addition=(2, ''),
                     action=(1, ''), consequence='x', rejection='')
        self.assertEqual(selection.rank([breach, better])[0][2], 'better')
        twin = (breach[0], breach[1], 'twin', 'twin')
        self.assertEqual([r[2] for r in selection.rank([twin, breach])], ['twin', 'breach'])


if __name__ == '__main__':
    unittest.main()
