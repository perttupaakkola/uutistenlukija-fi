"""Protect panel backgrounds beyond the existing page-level colour contract."""
import re
import unittest
from pathlib import Path


from test_white_background import strip_dark_media


LEGACY_OFF_WHITE_HEXES = (
    '#f5f4f0',
    '#f8f4f4',
    '#f1eee8',
    '#fdf6e3',
    '#fffbf0',
    '#f8f9fa',
    '#f8fafc',
    '#f5f5f5',
    '#f8f8f8',
    '#eef1f5',
)


def _light_rules(css: str):
    cleaned = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    cleaned = strip_dark_media(cleaned)
    for selector, body in re.findall(r'([^{}@;]+)\{([^{}]*)\}', cleaned):
        sel = ' '.join(selector.split())
        if 'dark' in sel.lower() or ':not([data-theme="light"])' in sel.lower():
            continue
        yield sel, body


class LightSurfaces(unittest.TestCase):
    def test_mobile_topic_container_is_white_between_cards(self):
        css = (Path(__file__).resolve().parents[1] / 'static/css/portal-overhaul.css').read_text()
        light = re.findall(r'(?m)^\s*\.portal-topic-strip__grid\s*\{([^}]+)\}', css)
        narrow, = [rule for rule in light if 'gap: 1px;' in rule]
        self.assertRegex(narrow, r'background:\s*#fff\s*;')

    def test_light_cards_and_tables_share_the_white_page(self):
        root = Path(__file__).resolve().parents[1] / 'static'
        for sheet, variable in (('css/style.css', '--surface-alt'),
                                ('css/style.css', '--card-bg'),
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

    def test_no_legacy_beige_cream_or_grey_hexes_in_light_surfaces(self):
        root = Path(__file__).resolve().parents[1] / 'static'
        sheets = [p for p in sorted(root.rglob('*.css')) if p.name != 'style-readability.css']
        self.assertTrue(sheets)
        offenders = []
        for sheet in sheets:
            css = sheet.read_text(encoding='utf-8')
            for sel, body in _light_rules(css):
                for decl in body.split(';'):
                    if ':' not in decl:
                        continue
                    prop, val = decl.split(':', 1)
                    if prop.strip().lower() not in ('background', 'background-color'):
                        continue
                    low = val.lower()
                    for banned in LEGACY_OFF_WHITE_HEXES:
                        if banned in low:
                            offenders.append(f'{sheet.relative_to(root)} {sel} -> {prop.strip()}: {val.strip()}')
        self.assertEqual(offenders, [], 'Light-mode surfaces must stay plain white (#fff)')

    def test_light_mode_boxes_and_panels_avoid_tinted_mixes_and_gradients(self):
        root = Path(__file__).resolve().parents[1] / 'static'
        checked_selectors = {
            'css/article.css': (
                '.author-box',
                '.newsletter-cta',
                '.sponsor-badge',
                '.sponsor-footer',
                '.source-attribution',
                '.journalist-note',
                '.article-summary-bullets',
            ),
            'css/style.css': (
                '.lead-article',
                'blockquote',
                '.support-box',
                '.pub-frequency-bar',
                '.more-from-category__link',
                '.quick-briefing__inner',
                '.holiday-hours-capture__panel',
                '.advertiser-cta__inner',
                '.newsletter-signup__inner',
                '.journalist-note',
                '.source-article-link',
                '.article-end-note',
                '.article-outro-topic-prompt',
            ),
            'css/homepage-polish.css': (
                '.home-rail',
                '.briefing-section',
                '.other-topics',
            ),
            'style.css': (
                '.related-story__thumb',
                '.article-status',
                '.image-unavailable',
            ),
        }
        allowed_values = {
            '#fff',
            '#ffffff',
            'white',
            'var(--bg)',
            'var(--card-bg)',
            'var(--card-bg, #fff)',
            'var(--surface-alt)',
            'var(--surface-alt, #fff)',
            'var(--portal-soft,#fff)',
            'var(--portal-soft, #fff)',
        }
        for rel, targets in checked_selectors.items():
            rules = list(_light_rules((root / rel).read_text(encoding='utf-8')))
            for target in targets:
                with self.subTest(sheet=rel, selector=target):
                    bgs = []
                    for sel, body in rules:
                        if target in [part.strip() for part in sel.split(',')]:
                            for decl in body.split(';'):
                                if ':' not in decl:
                                    continue
                                prop, val = decl.split(':', 1)
                                if prop.strip().lower() in ('background', 'background-color'):
                                    bgs.append(' '.join(val.split()).lower())
                    self.assertTrue(bgs, f'No light background declaration found for {target} in {rel}')
                    for bg in bgs:
                        self.assertIn(bg, allowed_values, f'{rel} {target} has non-white light surface: {bg}')

    def test_text_lead_has_no_photo_scrim_and_uses_dark_type(self):
        css = (Path(__file__).resolve().parents[1] / 'static/style.css').read_text()
        light_rules = [line for line in css.splitlines()
                       if 'lead-story--text-only' in line and ':not([data-theme="dark"])' in line]
        self.assertTrue(any('::after' in line and 'display:none' in line for line in light_rules))
        self.assertTrue(any('color:var(--portal-ink)' in line and 'text-shadow:none' in line
                            for line in light_rules))
