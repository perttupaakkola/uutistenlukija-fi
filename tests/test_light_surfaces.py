"""Protect real panel backgrounds as well as the immutable page-level contract."""
import re
import unittest
from pathlib import Path
from news_mvp import styles
from style_support import css as stylesheet_css
from test_white_background import strip_dark_media

LEGACY_OFF_WHITE_HEXES = ('#f5f4f0','#f8f4f4','#f1eee8','#fdf6e3','#fffbf0',
                          '#f8f9fa','#f8fafc','#f5f5f5','#f8f8f8','#eef1f5')


def _light_rules(css):
    for rule in styles.rules(strip_dark_media(css)):
        if 'dark' not in rule.selector.lower() and not rule.selector.startswith(('@keyframes','@-webkit-keyframes')):
            yield rule.selector,dict(styles.declarations(rule.body))


def backgrounds(selector):
    return [re.sub(r'\s*!important','',value).strip()
            for group,decls in _light_rules(stylesheet_css())
            if selector in styles.split(group)
            for prop,value in decls.items() if prop in ('background','background-color')]


class LightSurfaces(unittest.TestCase):
    def test_mobile_topic_container_is_white_between_cards(self):
        rules=list(styles.rules(stylesheet_css()))
        states=[r.context for r in rules if '.portal-topic-strip__grid' in styles.split(r.selector)
                and dict(styles.declarations(r.body)).get('gap')=='1px']
        self.assertTrue(states)
        for state in states:
            declarations={p:v for r in rules if r.context in ((),state)
                          and '.portal-topic-strip__grid' in styles.split(r.selector)
                          for p,v in styles.declarations(r.body)}
            self.assertEqual(declarations['background'],'#fff')

    def test_light_cards_and_tables_share_the_white_page(self):
        root={p:v for r in styles.rules(stylesheet_css()) if r.selector==':root' and not r.context
              for p,v in styles.declarations(r.body)}
        for name in ('--bg','--portal-bg','--surface-alt','--card-bg','--portal-soft'):
            self.assertEqual(root[name],'#fff',name)
        self.assertIn('#fff',backgrounds('.article-key-facts'))

    def test_no_legacy_beige_cream_or_grey_hexes_in_light_surfaces(self):
        offenders=[]
        # Expand fixed palette tokens so tokenization cannot conceal a grey box.
        for selector,decls in _light_rules(stylesheet_css()):
            for prop,value in decls.items():
                if prop in ('background','background-color'):
                    for banned in LEGACY_OFF_WHITE_HEXES:
                        if banned in value.lower():offenders.append((selector,prop,value))
        self.assertEqual(offenders,[])

    def test_light_mode_boxes_and_panels_avoid_tinted_mixes_and_gradients(self):
        # These are rendered components. Retired author/sponsor/newsletter boxes
        # were removed only with the selector audit, not exempted from white paint.
        targets=('.article-key-facts','.related-story__thumb','.article-status','.image-unavailable',
                 '.oma-kunta-picker','.oma-kunta-card','.oma-kunta-panel','.tanaan-card',
                 '.tanaan-tools','.tanaan-oma-kunta','.seuraa-card',
                 '.portal-news-section .portal-row-card')
        allowed={'#fff','#ffffff','white','var(--bg)','var(--card-bg)','var(--card-bg, #fff)',
                 'var(--surface-alt)','var(--surface-alt, #fff)','var(--portal-soft,#fff)',
                 'var(--portal-soft, #fff)','var(--portal-bg)','var(--portal-bg,#fff)',
                 'var(--portal-bg, #fff)'}
        for selector in targets:
            with self.subTest(selector=selector):
                values=backgrounds(selector)
                self.assertTrue(values,selector)
                for value in values:self.assertIn(value,allowed,selector+' '+value)

    def test_text_lead_has_no_photo_scrim_and_uses_dark_type(self):
        css=stylesheet_css()
        light=[line for line in css.splitlines() if 'lead-story--text-only' in line and ':not([data-theme="dark"])' in line]
        self.assertTrue(any('::after' in line and 'display:none' in line for line in light))
        self.assertTrue(any('color:var(--portal-ink)' in line and 'text-shadow:none' in line for line in light))
