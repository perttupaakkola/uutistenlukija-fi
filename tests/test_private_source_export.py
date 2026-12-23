"""Operational caller preimages must never enter a generated source upload."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from news_mvp import publish
import test_release_memory as fixtures


class PrivateSourceExport(unittest.TestCase):
    paths=('news_mvp/runtime.py','ops/cutover/files/private-caller.json',
           'ops/cutover/patches/private.patch','ops/cutover/manifest.json',
           'ops/evidence/local-history.json')

    def test_editable_and_released_source_list_omits_local_operations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(publish,'ROOT',root),patch.object(publish.subprocess,'check_output',return_value='\n'.join(self.paths)):
                self.assertEqual(publish.cmd('git','ls-files'),'news_mvp/runtime.py')
                (root/'.release.json').write_text(json.dumps({'source_commit':'bound-commit','tracked_files':list(self.paths)}))
                self.assertEqual(publish.cmd('git','ls-files'),'news_mvp/runtime.py')
                self.assertEqual(publish.cmd('git','rev-parse','HEAD'),'bound-commit')

    def test_api_transport_never_reads_or_uploads_private_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);site=root/'site';site.mkdir();(site/'index.html').write_bytes(b'public reader page')
            (root/'news_mvp').mkdir();(root/'news_mvp/runtime.py').write_bytes(b'public runtime source')
            (root/'ops').mkdir()
            for name in ('deploy.yml','source-validation.yml'):(root/'ops'/name).write_text('workflow: '+name)
            # Listed private files deliberately have no readable payload. Any
            # attempt to hash/read them fails before a network boundary can run.
            github=fixtures.GitHub()
            publish.set_deadline(None)
            with patch.object(publish,'ROOT',root),patch.object(publish.subprocess,'check_output',return_value='\n'.join(self.paths)), \
                    patch.object(publish,'api',new=github),patch.object(publish,'BLOB_POSTS_PER_MINUTE',10**7), \
                    contextlib.redirect_stderr(io.StringIO()):
                publish.prepare_commit_tree(site,{'files':['index.html'],'job_id':'private-export-probe'},True)
            self.assertIn(fixtures.sha(b'public runtime source'),github.uploaded)
            self.assertIn(fixtures.sha(b'public reader page'),github.uploaded)

    def test_pack_transport_receives_the_same_filtered_source_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(publish,'ROOT',root),patch.object(publish.subprocess,'check_output',return_value='\n'.join(self.paths)), \
                    patch.dict('os.environ',{'UUTIS_DELIVERY_TRANSPORT':'git-pack'}), \
                    patch('ops.delivery.prepare_pack_commit',return_value=('parent','commit')) as pack:
                self.assertEqual(publish.make_commit(root,{'job_id':'probe'}),('parent','commit'))
                self.assertEqual(pack.call_args.args[3],['news_mvp/runtime.py'])
