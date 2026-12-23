"""The two structured alert providers skip every imagery call with the global opt-in off."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from news_mvp import controller, data_sources, imagery, site, seo, text_only
from news_mvp.editorial import digest
from news_mvp.release_contract import media, check_article, receipt_media, verify_intake
from news_mvp.publish import _require_text_only_config
from news_mvp.store import database
from test_text_only_publication import Reviewer
from test_data_sources import FIXTURES, FMI_NOW, TRAFFIC_NOW


class AlertTextOnly(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.state=self.root/'state';self.cfg=self.root/'config.json'
        self.config=dict(enabled=True,backend='hermes',state_dir=str(self.state),
            output_dir=str(self.root/'site'),max_attempts=3,retry_seconds=60,max_source_age_hours=48,
            editorial_timeout_seconds=300,allow_text_only=False,illustrations=True,source_recipes=[])
        self.cfg.write_text(json.dumps(self.config))

    def collect(self,provider):
        fmi=provider==data_sources.FMI
        raw=(FIXTURES/('fmi_warnings_atom.xml' if fmi else 'fintraffic_messages.json')).read_bytes()
        if fmi:
            raw=raw.replace(b'>Moderate<',b'>Severe<')
        rights=(FIXTURES/('fmi_rights.html' if fmi else 'fintraffic_rights.html')).read_bytes()
        now=FMI_NOW if fmi else TRAFFIC_NOW
        with patch.object(data_sources,'EXCLUDE_YELLOW_SEA_WIND',False),patch.object(data_sources,'fetch_source',return_value=raw):
            recipe=data_sources.discover_family(provider,now)[0]
        with patch.object(data_sources,'fetch_source',return_value=rights):
            packet,_=data_sources.collect(recipe,self.state,now)
        draft=dict(title='Merellä tuulee voimakkaasti sunnuntaina' if fmi else 'Tie on suljettu liikenteeltä onnettomuuden vuoksi',
            summary='Viranomaisen tiedote kertoo alueesta ja ilmoitetusta voimassaoloajasta.',category='Kotimaa',
            paragraphs=[dict(text='Tiedote koskee lähteessä ilmoitettua aluetta.',source_ids=['A']),
                        dict(text='Tiedotteen ajat esitetään Suomen ajassa.',source_ids=['A'])],image=None)
        return packet,draft,now

    def test_only_explicit_alert_provider_ids_enable_image_free_publication(self):
        config=dict(allow_text_only=False)
        for provider in ('fmi-warnings','fintraffic-traffic','stat','helsinki','nasa-modis','fintraffic','unknown'):
            packet=dict(fixture=False,image=None,publication_basis=dict(provider=provider))
            self.assertEqual(text_only.enabled(config,packet),provider in text_only.IMAGE_FREE_PROVIDERS)
            if provider in text_only.IMAGE_FREE_PROVIDERS:
                for key in ('fixture','private_only','historical_experiment'):
                    self.assertFalse(text_only.enabled(config,{**packet,key:True}))
        self.assertFalse(text_only.enabled(config))

    def test_both_providers_skip_classification_search_generation_and_survive_revision(self):
        for provider in text_only.IMAGE_FREE_PROVIDERS:
            with self.subTest(provider=provider):
                packet,draft,now=self.collect(provider);model=Reviewer(draft,'revise','approve')
                with database(self.state) as store:
                    identifier,_=store.admit(packet,now.isoformat())
                    with patch.object(controller,'database',return_value=nullcontext(store)), \
                            patch.object(controller,'render_site',return_value=1), \
                            patch.object(controller,'article_first_image') as image_path, \
                            patch.object(imagery,'classify_draft') as classify, \
                            patch.object(imagery,'build_image') as generate:
                        result=controller.tick(self.cfg,model,now,target_job_id=identifier)
                    self.assertEqual(result['status'],'rendered')
                    image_path.assert_not_called();classify.assert_not_called();generate.assert_not_called()
                    row=store.get(identifier);p,d,r=[json.loads(row[k]) for k in ('packet','draft','review')]
                    self.assertEqual(p,packet);self.assertIsNone(d['image'])
                    self.assertEqual(r['publication_variant'],text_only.VARIANT)
                    self.assertFalse(controller.has_missing_images(store))
                    verify_intake(p,self.state)
                    _require_text_only_config(self.cfg,self.state,p)
                    store.mark_rendered([identifier])

    def test_public_article_listing_feed_jsonld_and_default_social_preview(self):
        packet,draft,now=self.collect(data_sources.FINTRAFFIC)
        draft['publication_variant']=text_only.variant(packet)
        review=Reviewer(draft).call('reviewer',packet,draft)
        row=dict(id=digest(packet['story_key']),created_at=now.isoformat(),status='rendered',
                 packet=json.dumps(packet),draft=json.dumps(draft),review=json.dumps(review))
        class Archive:
            def articles(self):return [row]
            def mark_rendered(self,ids):pass
        with patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
            clock.now.return_value = now
            site.render_site(Archive(),self.root/'site',self.state,public=True)
        path=self.root/'site'/site.article_path(row)/'index.html';html=path.read_text()
        check_article(html,packet,draft)
        self.assertNotIn('<figure',html);self.assertNotIn('Ei kuvaa:',html)
        self.assertIn(f'<meta property="og:image" content="{seo.DEFAULT_PREVIEW_IMAGE}">',html)
        self.assertIn('summary_large_image',html)
        self.assertNotIn('"image":[',html)
        home=(self.root/'site/index.html').read_text();self.assertIn(draft['title'],home)
        self.assertIn(seo.DEFAULT_PREVIEW_IMAGE,home)
        feed=(self.root/'site/rss.xml').read_text();self.assertIn(draft['title'],feed)
        self.assertNotIn('<enclosure',feed)
        with self.assertRaises(ValueError):
            check_article(html.replace(seo.DEFAULT_PREVIEW_IMAGE,'https://example.org/picture.jpg'),packet,draft)
        with self.assertRaises(ValueError):
            check_article(html.replace('<article ', '<img src="https://example.org/picture.jpg"><article ',1),packet,draft)


if __name__=='__main__':unittest.main()
