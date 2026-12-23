"""Snapshots preserve the metadata main uses for durable published addresses."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import Mock
from news_mvp import addresses
from news_mvp.site import article_path
from ops import rehearse
from ops.rehearsal_worker import browser_article_path


class SnapshotRoutes(unittest.TestCase):
    def test_snapshot_preserves_route_migration_mtimes_and_versioned_binary_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir();target=Path(tmp)/'snapshot'
            identifier='a'*64
            with sqlite3.connect(source/'jobs.sqlite') as db:
                db.execute('create table jobs(id,status)');db.execute("insert into jobs values(?,'rendered')",(identifier,))
                db.execute('create table publications(job_id,status)');db.execute("insert into publications values(?,'deployed')",(identifier,))
            (source/'steady-state-policy.json').write_text('{}')
            pages=[]
            for name,stamp in (('kept-address',2_000_000_000_000),('old-address',1_000_000_000_000)):
                relative=f'uutiset/{name}-{identifier[:12]}/';page=source/'live-site'/relative/'index.html';page.parent.mkdir(parents=True)
                page.write_text('<link rel="canonical" href="https://uutistenlukija.fi/'+relative+'">')
                os.utime(page,ns=(stamp,stamp));pages.append(page)
            asset=source/'live-site/mvp-assets/versioned/0123456789ab/font.woff2';asset.parent.mkdir(parents=True);asset.write_bytes(b'cached font bytes')
            rehearse.snapshot(source,target)
            for page in pages:
                copied=target/'live-site'/page.relative_to(source/'live-site')
                self.assertEqual(copied.stat().st_mtime_ns,page.stat().st_mtime_ns)
            copied=target/'live-site'/asset.relative_to(source/'live-site')
            self.assertEqual(copied.read_bytes(),asset.read_bytes());self.assertFalse(copied.is_symlink())
            with sqlite3.connect(target/'jobs.sqlite') as db:
                store=types.SimpleNamespace(db=db)
                addresses.initialize(store,target)
                self.assertEqual(store.addresses[identifier],f'uutiset/kept-address-{identifier[:12]}/')

    def test_address_table_fences_snapshot_consistency_without_restarting_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table jobs(id,status)');db.execute('create table article_addresses(job_id,path)')
            before=rehearse.capture_fingerprint(state);activation=rehearse.fingerprint(state)
            with sqlite3.connect(state/'jobs.sqlite') as db:db.execute("insert into article_addresses values('a','uutiset/kept-a/')")
            self.assertNotEqual(before,rehearse.capture_fingerprint(state))
            self.assertEqual(activation,rehearse.fingerprint(state))

    def test_browser_inventory_keeps_published_address_separate_from_changed_title(self):
        job=addresses.AddressedJob(id='a'*64,draft=json.dumps({'title':'New headline'}))
        job.published_path='uutiset/original-address-aaaaaaaaaaaa/'
        store=Mock();store.get.return_value=job
        self.assertEqual(browser_article_path(store,{'id':job['id']},article_path),job.published_path)
        self.assertNotEqual(article_path(dict(job)),job.published_path)
