"""Released articles survive policy/term updates while retaining provenance.

All archive examples are synthetic captures in temporary state. Production
SQLite contents must never decide whether this regression test runs or passes.
"""
import copy
import inspect
import unittest
from unittest.mock import patch

import test_release_v2 as base
from test_amendment_release_consumer import ordinary
import test_generated_integrity
from news_mvp import official
from news_mvp.release_contract import media


class ArchiveCanAlwaysBeReRendered(unittest.TestCase):
    setUp = base.ReleaseV2.setUp
    source_fetch = base.ReleaseV2.source_fetch

    def bundles(self):
        packet, draft, _ = ordinary()
        return [(packet, draft), (self.packet, self.draft),
                test_generated_integrity.GeneratedIntegrity.generated(self)]

    def changed_policy(self):
        spec = copy.deepcopy(official.policy())
        spec['providers']['helsinki']['license'] = 'Synthetic later licence terms'
        return spec

    def test_every_released_article_re_renders_with_policy_gate_off(self):
        bundles = self.bundles()
        changed = self.changed_policy()
        with patch.object(official, 'policy', return_value=changed):
            for packet, draft in bundles:
                with self.subTest(generated=bool((draft.get('image') or {}).get('generated')),
                                  official=bool(packet.get('publication_basis'))):
                    media(packet, draft, policy_gate=False)
                    if packet.get('publication_basis'):
                        # A new release must still reject the old policy/terms.
                        with self.assertRaises(ValueError):
                            media(packet, draft)

    def test_re_rendering_still_enforces_structural_provenance(self):
        changed = self.changed_policy()
        for original, draft in self.bundles()[1:]:
            for mutation in ('publisher', 'rights', 'source'):
                packet = copy.deepcopy(original)
                if mutation == 'publisher':
                    packet['sources'][0]['publisher'] = 'Impostor Publisher'
                elif mutation == 'rights':
                    packet['supporting_documents'] = []
                else:
                    packet['sources'][0]['text'] += ' Changed after review.'
                with self.subTest(mutation=mutation), patch.object(official, 'policy', return_value=changed):
                    with self.assertRaises(ValueError):
                        media(packet, draft, policy_gate=False)


class PolicyCouplingSemantics(unittest.TestCase):
    def test_media_accepts_a_policy_gate_keyword(self):
        params = inspect.signature(media).parameters
        self.assertIn('policy_gate', params)
        self.assertTrue(params['policy_gate'].default, 'new releases must be gated by default')


if __name__ == '__main__':
    unittest.main()
