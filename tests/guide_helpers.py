"""Render guide fixtures at their evidence clock, independent of the run date."""
from datetime import datetime
from unittest.mock import patch

from news_mvp import site


def render_at(store, output, when, **kwargs):
    with patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
        clock.now.return_value = when
        return site.render_site(store, output, **kwargs)
