"""Protect panel backgrounds beyond the existing page-level colour contract."""
import re
import unittest
from pathlib import Path


class LightSurfaces(unittest.TestCase):
    def test_mobile_topic_container_is_white_between_cards(self):
        css = (Path(__file__).resolve().parents[1] / 'static/css/portal-overhaul.css').read_text()
        light = re.findall(r'(?m)^\s*\.portal-topic-strip__grid\s*\{([^}]+)\}', css)
        narrow, = [rule for rule in light if 'gap: 1px;' in rule]
        self.assertRegex(narrow, r'background:\s*#fff\s*;')

    def test_light_cards_and_tables_share_the_white_page(self):
        root = Path(__file__).resolve().parents[1] / 'static'
        for sheet, variable in (('css/style.css', '--surface-alt'),
                                ('css/portal-overhaul.css', '--portal-soft')):
            css = (root / sheet).read_text(encoding='utf-8')
            light = re.search(r':root\s*\{([^}]+)\}', css)[1]
            self.assertRegex(light, rf'{variable}:\s*#fff\s*;')
        article = (root / 'css/article.css').read_text(encoding='utf-8')
        facts = re.search(r'\.article-key-facts\s*\{([^}]+)\}', article)[1]
        self.assertRegex(facts, r'background:\s*#fff\s*;')
        portal = (root / 'css/portal-overhaul.css').read_text(encoding='utf-8')
        for rule in re.findall(r'(?m)^\.portal-newsletter\s*\{([^}]+)\}', portal):
            self.assertNotIn('gradient(', rule)

    def test_text_lead_has_no_photo_scrim_and_uses_dark_type(self):
        css = (Path(__file__).resolve().parents[1] / 'static/style.css').read_text()
        light_rules = [line for line in css.splitlines()
                       if 'lead-story--text-only' in line and ':not([data-theme="dark"])' in line]
        self.assertTrue(any('::after' in line and 'display:none' in line for line in light_rules))
        self.assertTrue(any('color:var(--portal-ink)' in line and 'text-shadow:none' in line
                            for line in light_rules))
