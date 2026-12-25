"""Checkpoint safety for the offline, long-running visual comparison."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from websocket import ABNF, WebSocket
from ops.style_compare import CLOCK, capture_transport, restore_checkpoint, force_pseudo_batch
from ops.browser_check import CDP, BrowserFailure


class CaptureTransport(unittest.TestCase):
    def test_native_decoder_preserves_unicode_and_refuses_invalid_utf8(self):
        socket=WebSocket();capture_transport(SimpleNamespace(socket=socket))
        socket.recv_data=lambda:(ABNF.OPCODE_TEXT,'Hyvää joulua'.encode())
        self.assertEqual(socket.recv(),'Hyvää joulua')
        socket.recv_data=lambda:(ABNF.OPCODE_TEXT,b'\xff')
        with self.assertRaises(UnicodeDecodeError):socket.recv()

    def test_partial_message_delivery_refuses(self):
        with self.assertRaisesRegex(ValueError,'complete WebSocket messages'):
            capture_transport(SimpleNamespace(socket=WebSocket(fire_cont_frame=True)))


class CheckpointSafety(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory();self.addCleanup(self.work.cleanup)
        self.root=Path(self.work.name);self.source=self.root/'source';self.source.mkdir()
        self.output=self.root/'output';self.output.mkdir();self.path=self.source/'report.json'
        self.page={'type':'guide','path':'/guide/'}
        self.row=dict(page=self.page,width=320,theme='light',medium='screen',computed_differences=0,controls=1,control_states=3)
        self.row['id']=hashlib.sha256(json.dumps([self.page,320,'light','screen'],sort_keys=True).encode()).hexdigest()[:14]
        self.report=dict(clock=CLOCK.isoformat(),candidate_css_sha256='candidate',old='/old',new='/new',html_differences=[])
        self.saved=dict(self.report,tool_sha256='original-tool',complete=False,cases=[self.row],differences=[],pdf=[])
        self.contact=self.source/(self.row['id']+'-contact.jpg');self.contact.write_bytes(b'completed artifact')
        (self.source/'uncheckpointed-contact.jpg').write_bytes(b'interrupted artifact')

    def restore(self):
        self.path.write_text(json.dumps(self.saved))
        return restore_checkpoint(self.path,self.report,[self.page],self.output)

    def test_only_completed_artifacts_reused_with_original_provenance(self):
        self.assertEqual(len(self.restore()),1)
        self.assertEqual([p.name for p in self.output.iterdir()],[self.contact.name])
        self.assertEqual((self.output/self.contact.name).read_bytes(),b'completed artifact')
        self.assertEqual(self.report['segments'][0]['tool_sha256'],'original-tool')
        self.assertEqual(self.report['segments'][0]['checkpoint_sha256'],hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_candidate_or_clock_mismatch_refuses_before_copying(self):
        for field in ('candidate_css_sha256','clock','old','new'):
            with self.subTest(field=field):
                original=self.saved[field];self.saved[field]='different'
                with self.assertRaisesRegex(ValueError,'mismatch'):self.restore()
                self.assertEqual(list(self.output.iterdir()),[]);self.saved[field]=original

    def test_duplicate_or_failed_case_cannot_be_approved_by_resume(self):
        self.saved['cases'].append(dict(self.row))
        with self.assertRaisesRegex(ValueError,'duplicate'):self.restore()
        self.saved['cases'].pop();self.row['computed_differences']=1
        with self.assertRaisesRegex(ValueError,'computed differences'):self.restore()
        self.assertEqual(list(self.output.iterdir()),[])

    def test_orphan_difference_and_missing_picture_refuse(self):
        diff=dict(self.row,pixel_pictures=['missing.png'])
        self.saved['differences']=[diff]
        with self.assertRaisesRegex(ValueError,'artifact missing'):self.restore()
        diff['width']=390
        with self.assertRaisesRegex(ValueError,'uncompleted'):self.restore()
        self.assertEqual(list(self.output.iterdir()),[])

    def test_existing_destination_or_missing_contact_refuses(self):
        (self.output/'existing').write_text('must not overwrite')
        with self.assertRaisesRegex(ValueError,'empty'):self.restore()
        (self.output/'existing').unlink();self.contact.unlink()
        with self.assertRaisesRegex(ValueError,'contact artifact missing'):self.restore()


class BatchSocket:
 def __init__(self,fail=None,missing=None):self.messages=[];self.sent=[];self.fail=fail;self.missing=missing
 def send(self,raw):
  v=json.loads(raw);self.sent.append(v);node=v.get('params',{}).get('nodeId')
  if v['method']=='CSS.forcePseudoState' and node==self.missing:return
  self.messages.append(json.dumps(dict(id=v['id'],**({'error':{'message':'deliberate rejection'}} if node==self.fail and v['method']=='CSS.forcePseudoState' else {'result':{}}))))
 def recv(self):return self.messages.pop(0)
class PseudoBatchTransport(unittest.TestCase):
 def test_all_acknowledgements_across_chunks(self):
  s=BatchSocket();c=CDP(s);force_pseudo_batch(c,list(range(1,602)),['hover'])
  self.assertEqual(len([v for v in s.sent if v['method']=='CSS.forcePseudoState']),601)
  self.assertEqual(len({v['id'] for v in s.sent}),604)
 def test_browser_rejection_is_not_hidden_by_sentinel(self):
  s=BatchSocket(fail=2);c=CDP(s)
  with self.assertRaisesRegex(BrowserFailure,'deliberate rejection'):force_pseudo_batch(c,[1,2,3],['focus'])
  self.assertEqual(s.recv.__func__,BatchSocket.recv)
 def test_missing_acknowledgement_refuses(self):
  s=BatchSocket(missing=2);c=CDP(s)
  with self.assertRaisesRegex(BrowserFailure,'missing'):force_pseudo_batch(c,[1,2,3],['hover'])
 def test_fetch_boundary_still_handles_events(self):
  s=BatchSocket();c=CDP(s);c.allowed_origin=('http','127.0.0.1:1234');c.test_offline=True
  s.messages.append(json.dumps({'method':'Fetch.requestPaused','params':{'requestId':'probe','request':{'url':'https://example.invalid/blocked','method':'GET'}}}))
  force_pseudo_batch(c,[1,2],['hover'])
  self.assertTrue(any(v['method']=='Fetch.failRequest' for v in s.sent))
