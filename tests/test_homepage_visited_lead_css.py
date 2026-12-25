"""Keep the existing desktop photo-lead visited state in its owning component."""
import re
import unittest
from news_mvp import styles
from style_support import css as stylesheet_css


class VisitedPhotoLeadCSS(unittest.TestCase):
    def test_scoped_to_desktop_photo_lead(self):
        rules=[r for r in styles.rules(stylesheet_css('cards')) if ':visited' in r.selector]
        self.assertEqual(len(rules),1)
        self.assertEqual(rules[0].selector,'.portal-front-grid:not(.portal-front-grid--image-free-lead) .portal-lead__body a:visited')
        self.assertEqual(tuple(re.sub(r'\s+','',c) for c in rules[0].context),('@media(min-width:901px)',))
        self.assertEqual(dict(styles.declarations(rules[0].body)),{'color':'inherit'})

    def test_no_global_visited_override_in_card_components(self):
        rules=list(styles.rules(stylesheet_css('cards')))
        self.assertFalse(any(r.selector=='a:visited' for r in rules))
        # The unchanged base link rule predates the photo-lead fix.
        base=[r for r in styles.rules(stylesheet_css('base')) if r.selector=='a:visited']
        self.assertEqual(len(base),1)
        self.assertEqual(dict(styles.declarations(base[0].body)),{'color':'color-mix(in srgb, var(--accent) 70%, var(--text) 30%)'})

    def test_original_anchor_and_live_compound_rules_preserved(self):
        rules=list(styles.rules(stylesheet_css()))
        for selector,prop,value in (('[id]','scroll-margin-top','5rem'),('.sources li','scroll-margin-top','6rem'),
                                    ('.lead','overflow-wrap','break-word'),('.lead','hyphens','auto'),
                                    ('.single-article .content','overflow-wrap','break-word'),
                                    ('.single-article .content','hyphens','auto')):
            self.assertTrue(any(selector in styles.split(r.selector) and dict(styles.declarations(r.body)).get(prop)==value for r in rules if not r.selector.startswith('@keyframes')),(selector,prop))
