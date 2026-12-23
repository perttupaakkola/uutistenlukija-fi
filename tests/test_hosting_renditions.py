import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from news_mvp import hosting, responsive
from news_mvp.site import atomic_write


class HostingRenditions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        responsive.tick_budget(None)
        self.addCleanup(responsive.tick_budget, None)

    def item(self, color, *, new=False):
        from PIL import Image
        output = io.BytesIO()
        Image.new('RGB', (1600, 1000), color).save(output, 'JPEG', quality=95)
        raw = output.getvalue()
        sha = hashlib.sha256(raw).hexdigest()
        url = '/mvp-assets/' + sha + '.jpg'
        atomic_write(self.root / url[1:], raw)
        image = {'sha256': sha, 'local_path': 'media/' + sha + '.jpg',
                 'pixels': {'width': 1600, 'height': 1000}}
        return ({'_responsive_new': new}, {}, '/uutiset/test-' + sha[:12] + '/', '', '', image, url)

    def test_new_and_featured_first_three_files_archive_thumbnails_only(self):
        lead = self.item('red')
        archive = self.item('blue')
        new = self.item('green', new=True)
        queue = responsive.Renditions(self.root, atomic_write)
        with patch.object(responsive, 'MAX_NEW_FILES', 6):
            queue.prepare([lead, archive, new])
        self.assertEqual(set(queue.available[lead[5]['sha256']]), {320, 800, 1280})
        self.assertEqual(set(queue.available[new[5]['sha256']]), {320, 800, 1280})
        self.assertFalse(queue.available.get(archive[5]['sha256']))
        queue = responsive.Renditions(self.root, atomic_write)
        queue.prepare([lead, archive, new])
        self.assertEqual(set(queue.available[archive[5]['sha256']]), {320})
        candidates = queue.candidates(new[5], new[6], 'hero')
        self.assertTrue(candidates[0].endswith(' 800w'))
        self.assertEqual(candidates[-1], new[6] + ' 1600w')
        from PIL import Image
        for path in (self.root / responsive.DIRECTORY).iterdir():
            match = responsive.FILENAME.fullmatch(path.name)
            with Image.open(path) as image:
                self.assertEqual(image.size, (int(match[2]), round(1000 * int(match[2]) / 1600)))

    def test_global_inventory_ceiling_keeps_reviewed_original_fallback(self):
        item = self.item('red', new=True)
        queue = responsive.Renditions(self.root, atomic_write)
        with patch.object(responsive, 'MAX_RENDITION_FILES', 1):
            queue.prepare([item])
        self.assertEqual(queue.inventory_count, 1)
        self.assertEqual(queue.candidates(item[5], item[6], 'hero'), [])
        self.assertEqual(hashlib.sha256((self.root / item[6][1:]).read_bytes()).hexdigest(), item[5]['sha256'])

    def test_year_bound_includes_legacy_files_and_backfill(self):
        for n in range(5899):
            name = (f'mvp-assets/responsive/{n:064x}-320-{n:064x}.jpg' if n < 2634 else f'file-{n}')
            atomic_write(self.root / name, '')
        result = hosting.project_files(self.root)
        self.assertEqual(result['new_stories'], 1825)
        self.assertEqual(result['upper_bound_files'], 14898)
        self.assertTrue(result['fits_one_year'])
