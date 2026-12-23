import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ops import delivery
from news_mvp import junavahti_release


class Delivery(unittest.TestCase):
    def test_alternative_transports_are_disabled_before_any_external_operation(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(delivery.subprocess,'run') as command:
            with self.assertRaisesRegex(RuntimeError,'switch is off'):
                delivery.prepare_pack_commit(None,None,None,[],repo_url='unused',cache='unused')
            with self.assertRaisesRegex(RuntimeError,'switch is off'):
                delivery.direct_upload(None,None)
            command.assert_not_called()

    def test_direct_upload_requires_new_server_token(self):
        with patch.dict(os.environ,{'UUTIS_DELIVERY_TRANSPORT':'direct'},clear=True):
            with self.assertRaisesRegex(RuntimeError,'not provisioned'):
                delivery.direct_upload(None,None)

    def test_pack_dry_run_counts_only_changed_files_and_preserves_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            site=Path(tmp)
            (site/'index.html').write_text('new shell '*5000)
            (site/'image.jpg').write_bytes(b'unchanged')
            before=delivery.manifest(site)
            (site/'index.html').write_text('changed shell '*5000)
            source=delivery.manifest(site)
            result=delivery.measure(site,before)
            self.assertEqual(result['changed_files'],1)
            self.assertEqual(result['raw_bytes'],(site/'index.html').stat().st_size)
            self.assertLess(result['pack_bytes'],result['raw_bytes'])
            self.assertIsNone(result['upload_minutes'])
            self.assertEqual(delivery.manifest(site),source)

    def test_rollback_refresh_requests_do_not_reuse_an_old_deployment(self):
        old=junavahti_release.refresh_id('a'*40,'b'*64,None)
        first=junavahti_release.refresh_id('a'*40,'b'*64,None,request='c'*64)
        second=junavahti_release.refresh_id('a'*40,'b'*64,None,request='d'*64)
        self.assertNotEqual(old,first)
        self.assertNotEqual(first,second)
        self.assertEqual(first,junavahti_release.refresh_id('a'*40,'b'*64,None,request='c'*64))
        with self.assertRaisesRegex(ValueError,'Invalid refresh request'):
            junavahti_release.refresh_id('a'*40,'b'*64,None,request='main')


if __name__=='__main__':
    unittest.main()
