"""Offline-only synthetic source correction. Transport is entirely in memory."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cutover.check_release import check
from news_mvp import correction_release as writer, source_amendment as contract
from news_mvp import reviewed_correction as desk, imagery, official, publish, related, site, source_review
from news_mvp.editorial import digest, encode
from news_mvp.release_contract import deployment_record
from news_mvp.store import database
from tests.test_amendment_release_consumer import portable_amendment


class Scope(unittest.TestCase):
    def test_digest_inventory_is_exact_and_explicit(self):
        manifest = json.loads(desk.PINS.read_text())
        self.assertEqual(set(manifest),set(contract._inventory()))
        self.assertEqual(len({j['view'] for j in manifest.values()}),38)
        self.assertEqual(sum(j['media']=='omit' for j in manifest.values()),5)
        self.assertEqual(sum(j['media']=='hotlink' for j in manifest.values()),1)
        self.assertEqual([k[:12] for k,j in manifest.items() if j['status']!='reviewed'],['f7ba9ee3717d'])
        for key,pin in manifest.items():
            self.assertTrue(pin['route'].endswith('-'+key[:12]+'/'))
            self.assertEqual(pin['original'],digest(contract.case_for(key)))

    def test_exact_municipal_credit_is_scoped_to_approved_replacements(self):
        for publisher,expected in [('Kuopion kaupunki','© Kuopion kaupunki 4.12.2026'),
                                   ('Oulun kaupunki','www.ouka.fi/yhteystiedot-ja-palaute/tietoa-sivustosta')]:
            source = {'publisher':publisher,'published_at':'2026-12-03T22:30:00+00:00',
                      'reuse':{'url':'https://example.org/terms',
                               'license_url':'https://creativecommons.org/licenses/by/4.0/'}}
            revised = site.reuse_rights_html([source],correction=True)
            self.assertIn(expected,revised)
            self.assertNotIn('creativecommons',revised)
            self.assertIn('creativecommons',site.reuse_rights_html([source]))

    def test_exact_frozen_inventory(self):
        accepted = []
        for key in json.loads(source_review.CASES.read_text()):
            try:
                accepted.append(contract.case_for(key)['decision'])
            except ValueError:
                pass
        self.assertEqual(sorted(accepted), ['attribute'] + ['rewrite']*37)
        for key in (contract.OODI[:12], contract.UNUSED, 'f'*64, '*', contract.OODI.upper()):
            with self.assertRaises(ValueError):
                contract.case_for(key)


class Fixture:
    attribution = False
    generated = False
    hotlink = False
    omit = False

    def replace(self, *args, **kwargs):
        item = patch.object(*args, **kwargs)
        self.addCleanup(item.stop)
        return item.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.directory = self.state / 'private'
        self.directory.mkdir(mode=0o700)
        db = database(self.state)
        self.addCleanup(db.__exit__, None, None, None)
        self.store = db.__enter__()
        publish.ensure_table(self.store)
        now = datetime.now(timezone.utc)
        self.at = now.isoformat()
        self.published = (now - timedelta(days=4)).isoformat()
        self.fresh = (now - timedelta(minutes=5)).isoformat()
        self.config = self.state/'operator.json'
        self.config.write_text(json.dumps({'backend':'hermes', 'state_dir':str(self.state),
            'output_dir':str(self.state/'private-site'), 'enabled':True, 'authorization_mode':'steady_state',
            'discovery':{'family':'news-reviewed-v2'}}))
        spec = official.policy()
        rights = (b'<div class="notes">Synthetic permission</div>'
                  b'<a rel="dc:rights" href="https://creativecommons.org/licenses/by/4.0/">CC</a>'
                  b'<a rel="dc:rights" href="https://creativecommons.org/licenses/by/4.0/deed.fi">CC</a>')
        provider = spec['providers']['helsinki']
        provider['rights_text_sha256'] = contract.sha(official.rights_text(rights, 'helsinki').encode())
        self.replace(official, 'policy', return_value=spec)
        raw = (f'<meta property="og:title" content="Kartano avautuu"><meta property="article:published_time" '
               f'content="{self.published}"><div class="component--paragraph-text">' +
               'Kaupunki avaa kartanon syyskuussa. Kartanon puutarha on avoinna koko viikon. '*5 + '</div>').encode()
        self.replace(official, 'response', side_effect=[rights, raw])
        secondary = {'id':'B', 'url':'https://yle.fi/a/74-99999999', 'title':'Synthetic interview',
                     'publisher':'yle.fi', 'text':'Synthetic secondary interview. '*18,
                     'related':True, 'published_at':self.published}
        other = [secondary]
        if self.attribution:
            other.append(dict(secondary,id='C',publisher='is.fi',url='https://www.is.fi/kotimaa/art-999999.html',
                              text='Different newsroom report. '*19))
            for source in other:
                source['text'] = source['text'].strip()
        self.replace(related, 'find_related', return_value=other)
        packet, receipt = official.collect({'provider':'helsinki', 'url':'https://www.hel.fi/fi/uutiset/kartano'},
            self.state, now=datetime.fromisoformat(self.published), search=object())
        # Reconstruct a pre-policy, unbound related packet as found in the cohort.
        folder = self.state / 'intake' / digest(packet)
        for key in ('secondary_sha256', 'source_policy_sha256'):
            packet['publication_basis'].pop(key)
        receipt['packet_sha256'] = digest(packet)
        self.capture = folder.rename(folder.with_name(digest(packet)))
        (self.capture/'packet.json').write_text(encode(packet))
        (self.capture/'receipt.json').write_text(encode(receipt))
        self.identifier = digest(packet['story_key'])
        proposed = {'category':'Kulttuuri', 'title':'Kaupunki avaa kartanon syyskuussa',
            'summary':'Kartanon puutarhaan pääsee viikon jokaisena päivänä.',
            'paragraphs':[{'text':'Kaupunki avaa kartanon syyskuussa.', 'source_ids':['A']},
                          {'text':'Puutarha on avoinna koko viikon.', 'source_ids':['A']}]}
        old = copy.deepcopy(proposed)
        old['title'] = 'Kartanon avajaiset'
        old['paragraphs'].append({'text':'Yle kertoi vierailusta.', 'source_ids':['B']})
        if self.attribution:
            self.replace(contract,'OODI',self.identifier)
            proposed['paragraphs'].extend([{'text':'Yle kertoi ruuhkasta.', 'source_ids':['B']},
                                           {'text':'Ilta-Sanomat kertoi avajaisista.', 'source_ids':['C']}])
        image = portable_amendment()[1]['image']
        if self.hotlink:
            tracking = '?utm_source=uutistenlukija&utm_medium=referral'
            provenance = image['stock_provenance']
            provenance.update(provider='unsplash', photo_id='synthetic-photo',
                photo_url='https://unsplash.com/photos/synthetic-photo'+tracking,
                photographer_url='https://unsplash.com/@synthetic'+tracking,
                image_url='https://images.unsplash.com/photo-synthetic?w=1200',
                download_tracking={'successful':True,'url':'https://api.unsplash.com/photos/synthetic-photo/download'})
            image.update(hotlink=True, url=provenance['image_url'], source_url=provenance['photo_url'],
                stock_provenance_sha256=digest(provenance), license='Unsplash License',
                credit='Photo by Synthetic Photographer on Unsplash', license_url='https://unsplash.com/license')
            image.pop('sha256')
            image.pop('local_path')
            for search in image['selection_evidence']['searches']:
                search['provider'] = 'unsplash'
                for candidate in search['candidates']:
                    candidate.update(license=image['license'], source_url=image['source_url'])
        if self.generated:
            from news_mvp.image_wording import AI_ALT_PREFIX, AI_CAPTION, AI_CREDIT, AI_TERMS_URL
            for key in ('stock_provenance', 'stock_provenance_sha256','hotlink'):
                image.pop(key)
            image.update(generated=True, alt=AI_ALT_PREFIX+'Kartanon puutarha kesällä.',
                         caption=AI_CAPTION, credit=AI_CREDIT, license_url=AI_TERMS_URL,
                         source_url=AI_TERMS_URL, license='AI-generated illustration', model='synthetic',
                         prompt_sha256='5'*64, prompt_version='synthetic', subject='Kartano')
            image['selection_evidence']['selected']['kind'] = 'generated'
            for search in image['selection_evidence']['searches']:
                search.update(outcome='no_qualifying_candidate', candidates=[])
        decision = image['classifier_output']
        for concept in decision['concepts']:
            concept['subject'] = 'Kartanon puutarha'
        image['selection_evidence']['decision_sha256'] = digest(decision)
        image['pixel_review']['concept_sha256'] = digest(imagery.concept_decision(decision, decision['concepts'][0]))
        def assessed(draft, when):
            item = copy.deepcopy(image)
            item['pixel_review']['reviewed_at'] = when
            for key in ('pixel_review', 'selection_evidence'):
                item[key]['article_text_sha256'] = imagery._article_text_sha(draft)
            return item
        old['image'] = packet['image'] = assessed(old, self.published)
        packet.pop('image_note')
        if not self.hotlink:
            pixels = self.state / image['local_path']
            pixels.parent.mkdir()
            pixels.write_bytes(b'synthetic image bytes')
        self.original_review = {'approved':True, 'draft_sha256':digest(old), 'reasons':['Synthetic predecessor'],
                                'reviewer':'predecessor'}
        self.case = {'created_at':self.published, 'proposal':proposed, 'decision':'rewrite', 'reason':'Synthetic',
            'packet_sha':digest(packet), 'draft_sha':digest(old), 'review_sha':digest(self.original_review),
            'public_note':'Synthetic suggestion only.'}
        if self.attribution:
            self.case['decision'] = 'attribute'
        cases = self.state/'synthetic.json'
        cases.write_text(encode({self.identifier:self.case}))
        self.replace(source_review, 'CASES', cases)
        self.replace(contract, 'CASES_SHA', contract.sha(cases.read_bytes()))
        with self.store.db:
            self.store.db.execute("""INSERT INTO jobs(id,story_key,source_url,packet,draft,review,created_at,status)
                VALUES(?,?,?,?,?,?,?,'rendered')""", (self.identifier, packet['story_key'], packet['sources'][0]['url'],
                encode(packet), encode(old), encode(self.original_review), self.published))
            self.store.db.execute("""INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,
                remote_commit,run_id,status) VALUES(?,?,?,?,?,?,1,'deployed')""",
                (self.identifier, digest(packet), digest(old), image.get('sha256'), 'a'*40, 'b'*40))
        self.job = self.store.get(self.identifier)
        candidate = {'proposal':proposed, 'public_note':self.case['public_note'],
                     'media':'omit' if self.omit else 'hotlink' if self.hotlink else 'retain',
                     'case_sha256':digest(self.case), 'previous_case_sha256':digest(self.case),
                     'job_id':self.identifier, 'route':'/'+site.article_path(self.job)}
        decision = {'reviewer':'offline-fixture', 'text_verdict':'accept', 'image_verdict':'accept',
                    'candidate_sha256':digest(candidate), 'case_sha256':digest(self.case),
                    'image_sha256':None if self.omit else contract.sha(b'synthetic image bytes'),
                    'job_id':self.identifier, 'reviewed_at':self.fresh, 'proposal_sha256':digest(proposed)}
        bundle = {'candidate':candidate, 'text_review':decision, 'media_review':None}
        self.pin = {'media':candidate['media'], 'assessment':digest(bundle), 'intake':self.capture.name,
                    'image':decision['image_sha256'], 'original':digest(self.case), 'route':candidate['route'],
                    'status':'reviewed', 'reviewer':'offline-fixture', 'assessed_at':self.fresh,
                    'image_reviewed_at':self.fresh}
        self.replace(desk, 'pin', side_effect=lambda key:self.pin if key == self.identifier else None)
        self.raw = {'assessment.json':(encode(bundle)+'\n').encode()}
        if self.attribution:
            for source in other:
                self.raw[source['id']+'.html'] = (
                    f'<meta property="article:published_time" content="{self.published}">'
                    f'<article>{source["text"]}</article>').encode()
        if self.hotlink:
            self.raw['pixels.jpg'] = b'synthetic image bytes'
        publication = dict(self.store.db.execute('SELECT * FROM publications').fetchone())
        view = desk.checked_view(self.job, publication, self.state, self.raw)
        self.pin['view'] = digest(view)
        self.prepared = desk.prepare(self.store, self.identifier, self.state, self.raw)
        for name,value in self.raw.items():
            (self.directory/name).write_bytes(value)
        self.replace(publish, 'guard')
        self.replace(publish, 'cmd', side_effect=self.shell)
        self.replace(publish, 'api', side_effect=self.api)
        self.replace(publish, 'make_commit', side_effect=self.commit)
        self.replace(publish, 'matching_runs', side_effect=lambda sha:self.runs.get(sha, []))
        self.dispatch = self.replace(publish, 'dispatch_deploy')
        self.replace(publish, '_read_live', side_effect=self.read)
        self.head = 'b'*40
        self.runs, self.trees, self.receipts, self.sites, self.parents = {}, {}, {}, {}, {}
        self.live = {}
        root, receipt = publish.public_bundle(self.store, self.job, self.state, site_refresh=True)
        self.save(self.head, '1'*40, root.rename(self.state/'prior-site'), receipt, '0'*40)
        self.finish()

    def save(self, sha, tree, root, receipt, parent):
        self.trees[sha], self.parents[sha] = tree, parent
        self.receipts[tree] = receipt
        self.sites[tree] = root

    def commit(self, root, receipt):
        self.save('c'*40, '2'*40, shutil.copytree(root, self.state/'hosted'), receipt, self.head)
        return 'c'*40

    def finish(self):
        self.runs[self.head] = [{'databaseId':len(self.runs)+1, 'headSha':self.head, 'status':'completed',
                                 'conclusion':'success'}]
        self.serving = self.trees[self.head]
        self.live = deployment_record(self.receipts[self.serving], {
            'id':'synthetic', 'url':'https://deployment.invalid/', 'environment':'production',
            'latest_stage':{'status':'success'},'deployment_trigger':{'metadata':{'commit_hash':self.head}}}, self.head)

    def shell(self, *args):
        if args == ('git','rev-parse','HEAD'):
            return 'a'*40
        if args[:3] == ('gh','run','download'):
            (Path(args[-1])/'live-deployment.json').write_text(encode(self.live))
            return ''
        raise AssertionError(args)

    def read(self, url):
        if self.hotlink and url.startswith('https://images.unsplash.com/'):
            return self.raw['pixels.jpg']
        path = url.removeprefix(contract.ORIGIN+'/')
        return (self.sites[self.serving] / (path+'index.html' if path.endswith('/') else path)).read_bytes()

    def api(self, path, data=None, method=None):
        if path == 'git/ref/heads/main':
            return {'object':{'sha':self.head}}
        if path == 'git/refs/heads/main':
            self.assertEqual(method, 'PATCH')
            self.assertIs(data['force'], False)
            self.head = data['sha']
            return
        if path == 'git/commits':
            self.assertEqual(data['tree'], '1'*40)
            self.trees['d'*40], self.parents['d'*40] = data['tree'], data['parents'][0]
            return {'sha':'d'*40}
        key = path.split('/')[-1]
        if path.startswith('git/commits/'):
            return {'tree':{'sha':self.trees[key]}, 'parents':[{'sha':self.parents[key]}]}
        if path.startswith('git/trees/'):
            if key.startswith('sub'):
                sha = publish.git_blob_sha(encode(self.receipts[key[3:]]).encode())
                return {'tree':[{'type':'blob','path':'release.json','sha':sha}]}
            return {'tree':[{'type':'tree','path':'release','sha':'sub'+key}]}
        if path.startswith('git/blobs/'):
            for receipt in self.receipts.values():
                raw = encode(receipt).encode()
                if publish.git_blob_sha(raw) == key:
                    return {'encoding':'base64', 'content':base64.b64encode(raw).decode()}
        raise AssertionError(path)

    def execute(self):
        return writer.execute(self.store,self.state,self.config,self.identifier,self.directory,self.prepared['view_sha256'])

    def reconcile(self, version):
        return writer.reconcile(self.store,self.state,self.config,self.identifier,version)


class Correction(Fixture, unittest.TestCase):
    def test_one_version_readback_archive_and_exact_rollback(self):
        original_publication = dict(self.store.db.execute('SELECT * FROM publications').fetchone())
        result = self.execute()
        version = result['version']
        self.assertEqual(result['status'],'dispatched')
        self.assertEqual(self.reconcile(version), result)
        self.assertEqual(self.dispatch.call_count,1)
        with self.assertRaises(ValueError):
            self.execute()
        with self.assertRaises(ValueError):
            publish.public_bundle(self.store, self.job, self.state, site_refresh=True)
        self.finish()
        self.assertEqual(self.reconcile(version)['status'],'deployed')
        root, receipt = self.sites[self.serving], self.receipts[self.serving]
        record = receipt['source_corrections'][self.identifier]
        self.assertEqual(check(root,receipt),len(receipt['files']))
        page = site.article_path(self.job)+'index.html'
        html = (root/page).read_text()
        self.assertIn(self.case['proposal']['title'],html)
        self.assertIn(self.published,html)
        self.assertIn(record['review']['reviewed_at'],html)
        self.assertNotIn('Synthetic test finding',html)
        self.assertNotIn('yle.fi/',html)
        self.assertNotEqual(site.article_path({'id':self.identifier,'draft':self.case['proposal']}),site.article_path(self.job))
        self.assertEqual(self.job, self.store.get(self.identifier))
        from tests.test_amendment_renderer import ordinary_job
        other, photo = ordinary_job(b'unrelated synthetic bytes')
        (self.state/'media'/(photo+'.jpg')).write_bytes(b'unrelated synthetic bytes')
        with self.store.db:
            self.store.db.execute("""INSERT INTO jobs(id,story_key,source_url,packet,draft,review,created_at,status)
                VALUES(?,?,?,?,?,?,?,'approved')""", (other['id'], 'other', 'https://example.org/other',
                other['packet'], other['draft'], other['review'],other['created_at']))
        again, next_receipt = publish.public_bundle(self.store,other,self.state)
        self.assertEqual(next_receipt['source_corrections'],receipt['source_corrections'])
        self.assertEqual(check(again,next_receipt),len(next_receipt['files']))
        self.assertIn(site.article_status_html(contract.notice(record)),(again/page).read_text())
        self.assertEqual(self.job, self.store.get(self.identifier))
        self.assertEqual(dict(self.store.db.execute('SELECT * FROM publications').fetchone()), original_publication)
        self.assertEqual(writer.rollback(self.store,self.state,self.config,self.identifier,version)['status'],'rollback_dispatched')
        self.finish()
        self.assertEqual(self.reconcile(version)['status'],'rolled_back')
        self.assertEqual(self.serving,'1'*40)
        self.assertEqual(contract.projections(self.store,self.state),{})
        self.assertEqual(self.job,self.store.get(self.identifier))

    def test_reject_rebound_and_mutated_votes(self):
        choice = {'at':self.at,'accepted_view':self.prepared['view_sha256']}
        raw = dict(self.raw, **{'operator.json':encode(choice).encode()})
        for key,value in [('notice.txt',b'Other note'), ('rights.current',b'wrong'),
                          ('operator.json',encode(dict(choice,accepted_view='f'*64)).encode()),
                          ('operator.json',encode(dict(choice,at=self.published)).encode()),
                          ('assessment.json',encode(self.original_review).encode())]:
            with self.subTest(key=key),self.assertRaises((ValueError, KeyError)):
                contract.assemble(self.store,self.identifier,self.state,{**raw,key:value})
        record = contract.assemble(self.store,self.identifier,self.state,raw)
        record['review']['reviewer'] = 'another'
        with self.assertRaises(ValueError):
            contract.verify(record)
        record['view']['note'] = 'Different notice.'
        with self.assertRaises(ValueError):
            contract.verify(record)
        self.dispatch.assert_not_called()

    def test_hold_and_explicit_choice_are_mandatory(self):
        with self.assertRaises(ValueError):
            writer.execute(self.store,self.state,self.config,self.identifier,self.directory,'0'*64)
        self.pin['status'] = 'rights-hold'
        with self.assertRaisesRegex(ValueError,'permission'):
            self.execute()
        self.assertFalse(contract.exists(self.store))
        self.dispatch.assert_not_called()

    def test_unlisted_route_cannot_disappear(self):
        with self.assertRaisesRegex(ValueError,'Reconcile unlisted'):
            writer._preserve_articles({'files':{'uutiset/unlisted/index.html':'a'}}, {'files':{}})

    def test_raw_capture_or_publication_drift(self):
        with self.store.db:
            self.store.db.execute("UPDATE publications SET attempts=attempts+1")
        with self.assertRaises(ValueError):
            self.execute()
        (self.capture/'source.html').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(contract.exists(self.store))
        self.dispatch.assert_not_called()

    def test_bad_readback_and_recomputed_manifest_never_activate(self):
        version = self.execute()['version']
        self.finish()
        root, receipt = self.sites[self.serving], self.receipts[self.serving]
        self.live['correction_version'] = 'f'*64
        with self.assertRaises(ValueError):
            self.reconcile(version)
        self.live['correction_version'] = version
        for name in ('rss.xml','assets/search-index.json','korjaukset/index.html','sitemap.xml',
                     site.article_path(self.job)+'index.html'):
            path = root/name
            original = path.read_bytes()
            try:
                needle = receipt['source_corrections'][self.identifier]['review']['reviewed_at'] if name == 'sitemap.xml' else self.case['proposal']['title']
                path.write_bytes(original.replace(needle.encode(),b'Mutated'))
                self.assertNotEqual(path.read_bytes(),original)
                bad = copy.deepcopy(receipt)
                bad['files'][name] = contract.sha(path.read_bytes())
                with self.subTest(name=name),self.assertRaises(ValueError):
                    check(root,bad)
                with self.assertRaises(ValueError):
                    self.reconcile(version)
                self.assertEqual(contract.pending(self.store)['status'],'dispatched')
            finally:
                path.write_bytes(original)
        self.assertEqual(self.reconcile(version)['status'],'deployed')
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db:
                self.store.db.execute("UPDATE source_corrections SET inputs='{}'")
        self.head = 'e'*40
        with self.assertRaises(ValueError):
            writer.rollback(self.store,self.state,self.config,self.identifier,version)

    def test_unowned_mutated_job_and_fresh_self_vote_cannot_enter_ordinary_bundle(self):
        view = self.prepared['view']
        vote = dict(self.original_review, draft_sha256=digest(view['draft']))
        with self.store.db:
            self.store.db.execute('UPDATE jobs SET packet=?,draft=?,review=?',
                                  (encode(view['packet']),encode(view['draft']),encode(vote)))
            self.store.db.execute('UPDATE publications SET packet_sha=?,draft_sha=?',
                                  (digest(view['packet']),digest(view['draft'])))
        with self.assertRaisesRegex(ValueError,'predecessor'):
            publish.public_bundle(self.store,self.store.get(self.identifier),self.state,site_refresh=True)
        self.dispatch.assert_not_called()

    def test_unknown_dispatch_never_replayed(self):
        self.dispatch.side_effect = TimeoutError('synthetic lost dispatch response')
        with self.assertRaises(TimeoutError):
            self.execute()
        row = contract.pending(self.store)
        self.assertEqual(row['status'], 'dispatching')
        self.assertEqual(self.reconcile(row['version'])['status'],'dispatching')
        self.assertEqual(self.dispatch.call_count,1)
        self.finish()
        self.assertEqual(self.reconcile(row['version'])['status'],'deployed')


class Attribution(Fixture, unittest.TestCase):
    attribution = True

    def test_retained_secondary_captures_and_citations(self):
        for name in ('B.html','C.html'):
            with self.assertRaises(ValueError):
                desk.prepare(self.store,self.identifier,self.state,{**self.raw,name:b'changed'})
        # A reviewed exclusion is scoped to the stable deployed route.
        policy = publish.index_policy
        excluded = policy.NOINDEX_PATHS | {'/' + site.article_path(self.job)}
        self.replace(policy,'NOINDEX_PATHS',excluded)
        self.replace(policy,'_EXCLUDED_IDS',policy._EXCLUDED_IDS | {self.identifier[:12]})
        self.replace(policy,'_load',return_value=excluded)
        version = self.execute()['version']
        self.finish()
        self.assertEqual(self.reconcile(version)['status'],'deployed')
        root = self.sites[self.serving]
        page = (root/(site.article_path(self.job)+'index.html')).read_text()
        self.assertIn('href="#lahde-2"', page)
        self.assertIn('href="#lahde-3"', page)
        self.assertIn('https://www.is.fi/kotimaa/art-999999.html',page)
        self.assertNotIn(site.article_path(self.job),(root/'sitemap.xml').read_text())


class Generated(Fixture, unittest.TestCase):
    generated = True

    def test_generated_hero_terms_and_credit(self):
        version = self.execute()['version']
        self.finish()
        self.assertEqual(self.reconcile(version)['status'],'deployed')
        page = (self.sites[self.serving]/(site.article_path(self.job)+'index.html')).read_text()
        self.assertIn('href="https://uutistenlukija.fi/ai-kuvat/">AI-kuvitus</a>',page)


class Hotlink(Fixture, unittest.TestCase):
    hotlink = True

    def test_licensed_hotlink_requires_actual_pixels(self):
        version = self.execute()['version']
        self.finish()
        self.raw['pixels.jpg'] = b'changed upstream'
        with self.assertRaisesRegex(ValueError,'hotlink pixels'):
            self.reconcile(version)
        self.raw['pixels.jpg'] = b'synthetic image bytes'
        self.assertEqual(self.reconcile(version)['status'],'deployed')


class Omission(Fixture, unittest.TestCase):
    omit = True

    def test_separate_omission_opt_in_and_old_slug(self):
        with self.assertRaisesRegex(ValueError,'allow_text_only'):
            self.execute()
        self.dispatch.assert_not_called()
        config = json.loads(self.config.read_text())
        self.config.write_text(json.dumps(dict(config,allow_text_only=True)))
        version = self.execute()['version']
        self.finish()
        self.assertEqual(self.reconcile(version)['status'],'deployed')
        root = self.sites[self.serving]
        page = (root/(site.article_path(self.job)+'index.html')).read_text()
        self.assertIn('data-source-correction="1"',page)
        self.assertNotIn('article-hero',page)
        self.assertIn(site.seo.PUBLISHER_LOGO, page)
        packet, draft = self.store.published_corrections(self.state)[self.identifier]
        self.assertIsNone(draft['image'])
        self.assertEqual(packet['article_status']['kind'],'corrected')
        self.assertIn(site.article_status_html(packet['article_status']),page)
        self.assertEqual(self.job,self.store.get(self.identifier))


class ExistingHolds(unittest.TestCase):
    def test_only_an_existing_exact_hold_and_bound_artwork_can_follow_a_correction(self):
        from news_mvp import index_policy
        prior = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sha = contract.sha(b'photo')
        name = 'uutiset/held-0123456789ab/index.html'
        asset = 'mvp-assets/' + sha + '.jpg'
        body = f'<img src="/{asset}">'.encode()
        files = {name:contract.sha(body), asset:sha}
        site.atomic_write(prior/name,body)
        site.atomic_write(prior/asset,b'photo')
        with patch.object(index_policy,'HOLD_PROPOSALS',{name:files[name]}):
            preserve = index_policy.preserve_reviewed_holds
            preserve(prior,stage,{},set())
            self.assertFalse((stage/name).exists())
            with self.assertRaisesRegex(ValueError,'Reconcile'):
                preserve(prior,stage,{**files,name:'f'*64},set())
            with self.assertRaisesRegex(ValueError,'image'):
                preserve(prior,stage,{name:files[name]},set())
            site.atomic_write(prior/asset,b'changed')
            with self.assertRaisesRegex(ValueError,'image'):
                preserve(prior,stage,files,set())
            site.atomic_write(prior/asset,b'photo')
            preserve(prior,stage,files,set())
            self.assertEqual((stage/name).read_bytes(),body)
            self.assertEqual((stage/asset).read_bytes(),b'photo')
