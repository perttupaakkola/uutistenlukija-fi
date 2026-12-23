"""Exercise the browser measurements in the real installed headless Chromium."""
from pathlib import Path
import tempfile
import unittest

from ops.browser_check import CHROMIUM, METRICS, BrowserFailure, browser, check_metrics, guard_requests, serve, wait_for


@unittest.skipUnless(CHROMIUM.is_file(),'installed Chromium is required')
class ChromiumGates(unittest.TestCase):
    def test_real_runtime_overflow_background_and_broken_image_failures(self):
        cases = (
            ('script errors', '<script>throw new Error("rehearsal injected error")</script>', ''),
            ('sideways overflow', '<div style="width:1800px">wide</div>', ''),
            ('background is not white', '<p>dark</p>', 'body{background:rgb(16,18,20)!important}'),
            ('broken images', '<img src="/not-present.jpg">', ''),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with serve(root) as origin, browser() as b:
                b.call('Emulation.setDeviceMetricsOverride',{'width':390,'height':900,'deviceScaleFactor':1,'mobile':False})
                for index,(reason,body,style) in enumerate(cases):
                    path=root/f'case-{index}.html'
                    path.write_text('<!doctype html><meta charset="utf-8"><style>html,body{background:white}'+
                                    style+'</style><main>'+body+'</main>')
                    b.errors.clear()
                    url=origin+'/'+path.name
                    b.call('Page.navigate',{'url':url})
                    wait_for(b,"document.readyState==='complete'&&location.href==="+__import__('json').dumps(url),'fixture did not load')
                    metrics=b.evaluate(METRICS)
                    with self.subTest(reason=reason), self.assertRaisesRegex(BrowserFailure,reason):
                        check_metrics(metrics,b.errors,path.name)

    def test_browser_blocks_write_requests_before_the_server_receives_them(self):
        from ops.browser_check import QuietHandler
        from unittest.mock import patch
        posts=[]
        def post(handler):
            posts.append(handler.path)
            handler.send_error(500)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'index.html').write_text('<main>read only</main>')
            with patch.object(QuietHandler,'do_POST',post,create=True), serve(root) as origin, browser() as b:
                guard_requests(b,origin)
                b.call('Page.navigate',{'url':origin+'/'})
                wait_for(b,"document.readyState==='complete'&&location.origin==="+__import__('json').dumps(origin),'fixture did not load')
                result=b.evaluate("fetch('/must-not-write',{method:'POST',body:'blocked'}).then(()=> 'escaped').catch(()=> 'blocked')")
                self.assertEqual(result,'blocked')
                self.assertEqual(posts,[])


if __name__=='__main__':
    unittest.main()
