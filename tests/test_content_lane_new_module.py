"""Adding/removing guide modules is structural and must take the full lane."""
from pathlib import Path
import tempfile
import unittest
from ops import release
from ops.content_lane import content_only


class NewGuideModule(unittest.TestCase):
    def test_added_and_deleted_guide_module_take_full_lane(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp)
            for args in (('init','-q'),('config','user.email','x@y.invalid'),('config','user.name','Test')):release.git(repo,*args)
            (repo/'README.md').write_text('fixture')
            release.git(repo,'add','.');release.git(repo,'commit','-qm','base')
            (repo/'news_mvp').mkdir();path=repo/'news_mvp/christmas_hours.py';path.write_text("ROWS=[dict(title='Hours',year=2026)]\n")
            release.git(repo,'add','.');release.git(repo,'commit','-qm','new module')
            self.assertFalse(content_only(repo,'HEAD^','HEAD'))
            release.git(repo,'rm','news_mvp/christmas_hours.py');release.git(repo,'commit','-qm','removed module')
            self.assertFalse(content_only(repo,'HEAD^','HEAD'))
