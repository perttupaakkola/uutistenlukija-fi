"""The off-by-default pack route must retain paths instead of whole-site bytes."""
import os
from pathlib import Path
import subprocess
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch
from ops import delivery,release


class PackMemory(unittest.TestCase):
    def test_local_candidate_pack_is_bounded_and_preserves_every_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir();site=root/'site';site.mkdir()
            for args in (('init','-q','-b','main'),('config','user.email','x@y.invalid'),('config','user.name','Test')):release.git(source,*args)
            (source/'runtime.py').write_text('public runtime');(source/'ops').mkdir()
            for name in ('deploy.yml','source-validation.yml','preview.yml'):(source/'ops'/name).write_text('workflow '+name)
            release.git(source,'add','.');release.git(source,'commit','-qm','fixture')
            upstream=root/'upstream.git'
            subprocess.run(['git','clone','--bare','--quiet',str(source),str(upstream)],check=True)
            parent=release.git(source,'rev-parse','HEAD');files=[]
            for i in range(24):
                name=f'image-{i}.jpg';(site/name).write_bytes(i.to_bytes(4,'big')+b'\xff\x00'*(512*1024));files.append(name)
            receipt={'files':files,'source_commit':parent}
            with patch.dict(os.environ,{'UUTIS_DELIVERY_TRANSPORT':'git-pack'}),patch('cutover.check_release.check'):
                tracemalloc.start()
                try:
                    commit=delivery.prepare_pack_commit(site,receipt,source,['runtime.py','ops/cutover/private.json'],repo_url=str(upstream),cache=root/'cache')
                    peak=tracemalloc.get_traced_memory()[1]
                finally:tracemalloc.stop()
            self.assertLess(peak,8*1024**2)
            self.assertEqual(release.git(upstream,'rev-parse','main'),parent)
            paths=release.git(upstream,'ls-tree','-r','--name-only',commit).splitlines()
            self.assertTrue({'public/'+name for name in files}<=set(paths))
            self.assertIn('runtime.py',paths);self.assertNotIn('ops/cutover/private.json',paths)
