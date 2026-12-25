"""Offline responsive-image and CSS checks. No publisher, browser or provider calls."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from cutover.check_release import check
from news_mvp import imagery, responsive, site
from news_mvp.editorial import digest
from news_mvp.publish import bundle_receipt
from news_mvp.release_contract import check_article, media
from image_helpers import approved_pixel_review, editorial_images, scan
import test_generated_integrity as generated
import test_stock_release_contract as stock


def sha(data):
    return hashlib.sha256(data).hexdigest()


def synthetic_jpeg(seed):
    # Deterministic gradients with both fine detail and smooth regions.
    raster = Image.frombytes("RGB", (192, 128), random.Random(seed).randbytes(192 * 128 * 3))
    buffer = io.BytesIO()
    raster.resize((1536, 1024), Image.Resampling.BICUBIC).save(
        buffer, format="JPEG", quality=88, optimize=True)
    return buffer.getvalue()


def hashes(root):
    return {path.relative_to(root).as_posix(): sha(path.read_bytes())
            for path in root.rglob("*") if path.is_file()}


class MobileDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = generated.GeneratedIntegrity("test_generated_binding_keeps_text_provenance_and_not_applicable_marker")
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        cls.root = case.root / "public"
        cls.state = case.state
        cls.jobs = []
        for index in range(3):
            packet, draft = case.generated()
            if index < 2:
                raw = synthetic_jpeg(index)
                key = sha(raw)
                image = {**draft["image"], "sha256": key, "local_path": f"media/{key}.jpg",
                         "url": f"https://uutistenlukija.fi/media/{key}.jpg",
                         "pixels": imagery.verify(raw), "license": "AI-generated image",
                         "pixel_review": approved_pixel_review(raw, draft, generated=True)}
                (cls.state / image["local_path"]).write_bytes(raw)
            else:
                image = stock.StockReleaseContract().unsplash_image()
                proof = image["stock_provenance"]
                proof["image_url"] = image["url"] = imagery._hotlink(
                    "https://images.unsplash.com/photo-stock-123?ixid=stock")
                image["stock_provenance_sha256"] = digest(proof)
                image["pixels"].update(width=1536, height=1024)
            packet["image"] = draft["image"] = image
            review = dict(approved=True, draft_sha256=digest(draft), reasons=["Test"])
            cls.jobs.append(dict(id=sha(str(index).encode()), created_at=case.now.isoformat(),
                                 packet=json.dumps(packet), draft=json.dumps(draft), review=json.dumps(review)))
        store = Mock()
        store.articles.return_value = deepcopy(cls.jobs)
        site.render_site(store, cls.root, cls.state, public=True)
        cls.home = (cls.root / "index.html").read_text()
        cls.files = hashes(cls.root)
        cls.images = editorial_images(scan(cls.home))
        cls.packet, cls.draft = (json.loads(cls.jobs[0][field]) for field in ("packet", "draft"))
        cls.receipt = bundle_receipt(cls.jobs[0], media(cls.packet, cls.draft), cls.files, "a" * 40)

    def test_exact_candidates_hero_dimensions_hotlink_and_credits(self):
        lead, thumb, photo = self.images
        self.assertNotIn("loading", lead)
        self.assertEqual(lead["fetchpriority"], "high")
        self.assertEqual(lead["style"], "aspect-ratio:1536/1024")
        self.assertIn("100vw - 24px", lead["sizes"])
        self.assertIn("86px", thumb["sizes"])
        self.assertEqual(thumb["loading"], photo["loading"])
        self.assertEqual(thumb["loading"], "lazy")
        self.assertIn("srcset", photo)
        self.assertIn("sizes", photo)
        # Reserve the original footer height even before it scrolls into view.
        self.assertEqual(scan(self.home).imgs[-1]["loading"], "lazy")
        for job, attrs in zip(self.jobs, self.images):
            packet, draft = (json.loads(job[field]) for field in ("packet", "draft"))
            image = draft["image"]
            article = (self.root / site.article_path(job) / "index.html").read_text()
            check_article(article, packet, draft)
            self.assertIn("srcset=", article)
            self.assertEqual(attrs["alt"], image["alt"])
            self.assertEqual((attrs["width"], attrs["height"]), ("1536", "1024"))
            self.assertEqual(editorial_images(scan(article))[0]["src"], attrs["src"])
            self.assertEqual(article.count('fetchpriority="high"'), 1)
            self.assertIn(site.source_list_html(packet["sources"]), article)
            if image.get("hotlink"):
                self.assertEqual(attrs["src"], image["url"])
                self.assertIn(site.image_rights_html(image), article)
                continue
            original = (self.state / image["local_path"]).read_bytes()
            self.assertEqual((self.root / attrs["src"][1:]).read_bytes(), original)
            self.assertEqual(sha(original), image["sha256"])
            self.assertIn('AI-kuvitus</a></figcaption>', article)
            widths = []
            for part in attrs["srcset"].split(", "):
                url, label = part.split()
                widths.append(int(label[:-1]))
                if url == attrs["src"]:
                    continue
                path = self.root / url[1:]
                self.assertEqual(path.name, f'{image["sha256"]}-{widths[-1]}-{sha(path.read_bytes())}.jpg')
                self.assertLess(path.stat().st_size, len(original))
                with Image.open(path) as output:
                    self.assertEqual(output.size, (widths[-1], round(widths[-1] * 2 / 3)))
                    output.verify()
            self.assertEqual(widths, [800, 1280, 1536] if attrs is lead else [320])
        self.assertIn('property="og:image" content="https://uutistenlukija.fi' + lead["src"] + '"', self.home)
        self.assertEqual(len(list((self.root / responsive.DIRECTORY).glob("*.jpg"))), 6)

    def test_release_checker_without_pillow_and_rehashed_mutations(self):
        with patch.dict(sys.modules, {"PIL": None}):
            self.assertEqual(check(self.root, self.receipt), len(self.files))
        # A legacy original without independent review may still be served at
        # its original URL, but it cannot authorize these extra renditions.
        legacy = deepcopy(self.receipt)
        for field in ("packet", "draft"):
            del legacy[field]["image"]["pixel_review"]
            legacy[field + "_sha256"] = digest(legacy[field])
        legacy["review"]["draft_sha256"] = legacy["draft_sha256"]
        with self.assertRaisesRegex(ValueError, "not eligible"):
            check(self.root, legacy)
        lead, thumb, _ = self.images
        for old, new in ((" 800w", " 801w"), (" 800w", " 800w, https://unexpected.invalid/p 900w"),
                         (lead["sizes"], "1px"), ('srcset="', 'srcset="x" srcset="'),
                         (lead["srcset"], thumb["srcset"]),
                         ("/" + site.article_path(self.jobs[0]), "/" + site.article_path(self.jobs[1])),
                         ("<header ", '<picture><source srcset="/other.jpg"></picture><header ')):
            with self.subTest(old=old):
                changed = self.home.replace(old, new)
                self.assertNotEqual(changed, self.home)
                try:
                    (self.root / "index.html").write_text(changed)
                    files = {**self.files, "index.html": sha(changed.encode())}
                    with self.assertRaises(ValueError):
                        check(self.root, {**self.receipt, "files": files})
                finally:
                    (self.root / "index.html").write_text(self.home)
        name = lead["srcset"].split()[0].lstrip("/")
        path = self.root / name
        before = path.read_bytes()
        try:
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Release bytes changed"):
                check(self.root, self.receipt)
            with self.assertRaisesRegex(ValueError, "candidate"):
                check(self.root, {**self.receipt, "files": {**self.files, name: sha(b"changed")}})
        finally:
            path.write_bytes(before)

    def test_preview_legacy_and_third_party_pixels_are_never_resized(self):
        with tempfile.TemporaryDirectory() as work, patch.object(responsive, "_renditions") as resize:
            root = Path(work)
            store = Mock()
            store.articles.return_value = deepcopy(self.jobs)
            site.render_site(store, root, self.state, public=False)
            home = (root / "index.html").read_text()
            self.assertIn("noindex,nofollow", home)
            self.assertNotIn("mvp-assets", home)
            self.assertNotIn("srcset=", home)
            self.assertFalse((root / "assets/css/portal.bundle.css").exists())
            original = self.draft["image"]
            for change in ({"generated": False}, {"pixel_review": None}, {"pixels": None},
                           {"stock_provenance": {}}, {"license": "unknown"}, {"hotlink": True},
                           {"pixel_review": {**original["pixel_review"], "image_sha256": "0"*64}}):
                item = (None, None, "/story/", None, None, {**original, **change}, self.images[0]["src"])
                self.assertEqual(responsive.home_candidates([item], root, site.atomic_write), {})
            resize.assert_not_called()

    def test_no_upscale_no_unverified_original_and_no_stale_renditions(self):
        raw = (self.state / self.draft["image"]["local_path"]).read_bytes()
        self.assertEqual(responsive._renditions(raw, (1536, 1024), (1536, 2048)), {})
        self.assertEqual(responsive._renditions(raw, (1500, 1024), (800,)), {})
        self.assertEqual(responsive._renditions(b"invalid", (1536, 1024), (800,)), {})
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            original = root / self.images[0]["src"][1:]
            item = (None, None, "/story/", None, None, self.draft["image"], self.images[0]["src"])
            site.atomic_write(original, b"wrong")
            with self.assertRaisesRegex(ValueError, "original"):
                responsive.home_candidates([item], root, site.atomic_write)
            site.atomic_write(original, raw)
            built = responsive.home_candidates([item], root, site.atomic_write)
            self.assertEqual(built["/story/"], self.images[0]["srcset"].split(", "))
            responsive.home_candidates([], root, site.atomic_write)
            self.assertEqual(list((root / responsive.DIRECTORY).iterdir()), [])
            self.assertEqual(original.read_bytes(), raw)
            (root / responsive.DIRECTORY).rmdir()
            (root / responsive.DIRECTORY).symlink_to(self.state / "media", target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "linked responsive"):
                responsive.home_candidates([item], root, site.atomic_write)
            self.assertEqual((self.state / self.draft["image"]["local_path"]).read_bytes(), raw)

    def test_bundle_invalidation_and_incompatible_sources_refuse(self):
        market=(self.root/"oppaat/joulumarkkinat-2026/index.html").read_text()
        for markup in (self.home,market,(self.root/site.article_path(self.jobs[0])/"index.html").read_text()):
            links=re.findall(r'<link rel="stylesheet" href="([^"]+)">',markup)
            self.assertNotRegex(markup,r'<style(?:\s|>)',"Public CSS belongs in the single built stylesheet")
            self.assertEqual(len(links),1)
            path=links[0][1:]
            self.assertEqual(self.files[path][:12],path.split('/versioned/')[1].split('/')[0])
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            parts=[]
            for i,name in enumerate(site.THEME_SHEETS):
                value=f'.sheet-{i}{{order:{i}}}'
                site.atomic_write(root/name,value);parts.append(value)
            expected=('\n'.join(parts)+'\n').encode()
            self.assertEqual(site.theme_bundle(root),expected)
            last=root/site.THEME_SHEETS[-1]
            last.write_bytes(b'body { background: url(images/logo.png) }')
            self.assertNotEqual(site.theme_bundle(root),expected)
            self.assertIn(b'url(images/logo.png)',site.theme_bundle(root))
            for directive in (b'@import',b'@CHARSET',b'@namespace',b'\xef\xbb\xbfbody{color:red}'):
                last.write_bytes(directive)
                with self.assertRaises(ValueError):site.theme_bundle(root)

    @unittest.skipUnless(shutil.which("node"), "Node required for the offline image error test")
    def test_failed_alternate_retries_original_once_even_before_script_load(self):
        script = """
        const assert = require("node:assert/strict");
        const vm = require("node:vm");
        const src = require("node:fs").readFileSync("static/portal.js", "utf8");
        for (const complete of [true, false]) {
          const attrs = { src: "/original.jpg", srcset: "/small.jpg 320w", sizes: "86px" };
          const image = { complete, naturalWidth: 0, dataset: {}, hidden: false,
            addEventListener(type, cb) { this.error = cb; }, closest() { return null; },
            hasAttribute(key) { return key in attrs; }, removeAttribute(key) { delete attrs[key]; } };
          const document = { addEventListener() {}, documentElement: {style: {}, setAttribute() {}}, getElementById() {},
            querySelectorAll(sel) { return sel.startsWith("img") ? [image] : []; } };
          vm.runInNewContext(src, {document, window: {}});
          if (!complete) image.error();
          assert.deepEqual(attrs, {src: "/original.jpg"});
          assert.equal(image.hidden, false);
          image.error();
          assert.equal(image.hidden, true);
        }
        """
        subprocess.run(["node", "-e", script], cwd=site.ROOT, check=True, timeout=15)
