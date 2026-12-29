"""29 Dec 2026: of an authority's own feed only the three newest items were opened per round.

The government's release on Russia admitting the missile could have waited unopened behind the next
morning's notices, as a breach did in the press wires on 24 December.
"""
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import patch

from news_mvp import official

NOW = datetime(2026, 12, 30, 6, tzinfo=timezone.utc)
MAJOR = 'https://valtioneuvosto.fi/-/tp-utva-kasitteli-venalaisen-risteilyohjuksen-tapausta-seka-kuuban-tilannetta'


def item(url, title, hours):
    return (f'<item><title>{title}</title><link>{url}</link>'
            f'<pubDate>{format_datetime(NOW - timedelta(hours=hours))}</pubDate></item>')


FEED = ('<rss><channel>' + ''.join(item(f'https://valtioneuvosto.fi/-/tiedote-{i}', f'Ministeri vieraili kohteessa {i}', i)
                                   for i in range(1, 7))
        + item(MAJOR, 'TP-UTVA käsitteli venäläisen risteilyohjuksen tapausta sekä Kuuban tilannetta', 17)
        + '</channel></rss>').encode()
CONFIG = {'discovery': {'family': 'news-reviewed-v2', 'max_candidates': 5}, 'state_dir': None}


class MajorReleaseInFeedTests(unittest.TestCase):
    def urls(self, feed, excluded=()):
        with patch.object(official, 'response', lambda url, hosts: feed):
            return [row['url'] for row in official.discover(CONFIG, now=NOW, excluded=excluded, errors=[],
                                                            provider_only='valtioneuvosto')]

    def test_a_major_release_is_opened_before_newer_notices(self):
        self.assertEqual(self.urls(FEED), [MAJOR, 'https://valtioneuvosto.fi/-/tiedote-1', 'https://valtioneuvosto.fi/-/tiedote-2'])

    def test_ordinary_releases_keep_the_order_of_the_feed(self):
        self.assertEqual(self.urls(FEED, {MAJOR}), [f'https://valtioneuvosto.fi/-/tiedote-{i}' for i in (1, 2, 3)])


if __name__ == '__main__':
    unittest.main()
