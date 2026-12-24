"""Run the reader check's rendered rule tests in every release.

They used to run only by hand, and one of them crashed unnoticed from 23 to 24 December 2026.
The hook tests that compare two sites need two servers, which the suite does not allow; run them with
`-m unittest ops.reader_browser_fixtures`."""
from contextlib import contextmanager
from unittest.mock import patch
from ops import reader_browser_fixtures as fixtures, reader_check as reader
from ops.browser_check import browser


@contextmanager
def suite_chromium(binary=None):
    """The suite's own bounded, offline browser."""
    with reader.browser_slot(), browser(binary) as cdp:
        # Every fixture rewrites the same address.
        cdp.call('Network.setCacheDisabled', {'cacheDisabled': True})
        yield cdp


_patch = patch.object(reader, 'chromium', suite_chromium)


def setUpModule():
    _patch.start()


def tearDownModule():
    _patch.stop()


# Subclasses, so that this module's setup applies to them.
class RenderedRules(fixtures.RenderedFixtures):
    pass


class RevisedRules(fixtures.RevisedRenderedRules):
    pass
