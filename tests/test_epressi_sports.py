"""Captured releases, provider boundary, conservative news gate and admission cap."""
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from news_mvp import official, selection, consequence
from news_mvp.editorial import digest
from news_mvp.official_additional import (_epressi_parts, press_wire_publisher_allowed,
                                         sports_news_rejection)

ROOT = Path(__file__).parent/'fixtures/epressi_sports'
NOW = datetime(2026,12,23,tzinfo=timezone.utc)


class SportsSources(unittest.TestCase):
    def test_all_captured_releases_keep_the_recorded_decision(self):
        rows=json.loads((ROOT/'captures.json').read_text())
        self.assertGreaterEqual(len(rows),30)
        verified=set()
        for row in rows:
            raw=gzip.decompress((ROOT/row['file']).read_bytes())
            self.assertEqual(hashlib.sha256(raw).hexdigest(),row['sha256'])
            with self.subTest(url=row['url']):
                if row['allowed']:
                    fields,_,publisher,reason=_epressi_parts(raw,row['url'],NOW)
                    self.assertEqual(publisher,row['publisher']);verified.add(publisher)
                    self.assertTrue(fields['publisher'].endswith(' / ePressi'))
                else:
                    with self.assertRaisesRegex(ValueError,__import__('re').escape(row['reason'])):
                        _epressi_parts(raw,row['url'],NOW)
        self.assertIn('Suomen Uimaliitto',verified)
        self.assertIn('Ski Sport Finland ry',verified)

    def test_exact_federations_apply_to_epressi_only(self):
        spec=official.policy()['providers']['epressi']
        for name in spec['sports_federations']:
            self.assertTrue(press_wire_publisher_allowed(name,spec,provider='epressi')[0])
            self.assertFalse(press_wire_publisher_allowed(name,spec,provider='sttinfo')[0])
            self.assertFalse(press_wire_publisher_allowed(name)[0])
        for name in ['Suomen Urheiluliitto ry','Suomen Uimaliitto Oy','Suomen Uimaliiton säätiö',
                     'Suomen Uimaliitto / seura','Suomen Uimaliitto fanit','Uinti Turku',
                     'Liiga','Olympiarahasto','Urheilun Koti','HJK Oy']:
            self.assertFalse(press_wire_publisher_allowed(name,spec,provider='epressi')[0],name)

    def test_marketing_previews_and_extra_athlete_data_fail_closed(self):
        for title,body in [
            ('Mediakutsu: MM-kisat','Suomen ennätys'),
            ('Suomen ennätys rikkoutui','Pääyhteistyökumppani julkistettiin.'),
            ('Suomen ennätys rikkoutui','Osta liput kilpailuun.'),
            ('Suomen ennätys rikkoutui','Ilmoittaudu kurssille.'),
            ('Suomen ennätys rikkoutui','Liity jäseneksi.'),
            ('Suomen ennätys rikkoutui','Rahankeräys alkaa.'),
            ('Suomen ennätys rikkoutui','Juniorin syntymäaika ja kotiosoite.'),
            ('Suomen ennätys rikkoutui','Urheilijan diagnoosi paljastettiin.'),
            ('Maailmancup jatkuu huomenna','Suomalaiset osallistuvat.'),
            ('Aaro voittoihin kyläkilpailussa','Paikalliset tulokset.')]:
            self.assertIsNotNone(sports_news_rejection(title,body),(title,body))
        self.assertIsNone(sports_news_rejection('Nuorten Suomen ennätys rikkoutui',
            'Nimi, kilpailusarja ja aika 50,82.'))

    def packet(self,publisher='Suomen Uimaliitto',provider='epressi'):
        source=dict(id='A',url='https://www.epressi.com/tiedotteet/urheilu/tulos.html',
            title='Suomen ennätys rikkoutui SM-uinneissa',publisher=publisher+' / ePressi',
            text='Uimari voitti mestaruuden ajalla 50,82. Suomen ennätys parani.',
            published_at=NOW.isoformat())
        return dict(fixture=False,sources=[source],story_key='url:'+source['url'],
            publication_basis=dict(provider=provider,policy='official-text-v1',
                source_sha256='a'*64,source_fields_sha256=digest(source)))

    def test_sports_are_scored_normally_and_stronger_domestic_or_economy_wins(self):
        sports=self.packet()
        with patch.object(consequence,'evidence',return_value=True):
            decision=consequence.assess(sports,NOW)
        self.assertTrue(decision.eligible);self.assertEqual(decision.total,5)
        domestic=self.packet('Tampereen kaupunki')
        rows=[(SimpleNamespace(total=5,pressure=(1,"")),sports,'s','s'),(SimpleNamespace(total=6,pressure=(1,"")),domestic,'d','d')]
        self.assertEqual(selection.rank(rows)[0][2],'d')
        rows[1]=(SimpleNamespace(total=5,pressure=(1,"")),domestic,'d','d')
        self.assertEqual(selection.rank(rows)[0][2],'d')
        sports['sources'][0]['text']+=' Sponsoriyhteistyö alkaa.'
        with patch.object(consequence,'evidence',return_value=True):
            self.assertFalse(consequence.assess(sports,NOW).eligible)

    def test_daily_cap_counts_failures_retries_and_midnight_but_not_other_wires(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (created_at TEXT,packet TEXT)');store=SimpleNamespace(db=db)
        packet=self.packet();now=NOW.timestamp()
        self.assertTrue(selection.available_today(store, 'sports', packet,now))
        db.execute('INSERT INTO jobs VALUES (?,?)',('2026-12-22T23:59:00+00:00',json.dumps(packet)))
        self.assertFalse(selection.available_today(store, 'sports', packet,now))
        self.assertTrue(selection.available_today(store, 'sports', self.packet(provider='sttinfo'),now))
        self.assertTrue(selection.available_today(store, 'sports', packet,now+86400))
        db.execute('DELETE FROM jobs');packet['fixture']=True
        db.execute('INSERT INTO jobs VALUES (?,?)',(NOW.isoformat(),json.dumps(packet)))
        self.assertTrue(selection.available_today(store, 'sports', self.packet(),now))

    def test_controller_rechecks_the_sports_cap_and_idempotent_retry(self):
        from news_mvp.controller import ingest
        rows=json.loads((ROOT/'captures.json').read_text())
        fresh=[r for r in rows if r['allowed'] and any(token in r['url'] for token in
               ['kolme-nyrkkeilijaa','eduard-hallberg-nousi-alta-badian'])]
        self.assertEqual(len(fresh),2)
        with tempfile.TemporaryDirectory() as state:
            packets=[]
            for row in fresh:
                recipe=dict(family='finnish-official',provider='epressi',url=row['url'],
                            _source_raw=gzip.decompress((ROOT/row['file']).read_bytes()))
                packet,_=official.collect(recipe,Path(state),NOW)
                self.assertIsNone(packet['image']);packets.append(packet)
            config=dict(state_dir=state,backend='hermes',max_source_age_hours=48)
            self.assertTrue(ingest(config,packets[0],now=NOW)['admitted'])
            self.assertFalse(ingest(config,packets[0],now=NOW)['admitted'])
            with self.assertRaisesRegex(ValueError,'Sports daily admission limit'):
                ingest(config,packets[1],now=NOW)
