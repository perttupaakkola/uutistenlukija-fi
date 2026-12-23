"""Offline release checks. No transport, publisher invocation or external state."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_release_v2 as base
from news_mvp import archives, index_policy as policy, publish, site
from news_mvp.store import database


class IndexSafeguards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_bad_inventory_stops_warm_worker_before_writes(self):
        paths = sorted(policy.NOINDEX_PATHS)
        self.assertEqual(len(paths), 962)
        bad = self.root / "search_noindex.json"
        receipt = self.root / "release.json"
        receipt.write_bytes(b"last verified")
        invalid = [None, b"{", b"[]", b"{}", b"null", b"[1]", b'[["a"]]', b'[false]', b'["/"]',
                   b'["uutiset/a-123456789012/"]', b'["/uutiset/a-123456789012/?ref"]',
                   b'["/uutiset/../a-123456789012/"]', b'["/uutiset/A-123456789012/"]',
                   json.dumps(paths[:276]).encode(), json.dumps(paths[:-1] + paths[:1]).encode(),
                   json.dumps(paths[:-1] + ["/uutiset/replacement-123456789012/"]).encode()]
        with patch.object(policy, "_FILE", bad), patch.object(publish, "render_site") as render:
            for index, content in enumerate(invalid):
                with self.subTest(index=index):
                    if content is not None:
                        bad.write_bytes(content)
                    with self.assertRaises(ValueError):
                        publish.public_bundle(None, None, self.root)
                    self.assertEqual(receipt.read_bytes(), b"last verified")
                    self.assertFalse((self.root / "live-site").exists())
            bad.write_text(json.dumps(list(reversed(paths))))
            policy.verify_policy()
            render.assert_not_called()
        self.assertFalse(policy.indexable(paths[0]))
        alternate = "/uutiset/renamed-" + paths[0][-13:]
        self.assertFalse(policy.indexable(alternate))
        policy.verify_deployed_paths([paths[0]])
        with self.assertRaises(ValueError):
            policy.verify_deployed_paths([alternate])

    def page(self, path, body):
        file = self.root / path.strip("/") / "index.html"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(body)
        return file

    def sitemap(self, paths):
        entries = "".join(publish._sitemap_url_entry(policy.ORIGIN + path) for path in paths)
        (self.root / "sitemap.xml").write_text(
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + entries + '</urlset>')

    def test_a_new_title_cannot_reintroduce_an_excluded_identity(self):
        old = min(policy.NOINDEX_PATHS)
        path = "/uutiset/new-title-" + old[-13:]
        self.page("/", "<html></html>")
        self.page(path, '<meta name="robots" content="noindex,follow">')
        self.sitemap(["/"])
        policy.check_bundle(self.root, {path}, {}, False)
        self.sitemap(["/", path])
        with self.assertRaises(ValueError):
            policy.check_bundle(self.root, {path}, {}, False)
        with self.assertRaisesRegex(ValueError, "changed slug"):
            policy.verify_deployed_paths([path.lstrip("/")])

    def test_final_sitemap_and_actual_robots_including_controls(self):
        control = sorted(policy.NOINDEX_PATHS)[0]
        offered = "/uutiset/sample-123456789012/"
        articles = {control, offered}
        home = self.page("/", "<html></html>")
        news = self.page(offered, '<meta name="robots" content="index,follow">')
        hidden = self.page(control, '<meta name="robots" content="noindex,follow">')
        self.sitemap(["/", offered])
        policy.check_bundle(self.root, articles, {}, False)
        for file, html in [(home, '<meta content="NoIndex" name="Googlebot">'),
                           (home, '<meta name="robots" content="none">'),
                           (hidden, '<meta name="robots" content="noindex,nofollow">'),
                           (hidden, '<meta name="robots" content="index,follow">'),
                           (hidden, '<meta name="robots" content="follow"><meta name="googlebot" content="noindex">'),
                           (hidden, ''), (news, '<meta name="robots" content="noindex,follow">'),
                           (news, '<meta name="robots" content="index,follow" content="noindex">')]:
            before = file.read_text()
            with self.subTest(html=html):
                file.write_text(html)
                with self.assertRaises(ValueError):
                    policy.check_bundle(self.root, articles, {}, False)
                file.write_text(before)
        for paths in [["/", offered, control], ["/", offered, offered], ["/"], ["/", offered, "/sivu/2/"]]:
            self.sitemap(paths)
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                policy.check_bundle(self.root, articles, {"/sivu/2/": "/tuoreimmat/sivu/2/"}, False)

    def archive(self, path, number, stories, pager=""):
        items = [(None, {"title": story}, story) for story in stories]
        ld = site.jsonld_script(site.home_item_list_jsonld(items, (number - 1) * site.PAGE_SIZE + 1))
        cards = "".join(f'<article><h2><a href="{story}">Story</a></h2>'
                        f'<a class="portal-thumb__story" href="{story}"></a></article>' for story in stories)
        for story in stories:
            self.page(story, "Story")
        return self.page(path, f'<link rel="canonical" href="{policy.ORIGIN + path}">{ld}'
                               f'<main>{cards}{pager}</main>')

    def test_compare_every_pair_preserving_mixed_pagers_and_distinct_pages(self):
        numbers = range(2, 47)
        for n in numbers:
            stories = [f"/uutiset/story-{n:010d}{i:02d}/" for i in range(2)]
            self.archive(f"/tuoreimmat/sivu/{n}/", n, stories)
            self.archive(f"/sivu/{n}/", n, stories[::-1] if n == 28 else stories,
                         site.pagination_nav(n, 46))
        redirects, distinct = archives.compare(self.root, numbers)
        self.assertEqual(len(redirects), 44)
        self.assertEqual(distinct, {"/sivu/28/": "/tuoreimmat/sivu/28/"})
        archives.consolidate(self.root, redirects, distinct)
        for n in numbers:
            page = self.root / f"sivu/{n}/index.html"
            self.assertEqual(page.exists(), n == 28)
            self.assertTrue((self.root / f"tuoreimmat/sivu/{n}/index.html").is_file())
        retained = (self.root / "sivu/28/index.html").read_text()
        # Closed batches offer only already-existing older neighbors, plus
        # the stable newest root; later publications cannot alter this pager.
        for n in (26, 27):
            self.assertIn(f'href="/tuoreimmat/sivu/{n}/"', retained)
            self.assertNotIn(f'href="/sivu/{n}/"', retained)
        self.assertIn('href="/"', retained)
        self.assertNotIn('href="/tuoreimmat/sivu/29/"', retained)
        self.assertIn('href="/sivu/28/"', (self.root / "tuoreimmat/sivu/28/index.html").read_text())

    def test_reject_incomplete_ambiguous_linked_or_shadowed_archive(self):
        paths = ["/uutiset/a-012345678901/", "/uutiset/b-987654321098/"]
        source, target = "/sivu/2/", "/tuoreimmat/sivu/2/"
        original = self.archive(source, 2, paths)
        latest = self.archive(target, 2, paths)
        before = original.read_text()
        for changed in [before.replace(paths[1], paths[0]),
                        before.replace('href="' + paths[1], 'href="' + paths[0], 1),
                        before.replace('portal-thumb__story" href="' + paths[1],
                                       'portal-thumb__story" href="' + paths[0]),
                        before.replace(policy.ORIGIN + paths[0], policy.ORIGIN + paths[1])]:
            self.assertNotEqual(before, changed)
            original.write_text(changed)
            self.assertEqual(archives.compare(self.root, [2]), ({}, {source: target}))
        original.write_text(before)
        latest.write_text(latest.read_text().replace(policy.ORIGIN + target, policy.ORIGIN + "/"))
        with self.assertRaises(ValueError):
            archives.compare(self.root, [2])
        latest.unlink()
        latest.symlink_to(original)
        with self.assertRaises(ValueError):
            archives.compare(self.root, [2])
        latest.unlink()
        self.archive(target, 2, paths)
        (original.parent / "other.html").write_text("Distinct public content")
        with self.assertRaises(ValueError):
            archives.consolidate(self.root, {source: target}, {})
        self.assertTrue(original.exists())
        (self.root / paths[0].strip("/") / "index.html").unlink()
        with self.assertRaises(ValueError):
            archives.compare(self.root, [2])

    def test_feed_stories_including_exclusions_must_be_reachable_in_order(self):
        stories = ["/uutiset/a-012345678901/", sorted(policy.NOINDEX_PATHS)[0]]
        feed = "".join(f"<item><link>{policy.ORIGIN + path}</link></item>" for path in stories)
        (self.root / "rss.xml").write_text(f"<rss><channel>{feed}</channel></rss>")
        self.archive("/tuoreimmat/", 1, stories)
        archives.verify_access(self.root, {}, set(stories))
        for paths in (stories[:1], stories[::-1]):
            self.archive("/tuoreimmat/", 1, paths)
            with self.assertRaisesRegex(ValueError, "published story feed"):
                archives.verify_access(self.root, {}, set(stories))
        self.archive("/tuoreimmat/", 1, stories, site.pagination_nav(1, 2, "/tuoreimmat/"))
        with self.assertRaisesRegex(ValueError, "pager"):
            archives.verify_access(self.root, {}, set(stories))

    def test_no_chains_collisions_or_capacity_bypass(self):
        redirects = {"/sivu/2/": "/tuoreimmat/sivu/2/"}
        for entry in ["/sivu/2/ /other/ 301", "/old/ /sivu/2/ 301", "/tuoreimmat/sivu/2/ /other/ 301"]:
            with self.assertRaises(ValueError):
                archives.redirect_lines([entry], redirects)
        with self.assertRaises(ValueError):
            archives.redirect_lines([], {"/sivu/2/": "/tuoreimmat/sivu/3/"})
        with patch.object(archives, "REDIRECT_MAX_LINES", 1), self.assertRaises(ValueError):
            archives.redirect_lines(["/old/ /other/ 301"], redirects)


class BundleChecks(unittest.TestCase):
    def setUp(self):
        case = base.ReleaseV2("source_fetch")
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.job = case.ready()
        self.state = case.state

    def bundle(self):
        with database(self.state) as store, patch.object(publish, "cmd", return_value=base.COMMIT):
            return publish.public_bundle(store, self.job, self.state)

    def test_technology_requires_a_listed_story_and_preserves_direct_access(self):
        path = "/categories/teknologia/"
        # Exercise the future populated state using an isolated route alias.
        # The approved newsroom taxonomy itself does not currently include this desk.
        for populated in (False, True, False):
            with self.subTest(populated=populated), patch.dict(
                    site.CATEGORY_ALIASES, {"kulttuuri": "teknologia"} if populated else {}):
                root, receipt = self.bundle()
                self.assertEqual(path in policy.sitemap_paths(root), populated)
                self.assertEqual(path in (root / "llms.txt").read_text(), populated)
                desk = root / path.strip("/") / "index.html"
                self.assertTrue(desk.is_file())
                self.assertEqual(bool(archives.listing(root, path).stories), populated)
                self.assertIn("categories/teknologia/index.html", receipt["files"])
                for file in root.rglob("*.html"):
                    self.assertEqual(('href="' + path + '"') in file.read_text(), populated, str(file))
                self.assertEqual(receipt["files"]["sitemap.xml"],
                                 hashlib.sha256((root / "sitemap.xml").read_bytes()).hexdigest())

    def test_previous_render_is_never_an_implicit_release(self):
        extra = self.state / 'live-site/uutiset/vanha-123456789abc/index.html'
        extra.parent.mkdir(parents=True)
        extra.write_text('Unowned render')
        with self.assertRaisesRegex(ValueError, 'outside current article inventory'):
            self.bundle()
        self.assertEqual(extra.read_text(), 'Unowned render')
        self.assertFalse((self.state / 'release.json').exists())

    def test_only_exact_manually_staged_noindex_proposal_can_remain(self):
        name = next(iter(policy.HOLD_PROPOSALS))
        page = self.state / 'live-site' / name
        page.parent.mkdir(parents=True)
        url = policy.ORIGIN + '/' + name.removesuffix('index.html')
        body = f'<link rel="canonical" href="{url}"><meta name="robots" content="noindex,follow">'
        page.write_text(body)
        with patch.dict(policy.HOLD_PROPOSALS, {name: hashlib.sha256(body.encode()).hexdigest()}):
            root, receipt = self.bundle()
            self.assertIn(name, receipt['files'])
            self.assertNotIn(url, (root / 'sitemap.xml').read_text())
            self.assertNotIn(url, (root / 'rss.xml').read_text())
            page.write_text(body + 'changed')
            with self.assertRaisesRegex(ValueError, 'outside current article inventory'):
                self.bundle()
        self.assertEqual(page.read_text(), body + 'changed')

    def test_known_unreleased_draft_is_reversibly_separated_from_public_files(self):
        root = self.state / 'live-site'
        inactive = []
        for prefix in ('123456789abc', '14d59935c7b1', '37747f264119', '6b0662dc1041'):
            name = '/uutiset/vanha-' + prefix + '/'
            page = root / name.strip('/') / 'index.html'
            page.parent.mkdir(parents=True)
            page.write_text(prefix)
            inactive.append((prefix.ljust(64, '0'), name))
        policy.quarantine_old_renders(root, inactive)
        policy.quarantine_old_renders(root, inactive)
        self.assertEqual([p.read_text() for p in (self.state / 'unreleased-articles').glob('*.html')],
                         ['123456789abc'])
        self.assertEqual(len(list(root.rglob('index.html'))), 3)
        with self.assertRaisesRegex(ValueError, '3 files outside'):
            policy.check_article_files(root, set(), [])

    def test_existing_publication_cannot_silently_leave_the_inventory(self):
        with database(self.state) as store:
            store.db.execute(
                "INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,status) "
                "VALUES(?,?,?,NULL,?,'deployed')",
                (self.job["id"], base.digest(json.loads(self.job["packet"])),
                 base.digest(json.loads(self.job["draft"])), base.COMMIT))
            store.db.commit()
        with patch.object(publish, "_published_page", return_value=False):
            with self.assertRaisesRegex(ValueError, "Previously deployed article"):
                self.bundle()
        self.assertFalse((self.state / "release.json").exists())

    def test_rendered_noindex_in_sitemap_stops_receipt(self):
        with patch.object(site.seo, "article_head", return_value='<meta content="noindex,follow" name="robots">'):
            with self.assertRaisesRegex(ValueError, "noindex page in sitemap"):
                self.bundle()
        self.assertFalse((self.state / "release.json").exists())
