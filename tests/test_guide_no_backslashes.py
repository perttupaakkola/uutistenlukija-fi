import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from news_mvp import utility_guides as ug


class GuideNoBackslashesTest(unittest.TestCase):
    """Rendered guide HTML must not contain backslashes.

    Batch scripts inserting links into the Christmas-markets list wrote
    over-escaped quotes (href=\\\\\\"...), so 19 source links on the live
    page pointed to junk URLs (found 1 Dec 2026)."""

    def test_sections_have_no_backslashes(self):
        now = datetime(2026, 12, 1, 12, tzinfo=ZoneInfo('Europe/Helsinki'))
        for g in ug.guides(now):
            for title, fragment in g['sections']:
                self.assertNotIn('\\', fragment, f"{g['path']} / {title}")


if __name__ == '__main__':
    unittest.main()
