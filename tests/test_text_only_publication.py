"""Offline optional imagery, real intake, controller, static renderer and release consumer."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
from unittest import TestCase
from unittest.mock import patch, MagicMock, Mock

from news_mvp import controller, imagery, official, site, text_only
from news_mvp.editorial import ModelUnavailable, digest, validate_draft, validate_review
from news_mvp.publish import bundle_receipt, _require_text_only_config
from news_mvp.release_contract import check_article, media, receipt_media, deployment_record, deployment_media
from news_mvp.store import ReviewInputChanged, Store, database
from cutover.check_release import check
from image_helpers import approved_pixel_review, editorial_images, scan
import test_generated_integrity as generated


class MemoryStore:
    """Single claimed input, no SQLite, deployment, network or model calls."""
    def __init__(self, packet, now):
        self.row = dict(id=digest(packet['story_key']), story_key=packet['story_key'],
                        source_url=packet['sources'][0]['url'], packet=json.dumps(packet),
                        created_at=now.isoformat(), draft=None, review=None, status='ready')
        self.db = Mock()
        self.db.execute.return_value.fetchone.return_value = None

    def recover(self, *_):
        pass

    def get(self, identifier):
        assert identifier == self.row['id']
        return dict(self.row)

    def articles(self):
        return [dict(self.row)] if self.row['status'] in ('approved', 'rendered') else []

    def claim(self, *_):
        self.row['status'] = 'running'
        return dict(self.row)

    def save_review_input(self, expected, packet, draft, adapter):
        assert expected == self.row
        self.row.update(packet=json.dumps(packet), draft=json.dumps(draft), review=None)
        return dict(self.row)

    def finish_review(self, identifier, review, *, expected):
        assert self.get(identifier) == expected
        self.row.update(review=json.dumps(review), status='approved' if review['approved'] else 'rejected')

    def defer_model_unavailable(self, *_):
        self.row['status'] = 'ready'

    def fail(self, *_):
        self.row['status'] = 'failed'

    def mark_rendered(self, ids):
        assert ids == [self.row['id']]
        self.row['status'] = 'rendered'


class Reviewer:
    name = 'isolated'
    def __init__(self, draft, *responses):
        self.draft = draft
        self.calls = []
        self.responses = iter(responses)

    def call(self, role, packet, draft=None, **_):
        self.calls.append((role, deepcopy(packet), deepcopy(draft)))
        if role == 'writer':
            return deepcopy(self.draft)
        if role == 'reviser':
            return {**draft, 'title': 'Helsinki avaa uuden kirjaston'}
        assert role == 'reviewer'
        response = next(self.responses, 'approve')
        if isinstance(response, Exception):
            raise response
        answer = dict(approved=response in ('approve', 'generic'), draft_sha256=digest(draft),
                      reasons=['Source A supports the opening date and services.'])
        if response == 'image':
            answer['image_retryable'] = True
        if response == 'revise':
            answer['fixable'] = True
        if 'publication_variant' in draft and response != 'generic':
            answer['publication_variant'] = 'text-only-v1'
        return answer


class OptionalPublication(TestCase):
    def setUp(self):
        c = self.c = generated.GeneratedIntegrity('test_generated_binding_keeps_text_provenance_and_not_applicable_marker')
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.store = MemoryStore(c.packet, c.now)
        self.config = {**c.config, 'allow_text_only': True, 'illustrations': True}
        self.model = Reviewer(c.draft)

    def run_tick(self, images=(), *, concept_error=None):
        c = self.c
        c.cfg.write_text(json.dumps(self.config))
        with patch.object(controller, 'database', return_value=nullcontext(self.store)), \
                patch.object(controller, 'render_site', return_value=1), \
                patch.object(imagery, 'classify_draft', return_value={}, side_effect=concept_error), \
                patch.object(imagery, 'build_image', side_effect=images) as lookup:
            result = controller.tick(c.cfg, self.model, c.now)
        self.lookups = lookup.call_count
        return result

    def image(self):
        packet, draft = self.c.generated()
        image = packet['image']
        image['pixel_review'] = approved_pixel_review(generated.SYNTHETIC, draft, generated=True)
        return image

    def record(self):
        return tuple(json.loads(self.store.row[k]) for k in ('packet', 'draft', 'review'))

    def assert_text(self):
        packet, draft, review = self.record()
        self.assertEqual(self.store.row['status'], 'approved')
        self.assertEqual(packet, self.c.packet)
        self.assertIsNone(draft['image'])
        self.assertEqual(draft['publication_variant'], {'mode': 'text-only-v1', 'packet_sha256': digest(packet)})
        self.assertEqual(review['publication_variant'], 'text-only-v1')
        self.assertEqual(review['draft_sha256'], digest(draft))
        self.assertEqual(self.model.calls[-1], ('reviewer', packet, draft))
        self.assertFalse(controller.has_missing_images(self.store))
        self.assertEqual(controller.backfill_missing_images(self.store, self.c.state, self.model), [])

    def test_no_candidate_gets_one_review(self):
        self.assertEqual(self.run_tick([None])['status'], 'rendered')
        self.assertEqual(self.lookups, 1)
        self.assert_text()

    def test_real_store_commits_one_pair_and_recovers_it_after_reopen(self):
        # GeneratedIntegrity creates an isolated TemporaryDirectory and intake.
        with database(self.c.state) as store:
            self.store = store
            key, new = store.admit(self.c.packet, self.c.now.isoformat())
            self.assertTrue(new)
            self.assertEqual(self.run_tick([None])['status'], 'rendered')
        with database(self.c.state) as reopened:
            row = reopened.get(key)
            packet, draft, review = [json.loads(row[name]) for name in ('packet', 'draft', 'review')]
            self.assertEqual(row['status'], 'approved')  # the renderer is stubbed
            self.assertEqual(packet, self.c.packet)
            self.assertEqual(review['draft_sha256'], digest(draft))
            self.assertEqual(review['publication_variant'], text_only.VARIANT)
            binding = text_only.reviewed_binding(media(packet, draft), packet, draft, review)
            self.assertIsNone(binding['image_sha256'])
            self.assertEqual(binding[text_only.REVIEW_SHA], digest(review))

    def test_sqlite_compare_and_swap_rejects_stale_review_and_rolls_back(self):
        with database(self.c.state) as store:
            key, _ = store.admit(self.c.packet, self.c.now.isoformat())
            expected = store.claim(self.c.now.timestamp(), 3)
            fresh = {**self.c.draft, 'publication_variant': text_only.variant(self.c.packet)}
            saved = store.save_review_input(expected, self.c.packet, fresh, 'test')
            self.assertNotEqual(saved, expected)
            with self.assertRaises(ReviewInputChanged):
                store.finish_review(key, {'approved': True}, expected=expected)
            self.assertFalse(store.db.in_transaction)
            self.assertEqual(store.get(key), saved)
            with store.db:
                store.db.execute('create table publications(job_id text primary key)')
                store.db.execute('insert into publications values(?)', (key,))
            with self.assertRaises(ReviewInputChanged):
                store.save_review_input(saved, self.c.packet, fresh, 'test')
            self.assertEqual(store.get(key), saved)

    def test_invalid_concept_reaches_review_without_generation(self):
        self.assertEqual(self.run_tick(concept_error=ValueError('bad concept'))['status'], 'rendered')
        self.assertEqual(self.lookups, 0)
        self.assert_text()

    def test_editorial_image_refusal_archived_and_replaced_by_independent_review(self):
        self.model = Reviewer(self.c.draft, 'image', 'approve')
        self.assertEqual(self.run_tick([self.image()])['status'], 'rendered')
        self.assert_text()
        self.assertEqual([c[0] for c in self.model.calls], ['writer', 'reviewer', 'reviewer'])
        history, = (self.c.state/'image-rejections'/self.store.row['id']).glob('*.json')
        rejected = json.loads(history.read_text())
        self.assertEqual(rejected['draft'], self.model.calls[1][2])
        self.assertFalse(rejected['review']['approved'])
        self.assertNotEqual(digest(rejected['draft']), digest(self.record()[1]))

    def test_prior_mode_deferred_image_needs_its_matching_history(self):
        image = self.image()
        packet = {**self.c.packet, 'image': image}
        packet.pop('image_note')
        draft = {**self.c.draft, 'image': image}
        refusal = Reviewer(self.c.draft, 'image').call('reviewer', packet, draft)
        controller._archive_image_rejection(self.config, self.store.row, packet, draft, refusal)
        self.store.row.update(packet=json.dumps({**packet, 'image': None}),
                              review=json.dumps(refusal), draft=json.dumps(self.c.draft))
        self.assertEqual(self.run_tick()['status'], 'rendered')
        self.assertEqual(self.lookups, 0)
        self.assert_text()
        with self.assertRaises(ValueError):
            text_only.deferred_original({**self.store.row, 'review': json.dumps(refusal)},
                                        {**packet, 'image': None}, {**self.c.draft, 'title':'tampered'},
                                        self.c.state)

    def test_timeout_without_attached_media_can_request_a_text_review(self):
        self.assertEqual(self.run_tick([TimeoutError('provider unavailable')])['status'], 'rendered')
        self.assert_text()

    def test_disabled_or_foreign_state_cannot_start_text_publication(self):
        self.c.cfg.write_text(json.dumps(self.config))
        _require_text_only_config(self.c.cfg, self.c.state)
        with self.assertRaises(ValueError):
            _require_text_only_config(self.c.cfg, self.c.root/'other')
        self.c.cfg.write_text(json.dumps(self.c.config))
        with self.assertRaises(ValueError):
            _require_text_only_config(self.c.cfg, self.c.state)

    def test_corrected_text_survives_candidate_exhaustion_and_review_outage(self):
        self.model = Reviewer(self.c.draft, 'revise', ModelUnavailable('offline'), 'approve')
        self.assertEqual(self.run_tick([self.image(), None])['status'], 'model_unavailable')
        self.assertEqual(self.lookups, 2)
        saved = json.loads(self.store.row['draft'])
        self.assertIsNone(self.store.row['review'])
        self.assertEqual(saved['title'], 'Helsinki avaa uuden kirjaston')
        self.assertEqual(self.run_tick()['status'], 'rendered')
        self.assertEqual(self.lookups, 0)
        self.assertEqual(self.record()[1], saved)
        self.assert_text()

    def test_skip_lookup_and_revise_or_refuse_on_text_merits(self):
        self.config['illustrations'] = False
        self.model = Reviewer(self.c.draft, 'revise', 'reject')
        self.assertEqual(self.run_tick()['status'], 'rejected')
        self.assertEqual(self.lookups, 0)
        self.assertEqual(self.record()[1]['title'], 'Helsinki avaa uuden kirjaston')
        self.assertFalse(self.record()[2]['approved'])
        self.assertEqual([c[0] for c in self.model.calls], ['writer', 'reviewer', 'reviser', 'reviewer'])

    def test_an_image_refusal_never_approves_the_text(self):
        self.model = Reviewer(self.c.draft, 'image', 'reject')
        self.assertEqual(self.run_tick([self.image()])['status'], 'rejected')
        self.assertFalse(self.record()[2]['approved'])
        self.assertIsNone(self.record()[1]['image'])

    def test_generic_approval_is_insufficient(self):
        self.model = Reviewer(self.c.draft, 'generic')
        self.assertEqual(self.run_tick([None])['status'], 'failed')
        self.assertIsNone(self.store.row['review'])

    def test_valid_picture_remains_an_illustrated_story(self):
        image = self.image()
        self.assertEqual(self.run_tick([image])['status'], 'rendered')
        packet, draft, review = self.record()
        self.assertEqual(draft['image'], image)
        self.assertNotIn('publication_variant', draft)
        self.assertNotIn('publication_variant', review)
        self.assertEqual(media(packet, draft)['image_sha256'], image['sha256'])

    def test_corrupt_selected_pixels_and_rights_fail_closed(self):
        for fault in ('bytes', 'rights', 'review', 'malformed', 'provider-validation'):
            with self.subTest(fault=fault):
                image = self.image()
                if fault == 'bytes':
                    (self.c.state/image['local_path']).write_bytes(b'different')
                elif fault == 'rights':
                    image['license_url'] = ''
                elif fault == 'review':
                    image['pixel_review']['approved'] = False
                elif fault == 'malformed':
                    image = {}
                else:
                    image = ValueError('rights failed')
                self.assertEqual(self.run_tick([image])['status'], 'failed')
                self.assertIsNone(self.store.row['review'])
                self.assertFalse(any(c[0] == 'reviewer' for c in self.model.calls))

    def test_capture_packet_receipt_source_and_rights_are_revalidated(self):
        self.config['illustrations'] = False
        directory = self.c.state/'intake'/digest(self.c.packet)
        for name in ('packet.json', 'receipt.json', 'source.html', 'rights.html'):
            path = directory/name
            original = path.read_bytes()
            path.write_bytes(b'{}' if name.endswith('.json') else original + b'altered')
            with self.subTest(name=name):
                self.assertEqual(self.run_tick()['status'], 'failed')
                self.assertIsNone(self.store.row['review'])
            path.write_bytes(original)

    def test_mixed_variant_or_changed_source_cannot_reuse_decision(self):
        self.run_tick([None])
        packet, draft, review = self.record()
        for bad in ({**packet, 'image': {}}, {**packet, 'fixture': True}, {**packet, 'private_only': True},
                    {**packet, 'image_note': 'changed'}, {**packet, 'publication_basis': None}):
            with self.assertRaises(ValueError):
                validate_draft(draft, bad)
        for bad in ({**draft, 'image': {}}, {k:v for k,v in draft.items() if k != 'image'},
                    {**draft, 'title': 'changed'}, {**draft, 'publication_variant': None}):
            with self.assertRaises(ValueError):
                validate_review(review, bad)
        with self.assertRaises(ValueError):
            validate_review({**review, 'approved': False, 'image_retryable': True}, draft)

    def test_legacy_provenance_remains_readable_without_new_publication_permission(self):
        packet, draft = self.c.packet, self.c.draft
        review = Reviewer(draft).call('reviewer', packet, draft)
        receipt = dict(schema_version=2, packet=packet, draft=draft, review=review,
                       packet_sha256=digest(packet), draft_sha256=digest(draft), **media(packet, draft))
        self.assertIn('text_only', receipt_media(receipt))
        with self.assertRaisesRegex(ValueError, 'Text-only publication is prohibited'):
            deployment_media(receipt)

    def test_archive_uses_original_policy_and_new_work_requires_current_policy(self):
        self.run_tick([None])
        packet, draft, review = self.record()
        changed = {**official.policy(), 'minor_revision': 2}
        with patch.object(official, 'policy', return_value=changed):
            with self.assertRaises(ValueError):
                media(packet, draft)
            binding = media(packet, draft, policy_gate=False)
            self.assertIn(text_only.REVIEW_SHA, text_only.reviewed_binding(binding, packet, draft, review))

    def test_controller_cannot_apply_a_review_to_changed_or_published_state(self):
        db = MagicMock()
        store = Store(db)
        row = {**self.store.row, 'status': 'running'}
        for changed, published in (({**row, 'draft': 'changed'}, False), (row, True)):
            with patch.object(store, 'get', return_value=changed), \
                    patch.object(store, 'has_publication', return_value=published):
                with self.assertRaises(ReviewInputChanged):
                    store.save_review_input(row, self.c.packet, self.c.draft, self.model.name)
                with self.assertRaises(ReviewInputChanged):
                    store.finish_review(row['id'], {'approved': True}, expected=row)
        self.assertFalse(any('UPDATE' in call.args[0] for call in db.execute.call_args_list))

    def test_historical_and_private_sources_cannot_opt_in(self):
        for change in (dict(private_only=True), dict(historical_experiment=True),
                       dict(fixture=True), dict(publication_basis=None)):
            self.assertFalse(text_only.eligible({**self.c.packet, **change}))
        self.assertFalse(text_only.eligible({k:v for k,v in self.c.packet.items() if k != 'image'}))

    def test_edited_capture_rights_receipt_blocks_review(self):
        path = self.c.state/'intake'/digest(self.c.packet)/'receipt.json'
        receipt = json.loads(path.read_text())
        path.write_text(json.dumps({**receipt, 'rights_sha256': '0'*64}))
        self.assertEqual(self.run_tick()['status'], 'failed')
        self.assertIsNone(self.store.row['review'])

    def test_deployed_binding_checks_the_durable_row(self):
        self.run_tick([None])
        packet, draft, _ = self.record()
        job = dict(self.store.row)
        row = dict(status='deployed', packet_sha=digest(packet), draft_sha=digest(draft), image_sha=None,
                   remote_commit='b'*40)
        current = self.store.db.execute.return_value.fetchone
        current.return_value = row
        text_only.check_state(self.store, job, packet, draft, deployed=True, remote_commit='b'*40)
        with self.assertRaises(ValueError):
            text_only.check_state(self.store, job, packet, draft, remote_commit='c'*40)
        for key in ('packet_sha', 'draft_sha', 'image_sha', 'status'):
            current.return_value = {**row, key: 'changed'}
            with self.assertRaises(ValueError):
                text_only.check_state(self.store, job, packet, draft, deployed=True)
        current.return_value = row
        self.store.row['review'] = '{}'
        with self.assertRaises(ValueError):
            text_only.check_state(self.store, job, packet, draft, deployed=True)

    def bundle(self, *, mixed=False):
        self.config['illustrations'] = False
        self.assertEqual(self.run_tick()['status'], 'rendered')
        self.assert_text()
        packet, draft, review = self.record()
        root = self.c.root/'pages'
        rows = self.store.articles()
        if mixed:
            image_packet, image_draft = self.c.generated()
            image_draft['title'] = 'Kirjaston lukutilat avataan'
            image_packet['sources'][0]['url'] += '-other'
            image_packet['publication_basis']['source_fields_sha256'] = digest(image_packet['sources'][0])
            image_packet['story_key'] += '-other'
            other = MemoryStore(image_packet, self.c.now).row
            other['created_at'] = (self.c.now - timedelta(minutes=1)).isoformat()
            other.update(status='rendered', draft=json.dumps(image_draft), review=json.dumps(
                Reviewer(image_draft).call('reviewer', image_packet, image_draft)))
            rows.append(other)
        with patch.object(self.store, 'articles', return_value=rows), \
                patch.object(self.store, 'mark_rendered'), patch.object(site, 'related_story_score', return_value=5):
            site.render_site(self.store, root, self.c.state, public=True)
        path = site.article_path(self.store.row) + 'index.html'
        files = {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest()
                 for f in root.rglob('*') if f.is_file()}
        binding = text_only.reviewed_binding(media(packet, draft), packet, draft, review)
        receipt = bundle_receipt(self.store.row, binding, files, 'a'*40)
        self.assertEqual(receipt['schema_version'], 5)
        return root, receipt, path

    def test_public_consumer_deployment_readback_and_archive_refresh(self):
        root, receipt, path = self.bundle(mixed=True)
        other, = [name for name in receipt['files'] if name.startswith('uutiset/') and name != path]
        self.assertIn('AI-kuvitus', (root/other).read_text())
        self.assertIn('related-story--text', (root/path).read_text())
        self.assertEqual(check(root, receipt), len(receipt['files']))
        page = (root/path).read_text()
        self.assertEqual(editorial_images(scan(page)), [])
        for unwanted in ('image-note', 'image-rights', 'ilman kuvaa', 'esikatselu', 'og:image',
                         'twitter:image', 'summary_large_image', '"image":', 'article-hero'):
            self.assertNotIn(unwanted, page)
        self.assertIn('CC BY 4.0', page)
        self.assertIn(self.c.url, page)
        self.assertIn('lead-story--text-only', (root/'index.html').read_text())
        self.assertIn(self.c.draft['title'], (root/'rss.xml').read_text())
        deployment = dict(environment='production', latest_stage=dict(status='success'), id='demo',
                          url='https://demo.invalid/', deployment_trigger=dict(metadata=dict(commit_hash='b'*40)))
        live = deployment_record(receipt, deployment, 'b'*40)
        text_only.check_deployment(live, receipt_media(receipt), receipt['job_id'])
        self.assertIsNone(live['image_sha256'])
        for key in ('text_only', 'text_only_review_sha256', 'image_sha256'):
            with self.assertRaises(ValueError):
                text_only.check_deployment({k:v for k,v in live.items() if k != key},
                                           receipt_media(receipt), receipt['job_id'])
        refresh = bundle_receipt(self.store.row, receipt_media(receipt), receipt['files'], 'b'*40,
                                 site_refresh=True)
        self.assertEqual(refresh['schema_version'], 4)
        self.assertEqual(check(root, refresh), len(receipt['files']))
        self.assertEqual(check(root, {**refresh, 'refresh_request': 'c'*64}), len(receipt['files']))
        with self.assertRaises(ValueError):
            check(root, {**refresh, 'anchor_article_file': 'index.html'})

    def test_receipt_mutations_and_rehashed_article_tamper(self):
        root, receipt, path = self.bundle()
        for change in (dict(schema_version=2), dict(image_sha256='0'*64), dict(new_article_files=[]),
                       dict(new_article_files=['index.html']), dict(stock_image={}), dict(job_id='0'*64),
                       dict(text_only_review_sha256=None), dict(image_backfill=[]),
                       dict(review={**receipt['review'], 'approved': False})):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                check(root, {**receipt, **change})
        original = (root/path).read_text()
        for old, new in (('<h1>', '<img src="/fake.jpg"><h1>'),
                         ('<h1>', '<p>Extra claim outside content.</p><h1>'),
                         ('<h1>', '<div class="image-note">Ei kuvaa</div><h1>'),
                         ('<h1>', '<p>Tämä uutinen julkaistaan ilman kuvaa.</p><h1>'),
                         ('</head>', '<meta property="og:image" content="bad"></head>'),
                         ('"@type":"NewsArticle"', '"@type":"NewsArticle","image":["bad"]'),
                         ('href="#lahde-1"', 'href="#lahde-2"'),
                         ('class="article-report" href="/korjaukset/#ilmoita"',
                          'class="article-report" href="/tietoja/"'),
                         ('href="'+self.c.url+'"', 'href="https://wrong.invalid"'),
                         ('<p class="lead">', '<p class="lead" hidden>'),
                         ('<div class="content">', '<div class="content"><p>Extra claim.</p>')):
            with self.subTest(new=new):
                changed = original.replace(old, new, 1)
                self.assertNotEqual(changed, original)
                with self.assertRaises(ValueError):
                    check_article(changed, receipt['packet'], receipt['draft'])
                (root/path).write_text(changed)
                receipt['files'][path] = hashlib.sha256((root/path).read_bytes()).hexdigest()
                with self.assertRaises(ValueError):
                    check(root, receipt)
