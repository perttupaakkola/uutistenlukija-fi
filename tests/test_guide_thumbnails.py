"""Directory cards get bounded renditions even with an exhausted news queue."""
from pathlib import Path
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from news_mvp import responsive


class GuideThumbnails(unittest.TestCase):
    def test_cold_directory_preserves_original_and_article_queue(self):
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary);assets=output/'mvp-assets';assets.mkdir()
            original=assets/'original.jpg'
            Image.new('RGB',(1536,975),'white').save(original)
            raw=original.read_bytes();sha=hashlib.sha256(raw).hexdigest()
            original.rename(assets/(sha+'.jpg'))
            image=dict(local_path='media/'+sha+'.jpg',sha256=sha,pixels=dict(width=1536,height=975))
            item=({}, {}, '/uutiset/guide/', '', '', image, '/mvp-assets/'+sha+'.jpg')
            renditions=responsive.Renditions(output,lambda p,b:(p.parent.mkdir(parents=True,exist_ok=True),p.write_bytes(b)))
            before=dict(renditions.budget)
            with patch.object(responsive,'MAX_NEW_FILES',0):
                candidates=responsive.guide_candidates([item],output,lambda p,b:(p.parent.mkdir(parents=True,exist_ok=True),p.write_bytes(b)),renditions)
            self.assertEqual(renditions.budget,before)
            self.assertEqual((assets/(sha+'.jpg')).read_bytes(),raw)
            self.assertEqual(len(candidates[item[2]]),1)
            name=candidates[item[2]][0].split()[0].lstrip('/')
            with Image.open(output/name) as resized:
                self.assertEqual(resized.size,(320,203))
            self.assertEqual(len(list((output/responsive.DIRECTORY).glob('*.jpg'))),1)
            with self.assertRaises(ValueError):
                responsive.guide_candidates([item]*3,output,lambda *a:None,renditions)
