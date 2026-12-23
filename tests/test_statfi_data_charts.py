"""Captured real releases, exact figures, independent review and release contracts."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from news_mvp import statfi_charts as charts, imagery, controller, site
from news_mvp.editorial import digest, validate_draft
from news_mvp.release_contract import media, receipt_media, check_article, verify_intake, deployment_record
from image_helpers import approved_pixel_review

FIXTURE=Path(__file__).parent/'fixtures/statfi_charts/releases.json'


class StatfiDataCharts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures=json.loads(FIXTURE.read_text())
        # These tests simulate new admissions under the current candidate policy.
        # The ePressi-only sports change moves that digest; historical source/rights
        # captures and legacy rasters on disk stay untouched.
        from news_mvp.official import policy
        for item in cls.fixtures:
            item['packet']['publication_basis']['policy_sha256']=digest(policy())

    def prepared(self):
        item=deepcopy(self.fixtures[-1]); packet,draft=item['packet'],item['draft']
        data=charts.evidence(packet,draft)['data'];raw=charts.render(data)
        review=approved_pixel_review(raw,draft,generated=False)
        review['chart_data_sha256']=digest(data)
        with tempfile.TemporaryDirectory() as state, patch.object(imagery,'review_pixels',return_value=review):
            image=charts.prepare(packet,draft,state)
            self.assertEqual((Path(state)/image['local_path']).read_bytes(),raw)
        packet['image']=image; draft['image']=image
        return packet,draft,image

    def test_all_eighteen_real_series_match_independently_transcribed_values(self):
        for item in self.fixtures:
            with self.subTest(index=item['index']):
                e=charts.evidence(item['packet'],item['draft']);data=e['data']
                self.assertEqual([p['value'] for p in data['points']],item['expected'])
                self.assertEqual(imagery.verify(charts.render(data))['width'],1200)
                self.assertEqual(imagery.verify(charts.render(data))['height'],630)
                for point in data['points']:
                    self.assertIn(point['quote'],item['packet']['sources'][0]['text'])
                    if point['derived'] is None:
                        self.assertIn(charts.fi(point['value']),point['quote'])

    def test_youth_has_raw_rate_correct_years_and_marked_subtraction(self):
        item=self.fixtures[-1];data=charts.evidence(item['packet'],item['draft'])['data']
        self.assertIn('15–24',data['measure']); self.assertEqual(data['unit'],'%')
        prior,current=data['points']; self.assertEqual(prior['value'],'20.5')
        self.assertEqual(current['value'],'25.7'); self.assertIn('2025',prior['label'])
        self.assertIn('2026',current['label']); self.assertIn('laskettu',prior['label'])
        self.assertEqual(prior['derived'],dict(operation='subtract',current='25,7',percentage_points='5,2'))
        self.assertNotIn('26,5',charts.alt(data)); self.assertNotIn('10,6',charts.alt(data))

    def test_wrong_title_number_period_group_or_missing_evidence_refuses(self):
        item=self.fixtures[-1];source=item['packet']['sources'][0]['text'];title=item['draft']['title']
        for text,heading in ((source,title.replace('25,7','26,5')),
                (source,title.replace('nousi','laski')),
                (source,title.replace('marraskuussa','lokakuussa')),
                (source,title+' 2025'),(source,title.replace('Nuorten','Miesten')),
                (source,title.replace('Nuorten','Nuorten naisten')),
                (source,title+' (20–24-vuotiaat)'),
                (source.replace('5,2 prosenttiyksikköä','monta prosenttiyksikköä'),title),
                (source.replace('25,7 %','25,7 henkilöä'),title),
                (source+'\n'+source[source.index('15–24-vuotiaiden työttömien osuus'):],title),
                (source,title.replace('työttömyysaste','työttömyysasteen trendi'))):
            with self.subTest(title=heading),self.assertRaises(charts.NoChart):charts.extract(text,heading)

    def test_provenance_fields_pixels_and_alt_are_bound_even_after_rehash(self):
        packet,draft,image=self.prepared();validate_draft(draft,packet);binding=media(packet,draft)
        self.assertEqual(binding['data_chart'],image); self.assertIn('text_only',binding)
        mutations=[lambda im: im.__setitem__('alt','Nuorten työttömyysaste 26,5 %.'),
            lambda im: im.__setitem__('credit','Tilastokeskus'),
            lambda im: im.__setitem__('kind','statistical_chart'),
            lambda im: im['chart_provenance']['data']['points'][0].__setitem__('value','21.0'),
            lambda im: im['chart_provenance'].__setitem__('version','unreviewed'),
            lambda im: im['chart_provenance'].__setitem__('source_url','https://stat.fi.evil.invalid/release'),
            lambda im: im['chart_provenance'].__setitem__('source_html_sha256','x'),
            lambda im: im['pixel_review'].__setitem__('chart_data_sha256','0'*64),
            lambda im: im.__setitem__('sha256','0'*64)]
        for mutate in mutations:
            bad=deepcopy(image); mutate(bad);bad['chart_provenance_sha256']=digest(bad['chart_provenance'])
            with self.subTest(mutation=mutate),self.assertRaises(ValueError):
                media({**packet,'image':bad},{**draft,'image':bad})

    def test_rehashed_source_substitution_fails_against_packet(self):
        packet,draft,image=self.prepared();bad=deepcopy(image)
        e=bad['chart_provenance'];e['source_html_sha256']='f'*64
        bad['chart_provenance_sha256']=digest(e)
        with self.assertRaises(ValueError):media({**packet,'image':bad},{**draft,'image':bad})

    def test_pixel_review_refusal_or_outage_uses_current_image_path(self):
        item=self.fixtures[-1]
        for answer in ({'approved':False},imagery.GenerationError('offline')):
            with tempfile.TemporaryDirectory() as state,patch.object(imagery,'review_pixels',
                    side_effect=answer if isinstance(answer,Exception) else None,
                    return_value=answer if isinstance(answer,dict) else None):
                self.assertIsNone(charts.prepare(item['packet'],item['draft'],state))
                self.assertFalse((Path(state)/'media').exists())

        with tempfile.TemporaryDirectory() as state,patch.object(charts,'render',side_effect=OSError('font unavailable')):
            self.assertIsNone(charts.prepare(item['packet'],item['draft'],state))
            self.assertFalse((Path(state)/'media').exists())

    def test_supported_chart_precedes_classifier_and_image_providers(self):
        packet,draft,image=self.prepared()
        with patch.object(charts,'prepare',return_value=image),patch.object(imagery,'classify_draft') as classify:
            self.assertEqual(controller.article_first_image(draft,packet,'unused',Mock()),image)
            classify.assert_not_called()

    def test_receipt_and_hosted_deployment_keep_entire_chart_binding(self):
        packet,draft,image=self.prepared();binding=media(packet,draft)
        review=dict(approved=True,draft_sha256=digest(draft),reasons=['Exact captured source data'])
        receipt=dict(schema_version=2,packet=packet,draft=draft,review=review,
            packet_sha256=digest(packet),draft_sha256=digest(draft),source_commit='a'*40,job_id=digest(packet['story_key']),**binding)
        self.assertEqual(receipt_media(receipt),binding)
        deployment=dict(environment='production',latest_stage=dict(status='success'),
            deployment_trigger=dict(metadata=dict(commit_hash='b'*40)),id='fixture',url='https://example.org')
        self.assertEqual(deployment_record(receipt,deployment,'b'*40)['data_chart'],image)
        bad=deepcopy(receipt);bad.pop('data_chart')
        with self.assertRaises(ValueError):receipt_media(bad)
        bad=deepcopy(receipt);bad['data_chart']['alt']='Another number'
        with self.assertRaises(ValueError):receipt_media(bad)

    def test_exact_rendered_hero_alt_credit_and_licence_are_checked(self):
        packet,draft,image=self.prepared()
        url=f'/mvp-assets/{image["sha256"]}.jpg'
        from html import escape
        html='<article>'+''.join(escape(v) for v in [draft['title'],draft['summary']]+[p['text'] for p in draft['paragraphs']])
        html+=site.article_hero_figure(image,url)+site.image_rights_html(image)+site.reuse_rights_html(packet['sources'])
        html+=''.join(s['url'] for s in packet['sources'])+'</article>'
        check_article(html,packet,draft)
        for before,after in ((image['alt'],'Wrong numbers'),('Kuvio: Uutistenlukija',''),(url,url+'wrong')):
            with self.subTest(field=before),self.assertRaises(ValueError):check_article(html.replace(before,after),packet,draft)

    def test_chart_cannot_be_authorized_by_other_providers_or_without_rights(self):
        item=deepcopy(self.fixtures[-1])
        item['packet']['publication_basis']['provider']='helsinki'
        with self.assertRaises(charts.NoChart):charts.evidence(item['packet'],item['draft'])
        item=deepcopy(self.fixtures[-1]);item['packet']['supporting_documents'][0]['text']='Text reuse only'
        with self.assertRaises(charts.NoChart):charts.evidence(item['packet'],item['draft'])

    def test_release_consumer_validates_without_pillow_or_local_fonts(self):
        import builtins
        from html import escape
        from cutover.check_release import check
        packet,draft,image=self.prepared();binding=media(packet,draft)
        review=dict(approved=True,draft_sha256=digest(draft),reasons=['Isolated exact source approval'])
        receipt=dict(schema_version=2,packet=packet,draft=draft,review=review,
            packet_sha256=digest(packet),draft_sha256=digest(draft),source_commit='a'*40,
            job_id=digest(packet['story_key']),public_release_authorized=True,hermes_step=5,
            origin='https://uutistenlukija.fi',ga4_id='G-35XERS8V6J',**binding)
        original_import=builtins.__import__
        def standard_library_import(name,*args,**kwargs):
            if name=='PIL' or name.startswith('PIL.'):
                raise ImportError('No raster dependencies in the release consumer')
            return original_import(name,*args,**kwargs)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);article='uutiset/verified-chart/index.html'
            url=f'/mvp-assets/{image["sha256"]}.jpg'
            html='<article>'+''.join(escape(v) for v in [draft['title'],draft['summary']]+
                                    [p['text'] for p in draft['paragraphs']])
            html+=site.article_hero_figure(image,url)+site.image_rights_html(image)+site.reuse_rights_html(packet['sources'])
            html+=''.join(s['url'] for s in packet['sources'])+'</article>'
            files={'index.html':b'<html><body>Uutiset</body></html>',article:html.encode(),
                   url.lstrip('/'):charts.render(image['chart_provenance']['data'])}
            for name,raw in files.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            receipt.update(new_article_files=[article],files={name:hashlib.sha256(raw).hexdigest() for name,raw in files.items()})
            with patch('builtins.__import__',side_effect=standard_library_import), \
                    patch.object(charts,'render',side_effect=AssertionError('Consumer must not render')):
                self.assertEqual(media(packet,draft),binding)
                self.assertEqual(receipt_media(receipt),binding)
                self.assertEqual(check(root,receipt),3)
        with self.assertRaises(ValueError):
            charts.validate_rendered(image,b'changed raster bytes')

    def test_existing_backfill_path_keeps_text_dates_and_complete_chart_binding(self):
        from news_mvp import backfill
        from news_mvp.editorial import HermesModel
        from news_mvp.publish import ensure_table
        from news_mvp.store import database
        packet,draft,image=self.prepared()
        original_packet=deepcopy(self.fixtures[-1]['packet'])
        original_draft=deepcopy(self.fixtures[-1]['draft'])
        # Isolated deployed predecessor; no production DB or original image is changed.
        original_image=dict(generated=True,sha256='a'*64,alt='AI-generoitu kuva: paperi.',
            credit='AI-kuvitus',caption='AI-generoitu kuva. Ei valokuva tapahtumasta.')
        original_packet['image']=original_image;original_draft['image']=original_image
        original_review=dict(approved=True,draft_sha256=digest(original_draft),reasons=['Isolated prior approval'])
        published='2026-12-22T17:45:00+00:00'
        model=Mock();model.call.return_value=dict(approved=True,draft_sha256=digest(draft),reasons=['Isolated image approval'])
        review=HermesModel.call_archive_review(model,packet,draft,original_draft,published,original_review)
        with tempfile.TemporaryDirectory() as root:
            prepared=Path(root)/'prepared';state=Path(root)/'state'
            path=prepared/image['local_path'];path.parent.mkdir(parents=True)
            path.write_bytes(charts.render(image['chart_provenance']['data']))
            with database(state) as store:
                identifier,_=store.admit(original_packet,published);ensure_table(store)
                store.save_draft(identifier,original_draft,'isolated')
                store.finish_review(identifier,original_review)
                with store.db:
                    store.db.execute("INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,status) VALUES(?,?,?,?,?,?)",
                        (identifier,digest(original_packet),digest(original_draft),'a'*64,'b'*40,'deployed'))
                entry=dict(job_id=identifier,packet=packet,draft=draft,review=review,
                    previous_packet_sha=digest(original_packet),previous_draft_sha=digest(original_draft))
                with patch('news_mvp.backfill.verify_intake') as intake:
                    anchor=backfill.install(store,[entry],prepared,state,'b'*40)
                intake.assert_called_once_with(packet,state,archive_image_only=True)
                row=store.get(identifier)
                self.assertEqual(row['created_at'],published)
                final=json.loads(row['draft'])
                self.assertEqual({k:v for k,v in final.items() if k!='image'},
                                 {k:v for k,v in original_draft.items() if k!='image'})
                record,=backfill.release_records(store,anchor)
                self.assertEqual(record['data_chart'],image)
                self.assertEqual((state/image['local_path']).read_bytes(),path.read_bytes())

    def test_different_price_population_or_index_does_not_match_same_number(self):
        industrial=self.fixtures[2]
        with self.assertRaises(charts.NoChart):
            charts.extract(industrial['packet']['sources'][0]['text'],
                           'Maatalouden tuottajahinnat nousivat 7,3 prosenttia')
        cpi=self.fixtures[0]
        with self.assertRaises(charts.NoChart):
            charts.extract(cpi['packet']['sources'][0]['text'],
                           'Yhdenmukaistettu inflaatio nousi 2,2 prosenttiin')

    def test_generation_guard_rejects_graphs_including_direct_prompt_callers(self):
        for scene in ('A printed bar chart on paper.','Two blue bars on white paper.',
                      'A line graph with rising curves.','Paperilla on pylväskaavio.', 'Paperilla on graafi ja käyriä.'):
            with self.subTest(scene=scene),self.assertRaises(imagery.GenerationError):
                imagery._prompt_for('Talous',depictable_scene=scene)
        with self.assertRaises(imagery.GenerationError):
            imagery._prompt_for('An unemployment graph',depictable_scene='Two rectangles on white paper.')
        from test_article_first_image_pipeline import DRAFT, DECISION
        decision=deepcopy(DECISION)
        concept=decision['concepts'][0]
        concept.update(safe_to_generate=True,depictable_scene='A printed bar chart on white paper.',
            must_show=['printed bar chart'],search_queries=['bar chart paper','printed bar chart','statistical chart paper'])
        model=Mock();model.call.return_value=decision
        result=imagery.classify_draft(DRAFT,model=model,packet={})
        self.assertFalse(result['concepts'][0]['safe_to_generate'])
        self.assertTrue(result['concepts'][1]['safe_to_generate'])
        model.call.assert_called_once()
        instruction=(Path(__file__).parents[1]/'prompts/image_classifier.md').read_text()
        self.assertIn('Älä koskaan ehdota generoitavaksi tilastokuviota',instruction)


if __name__=='__main__':unittest.main()
