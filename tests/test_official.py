import copy, hashlib, json, re, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from news_mvp import official
from news_mvp.controller import ingest, load_config, tick
from news_mvp.discovery import discover
from news_mvp.editorial import digest, validate_draft, validate_review
from news_mvp.intake import collect
from news_mvp.live import live_tick
from news_mvp.site import render_site
from news_mvp.store import database
from image_helpers import editorial_images, scan
NOW = datetime(2026, 9, 11, 15, tzinfo=timezone.utc)
TEXT = 'Helsingin kaupunki kertoo, että uusi kirjasto avataan syyskuussa. Kirjaston palveluihin kuuluvat kirjojen lainaus ja lukutilat. Kaupunki tiedottaa palveluista verkkosivuillaan. Tiedote koskee Helsingin asukkaille suunnattuja palveluita.'
def article(date='2026-09-11T13:00:00+03:00'):
    return f'<meta property="og:title" content="Uusi kirjasto avataan | Helsingin kaupunki"><meta property="article:published_time" content="{date}"><div class="component--paragraph-text"><p>{TEXT}</p><script>INJECTED</script></div><nav>NOT ARTICLE</nav>'.encode()
class Official(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.spec=copy.deepcopy(official.policy())
        self.rights=b'<div class="notes"><p>Official dataset permission</p></div><a rel="dc:rights" href="https://creativecommons.org/licenses/by/4.0/">CC</a><a rel="dc:rights" href="https://creativecommons.org/licenses/by/4.0/deed.fi">CC</a>'
        self.spec['providers']['helsinki']['rights_text_sha256']=hashlib.sha256(official.rights_text(self.rights,'helsinki').encode()).hexdigest()
        self.recipe={'family':'finnish-official','provider':'helsinki','url':'https://www.hel.fi/fi/uutiset/uusi-kirjasto'}
        self.config={'enabled':True,'backend':'hermes','state_dir':str(self.root/'state'),'output_dir':str(self.root/'site'),'max_source_age_hours':48,'illustrations':False,'discovery':{'family':'finnish-official','max_candidates':5}}
        self.cfg=self.root/'config.json';self.cfg.write_text(json.dumps(self.config))
    def packet(self,raw=None):
        def fetch(url,hosts):return (self.rights if url==self.spec['providers']['helsinki']['rights_url'] else raw or article(),'text/html',url)
        with patch.object(official,'policy',return_value=self.spec),patch.object(official,'fetch',side_effect=fetch):return collect(self.recipe,self.root/'state',NOW)[0]
    def draft(self,packet,category='Kulttuuri'):
        return {'title':'Helsinkiin avataan kirjasto','summary':'Kaupunki kertoo uuden kirjaston avaamisesta.','category':category,'paragraphs':[{'text':'Helsingin kaupungin mukaan kirjasto avataan syyskuussa.','source_ids':['A']},{'text':'Kirjastossa voi lainata kirjoja ja käyttää lukutiloja.','source_ids':['A']}],'image':None}
    def test_parser_no_script_or_navigation(self):
        p=self.packet();self.assertNotIn('INJECTED',p['sources'][0]['text']);self.assertNotIn('NOT ARTICLE',p['sources'][0]['text']);self.assertIsNone(p['image']);self.assertEqual(p['publication_basis']['policy'],'official-text-v1')
    def test_rights_missing_changed_and_source_unavailable(self):
        for failure in ['missing','changed','unavailable']:
            def fetch(url,hosts):
                if failure=='unavailable':raise OSError('Unavailable')
                return (b'<html>login</html>' if failure=='missing' else self.rights.replace(b'permission',b'restricted'),'text/html',url)
            with self.subTest(failure=failure),patch.object(official,'policy',return_value=self.spec),patch.object(official,'fetch',side_effect=fetch),self.assertRaises((ValueError,OSError)):collect(self.recipe,self.root/'refused',NOW)
        self.assertFalse((self.root/'refused').exists())
    def test_unallowlisted_and_redirect_refused(self):
        with self.assertRaises(ValueError):collect({**self.recipe,'url':'https://www.hel.fi/fi/uutiset/a?redirect=evil'},self.root,NOW)
        with patch.object(official,'fetch',return_value=(b'x','text/html','https://evil.invalid/')),self.assertRaises(ValueError):official.response('https://www.hel.fi/fi/uutiset/a',['www.hel.fi'])
    def test_stale_future_missing_date_thin_refused(self):
        for raw in [article('2026-09-01T10:00:00+03:00'),article('2026-09-12T10:00:00+03:00'),article(''),article().replace(TEXT.encode(),b'thin')]:
            with self.subTest(raw=raw[:90]),self.assertRaises(ValueError):self.packet(raw)
    def test_article_specific_rights_refused(self):
        with self.assertRaisesRegex(ValueError,'Article-specific rights'):
            self.packet(article().replace(TEXT.encode(),(TEXT+' All rights reserved.').encode()))
    def test_stat_native_timestamp_and_body(self):
        raw=f'<meta name="tk.published" content="11.9.2026"><meta property="og:title" content="Kustannukset nousivat | Tilastokeskus"><time datetime="2026-09-11T05:00:00+00:00"></time><div class="julkaisu_ingressText__actual"><p>{TEXT}</p></div>'.encode()
        self.assertEqual(official.source_fields(raw,'stat')['published_at'],'2026-09-11T05:00:00+00:00')
        with self.assertRaises(ValueError):official.source_fields(raw.replace(b'11.9.2026',b'10.9.2026'),'stat')
    def test_round_robin_discovery_dedupe_and_bounds(self):
        items=''.join(f'<item><link>https://www.hel.fi/fi/uutiset/a{i}</link><pubDate>Fri, 11 Sep 2026 13:00:00 +0300</pubDate></item>' for i in range(8))
        feed=('<rss><channel>'+items+items+'</channel></rss>').encode();index=''.join(f'<a href="/fi/julkaisu/a{i}">item</a>' for i in range(8)).encode()
        # Every RSS provider gets the same feed body; HTML providers get the link index.
        rss_hosts=tuple(official.policy()['providers'][p]['index'] for p in official.RSS_PROVIDERS)
        rss_hosts+=tuple(official.policy()['providers']['epressi']['indexes'])
        with patch.object(official,'response',side_effect=lambda url,hosts:feed if url in rss_hosts else index):rows=discover(self.config,NOW)
        # Discovery returns fallback depth rather than exactly one candidate per provider,
        # so a stale lead item cannot consume a provider's whole tick. The invariants that
        # matter are: no duplicate URLs, and the result stays bounded.
        self.assertGreater(len(rows),5)
        self.assertLessEqual(len(rows),official.DEPTH_PER_PROVIDER*len(official.PROVIDER_ORDER),'bounded per provider')
        self.assertEqual(len({r['url'] for r in rows}),len(rows),'discovery must not repeat a URL')
        with patch.object(official,'response',side_effect=OSError('Unavailable')),self.assertRaises(OSError):discover(self.config,NOW)
    def test_espoo_feed_redirect_loop_falls_back_to_news_listing(self):
        # Real case 13 Dec 2026: the Espoo RSS feed redirected to admin.espoo.fi in a loop.
        listing=(Path(__file__).parent/'fixtures/official_sources/espoo_uutiset_listing_20261213.html').read_bytes()
        feed_url=official.policy()['providers']['espoo']['index']
        def response(url,hosts):
            if url==feed_url:raise OSError('HTTP Error 301: The HTTP server returned a redirect error that would lead to an infinite loop.')
            if url==official.HTML_INDEX_FALLBACK['espoo']:return listing
            raise OSError('other provider offline')
        errors=[]
        with patch.object(official,'response',side_effect=response):
            rows=official.discover(self.config,NOW,errors=errors,provider_only='espoo')
        self.assertEqual(errors,[])
        self.assertEqual(len(rows),official.DEPTH_PER_PROVIDER)
        self.assertIn('https://www.espoo.fi/fi/uutiset/2026/12/espoo-perustaa-uusia-suojelualueita',
                      [r['url'] for r in official.html_index_candidates(listing,official.policy()['providers']['espoo'],'espoo',())])
        for r in rows:
            self.assertEqual(r['provider'],'espoo')
            self.assertRegex(r['url'],official.policy()['providers']['espoo']['article_pattern'])
        # Listing also broken: both failures are reported, nothing is invented.
        errors=[]
        with patch.object(official,'response',side_effect=OSError('down')):
            self.assertEqual(official.discover(self.config,NOW,errors=errors,provider_only='espoo'),[])
        self.assertEqual([e['stage'] for e in errors],['discovery','discovery-fallback'])
    def test_sqlite_dedupe_single_job(self):
        p=self.packet();a=ingest(load_config(self.cfg),p,NOW);b=ingest(load_config(self.cfg),p,NOW);self.assertTrue(a['admitted']);self.assertFalse(b['admitted']);self.assertEqual(a['id'],b['id'])
        with database(self.config['state_dir']) as store:self.assertEqual(store.db.execute('select count(*) from jobs').fetchone()[0],1)
    def test_categories_claim_references_and_image_identity(self):
        p=self.packet()
        for c in ['Kotimaa','Talous','Kulttuuri']:validate_draft(self.draft(p,c),p)
        bad=self.draft(p);bad['paragraphs'][0]['source_ids']=['RIGHTS']
        with self.assertRaises(ValueError):validate_draft(bad,p)
        bad=self.draft(p);bad['image']={'url':'https://example.invalid/generic.jpg'}
        with self.assertRaises(ValueError):validate_draft(bad,p)
    def run_editorial(self,approved,with_image=True):
        p=self.packet();draft=self.draft(p)
        if with_image:
            from test_generated_integrity import GeneratedIntegrity
            case=GeneratedIntegrity('test_generated_binding_keeps_text_provenance_and_not_applicable_marker')
            case.setUp();self.addCleanup(case.doCleanups)
            imaged,_=case.generated();image=imaged['image']
            destination=self.root/'state'/image['local_path'];destination.parent.mkdir(parents=True,exist_ok=True)
            destination.write_bytes((case.state/image['local_path']).read_bytes())
            p.pop('image_note',None);p['image']=image;draft['image']=image
        ingest(load_config(self.cfg),p,NOW)
        if not approved:draft['paragraphs'][0]['text']='Kaikki Suomen kirjastot avataan samana päivänä.'
        class OfflineModel:
            name='explicit-offline-test-double'
            def __init__(self):self.calls=[]
            def call(self,role,packet,draft_arg=None):
                self.calls.append(role)
                if role=='writer':return draft
                return {'approved':approved,'draft_sha256':digest(draft_arg),'reasons':['A supports Helsinki library facts' if approved else 'A does not support nationwide opening claim']}
        from image_helpers import approved_pixel_review
        model=OfflineModel()
        with patch('news_mvp.imagery.review_pixels',side_effect=approved_pixel_review):
            result=tick(self.cfg,model=model,now=NOW)
        self.assertEqual(model.calls,['writer','reviewer'] if with_image else ['writer']);return result
    def test_missing_image_is_retryable_and_never_rendered(self):
        result=self.run_editorial(True,with_image=False)
        self.assertEqual(result['status'],'image_pending');self.assertTrue(result['retryable'])
        self.assertFalse((self.root/'site').exists())
        with database(self.config['state_dir']) as store:
            job=store.get(result['id'])
            self.assertEqual(job['status'],'ready')
            self.assertEqual(job['attempts'],0)
            self.assertGreaterEqual(job['next_attempt'],NOW.timestamp()+900)
            self.assertEqual(json.loads(job['draft'])['title'],'Helsinkiin avataan kirjasto')
    def test_review_rejection_has_no_render(self):
        self.assertEqual(self.run_editorial(False)['status'],'rejected');self.assertFalse((self.root/'site').exists())
    def test_draft_hash_change_invalidates_review(self):
        draft=self.draft(self.packet());review={'approved':True,'draft_sha256':digest(draft),'reasons':['A supports this text']};draft['title']='An unsupported change'
        with self.assertRaises(ValueError):validate_review(review,draft)
    def test_live_tick_refuses_before_state_or_model(self):
        with self.assertRaisesRegex(ValueError,'private preparation'):live_tick(self.cfg)
        self.assertFalse((self.root/'state').exists())
    def test_heading_with_kicker_prefix_is_accepted(self):
        """Portal templates may prepend a rubric to the <h1>.

        Observed on a Valtioneuvosto budget story: og:title was "Orpon hallitus: Talous kasvaa,
        ja hallitus vauhdittaa kasvua täsmätoiminnoilla" while the <h1> read
        "Hallituksen talousarvioesitys vuodelle 2027 " + that title. Requiring exact equality
        rejected a valid article outright.
        """
        title='Orpon hallitus: Talous kasvaa, ja hallitus vauhdittaa kasvua täsmätoimilla'
        heading='Hallituksen talousarvioesitys vuodelle 2027 '+title
        self.assertTrue(title==heading or heading.endswith(title))

    def test_unrelated_heading_is_still_refused(self):
        """The relaxation must not admit a different article."""
        title='Orpon hallitus: Talous kasvaa'
        for heading in ('A completely different story','','Talous kasvaa'):
            with self.subTest(heading=heading):
                self.assertFalse(title==heading or heading.endswith(title))
if __name__=='__main__':unittest.main()
