"""Sharing guide transforms must never conceal changed input or reader output."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from news_mvp import guide_ui, index_policy, llms_exports, publish, site, utility_guides as guides


class GuideRenderCache(unittest.TestCase):
    def test_canonical_parse_cache_preserves_mutations_and_duplicate_refusals(self):
        markup = '<link rel="canonical" href="https://example.org/guide/">'
        links = publish._canonical_links(markup)
        links.append('caller mutation')
        self.assertEqual(publish._canonical_links(markup), ['https://example.org/guide/'])
        self.assertEqual(publish._canonical_links(markup.replace('/guide/', '/changed/')),
                         ['https://example.org/changed/'])
        self.assertEqual(publish._canonical_links(markup + markup),
                         ['https://example.org/guide/'] * 2)
        self.assertEqual(publish._canonical_links(markup + '<link rel="canonical" href="x" href="y">'),
                         ['https://example.org/guide/', ''])

    def test_signal_parse_cache_rereads_files_and_returns_independent_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'index.html'
            markup = '<meta name="robots" content="index,follow"><link rel="canonical" href="https://example.org/">'
            path.write_text(markup)
            first = index_policy.read_signals(path)
            first.robots[0] = 'caller mutation'
            self.assertEqual(index_policy.read_signals(path).robots, ['index,follow'])
            path.write_text(markup.replace('index,follow', 'noindex,nofollow'))
            self.assertTrue(index_policy.read_signals(path).excluded)
            path.write_text('<meta name="robots" content="index" content="noindex">')
            with self.assertRaisesRegex(ValueError, 'Ambiguous robots'):
                index_policy.read_signals(path)

    def test_event_projection_returns_independent_records_and_tracks_input_changes(self):
        guide = {'path': '/oppaat/synthetic/', 'event_sections': (0,),
                 'sections': (('Kaupungit', '<li><strong>Oulu: juhla</strong> 24.12.2026</li>'),)}
        events = guides.guide_events(guide)
        events[0]['town'] = 'Mutated by caller'
        self.assertEqual(guides.guide_events(guide)[0]['town'], 'Oulu')
        guide['sections'] = (('Kaupungit', '<li><strong>Turku: juhla</strong> 25.12.2026</li>'),)
        self.assertEqual(guides.guide_events(guide)[0]['town'], 'Turku')
        self.assertEqual(guides.guide_events(guide)[0]['startDate'], '2026-12-25')
        with patch.object(guides, '_TOWN_LOCATIVES', {}):
            self.assertEqual(guides.guide_events(guide), ())

    def test_export_changes_and_link_origins_do_not_reuse_stale_projections(self):
        fragment = '<p>Programme <a href="/oppaat/">Source</a></p>'
        llms_exports.html_to_markdown(fragment)
        self.assertIn('https://example.org/oppaat/',
                      llms_exports.html_to_markdown(fragment, origin='https://example.org'))
        changed = fragment.replace('Programme', 'Cancelled')
        self.assertIn('Cancelled', llms_exports.html_to_markdown(changed))
        self.assertNotIn('Programme', llms_exports.html_to_markdown(changed))
        llms_exports.html_to_plain_text(fragment)
        self.assertEqual(llms_exports.html_to_plain_text(changed), 'Cancelled Source')

    def test_changed_table_text_and_links_are_visible_after_a_warm_render(self):
        first = '<table><tr><th>Oulu</th><td><a href="https://example.org/old">12–16</a></td></tr></table>'
        guide_ui.readable_tables(first)
        changed = first.replace('/old', '/new').replace('12–16', '13–17')
        rendered = guide_ui.readable_tables(changed)
        self.assertIn('13–17', rendered)
        self.assertIn('href="https://example.org/new"', rendered)
        self.assertNotIn('12–16', rendered)
        self.assertEqual(rendered.count('role="region"'), 1)

    def test_changed_formatter_is_used_after_a_warm_render(self):
        body = '<h2>Paikkakunta</h2>'
        guide_ui.readable_tables(body)
        with patch.object(site, 'headline_html', side_effect=lambda text: text.upper()):
            self.assertIn('<h2>PAIKKAKUNTA</h2>', guide_ui.readable_tables(body))
        self.assertIn('<h2>Paikkakunta</h2>', guide_ui.readable_tables(body))

    def test_mapping_changes_do_not_reuse_stale_town_matches(self):
        self.assertEqual(guides._town_for_item('', 'Oulu: juhla'), 'Oulu')
        with patch.object(guides, '_TOWN_LOCATIVES', {'Koekylä': 'Koekylässä'}):
            self.assertIsNone(guides._town_for_item('', 'Oulu: juhla'))
            self.assertEqual(guides._town_for_item('Koekylässä', 'Juhla'), 'Koekylä')
        self.assertEqual(guides._town_for_item('', 'Oulu: juhla'), 'Oulu')

    def test_town_boundaries_prefix_and_ambiguous_titles(self):
        for title, text, expected in (
                ('', 'Kemi: juhla', 'Kemi'), ('', 'Kemijärvi – juhla', 'Kemijärvi'),
                ('Turussa', 'Konsertti', 'Turku'), ('Oulu ja Turku', 'Konsertti', None),
                ('', 'Tapahtuma Oulussa', None), ('', 'Turku ja Oulu', None),
                ('', 'HELSINKI, konsertti', 'Helsinki')):
            with self.subTest(title=title, text=text):
                self.assertEqual(guides._town_for_item(title, text), expected)
