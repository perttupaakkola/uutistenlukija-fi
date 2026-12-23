"""One render must not rewrite originals for every related-story placement."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_article_category as fixtures
from news_mvp import site
from news_mvp.release_contract import check_related_thumbnails


class ImageMaterialization(unittest.TestCase):
    def fixture(self):
        case=fixtures.ArticleAndCategoryRendering('test_article_preserves_content_metadata_and_related_and_source_list')
        case.setUp();self.addCleanup(case.doCleanups)
        return case

    def test_related_cards_reuse_this_renders_validated_originals(self):
        case=self.fixture()
        writes=[];write=site.atomic_write
        def counted(path,data):
            if path.name==case.draft['image']['sha256']+'.jpg':writes.append(path)
            return write(path,data)
        with patch.object(site,'atomic_write',new=counted):
            jobs,output,_=case.render([('Kulttuuri','a'),('Kulttuuri','b'),('Kulttuuri','c')])
        self.assertEqual(len(writes),len(jobs),'each original is materialized once per article, regardless of related placements')
        for job in jobs:
            text=case.article_text(output,job)
            check_related_thumbnails(text,lambda href:(output/href.lstrip('/')/'index.html').read_text())

    def test_a_later_render_still_refuses_mutated_source_bytes(self):
        case=self.fixture()
        case.render([('Kulttuuri','a'),('Kulttuuri','b')])
        (case.case.state/case.draft['image']['local_path']).write_bytes(b'changed source')
        with self.assertRaisesRegex(ValueError,'Local image does not match reviewed rights record'):
            case.render([('Kulttuuri','a'),('Kulttuuri','b')])


class BoundedDownsampling(unittest.TestCase):
    def test_fast_downsample_preserves_full_frame_ratio_and_quality(self):
        import io
        from PIL import Image,ImageChops,ImageStat
        from news_mvp.responsive import _renditions
        image=Image.new('RGB',(1536,1024))
        pixels=image.load()
        for y in range(image.height):
            for x in range(image.width):
                pixels[x,y]=(x%256,y%256,(x+y)%256)
        raw=io.BytesIO();image.save(raw,format='JPEG',quality=95)
        parts=_renditions(raw.getvalue(),image.size,(160,320,640,1536))
        self.assertEqual(set(parts),{160,320,640})
        with Image.open(io.BytesIO(raw.getvalue())) as original:
            for width,data in parts.items():
                height=round(original.height*width/original.width)
                with Image.open(io.BytesIO(data)) as scaled:
                    self.assertEqual(scaled.size,(width,height))
                    reference=original.resize((width,height),Image.Resampling.LANCZOS)
                    encoded=io.BytesIO();reference.save(encoded,format='JPEG',quality=84,optimize=True)
                    with Image.open(io.BytesIO(encoded.getvalue())) as baseline:
                        # Integer reduction is visually close to the previous
                        # full-resolution filter; no crop/upscale/substitution.
                        self.assertLess(max(ImageStat.Stat(ImageChops.difference(scaled,baseline)).mean),2.0)
