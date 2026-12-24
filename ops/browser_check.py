"""Chromium/CDP page gate, used for both rehearsal bundles and live readback."""
from contextlib import contextmanager
from functools import partial
import http.server
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit

CHROMIUM = Path('/home/pertt/.hermes/tools/chromium-1254/chrome-linux64/chrome')
# Chromium otherwise keeps a whole process alive for each of the last pages it left, so that Back is
# instant. A check visits hundreds of pages: on 24 December 2026 that held 3 GB and filled the server's
# fast swap. Every page that is left must be let go.
ONE_PAGE_AT_A_TIME = '--disable-features=BackForwardCache'
IMAGE_HOSTS = frozenset(('images.unsplash.com', 'images.pexels.com', 'upload.wikimedia.org'))


class BrowserFailure(RuntimeError):
    pass


class CDP:
    def __init__(self, socket):
        self.socket, self.serial, self.errors = socket, 0, []
        self.responses = []
        self.allowed_origin = None
        self.boundary_serial = 0
        self.test_offline = False

    def call(self, method, params=None):
        self.serial += 1
        serial = self.serial
        self.socket.send(json.dumps({'id': serial, 'method': method, 'params': params or {}}))
        while True:
            message = json.loads(self.socket.recv())
            if message.get('method') == 'Fetch.requestPaused':
                request = message['params']['request']
                parsed = urlsplit(request['url'])
                allowed = (request['method'] in ('GET', 'HEAD') and (
                    (parsed.scheme, parsed.netloc) == self.allowed_origin or
                    (not self.test_offline and message['params'].get('resourceType') == 'Image' and parsed.scheme == 'https'
                     and parsed.netloc in IMAGE_HOSTS)))
                self.boundary_serial -= 1
                method = 'Fetch.continueRequest' if allowed else 'Fetch.failRequest'
                args = {'requestId': message['params']['requestId']}
                if not allowed:
                    args['errorReason'] = 'BlockedByClient'
                self.socket.send(json.dumps({'id': self.boundary_serial, 'method': method, 'params': args}))
            if message.get('method') == 'Runtime.exceptionThrown':
                self.errors.append(message['params']['exceptionDetails'])
            if message.get('method') == 'Runtime.consoleAPICalled' and message['params']['type'] == 'error':
                self.errors.append(message['params'])
            if message.get('method') == 'Network.responseReceived' and message['params'].get('type') == 'Document':
                self.responses.append(message['params']['response'])
            if message.get('id') == serial:
                if 'error' in message:
                    raise BrowserFailure(method + ': ' + json.dumps(message['error']))
                return message.get('result', {})

    def evaluate(self, expression):
        result = self.call('Runtime.evaluate', {'expression': expression, 'returnByValue': True,
                                               'awaitPromise': True})
        if 'exceptionDetails' in result:
            raise BrowserFailure('script: ' + json.dumps(result['exceptionDetails']))
        return result.get('result', {}).get('value')


@contextmanager
def browser(chromium=None):
    import websocket
    with tempfile.TemporaryDirectory(prefix='uutis-chromium-') as profile:
        boundary = None
        child_setup = None
        process_marker = Path(profile) / '.uut-test-process-group'
        registered_port = None
        if os.environ.get('UUT_TEST_RUNTIME') == '1':
            import uut_browser_boundary as boundary
            import ctypes, resource
            libc = ctypes.CDLL(None)
            hard = resource.getrlimit(resource.RLIMIT_AS)[1]
            parent_pid = os.getpid()
            def child_setup():
                # Chromium reserves large virtual ranges; its resident working
                # set stays inside the test budget. Python remains capped.
                resource.setrlimit(resource.RLIMIT_AS, (hard, hard))
                if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent_pid:
                    os._exit(1)
        diagnostics = tempfile.TemporaryFile()
        child_env = dict(os.environ)
        if boundary:
            # Chromium's singleton UNIX socket has a 108-byte pathname limit.
            # Keep its native socket directory short; profile/HOME stay private.
            child_env['TMPDIR'] = '/tmp'
        proc = subprocess.Popen([str(chromium or CHROMIUM), '--headless=new', '--no-sandbox',
                                 '--disable-dev-shm-usage', '--disable-gpu', '--no-first-run',
                                 '--disable-background-networking', '--disable-component-update',
                                 '--disk-cache-size=1048576', '--media-cache-size=1048576', ONE_PAGE_AT_A_TIME,
                                 '--remote-debugging-port=0', '--remote-allow-origins=http://localhost',
                                 '--user-data-dir=' + profile, 'about:blank'],
                                stdout=subprocess.DEVNULL, stderr=diagnostics,
                                start_new_session=True, preexec_fn=child_setup, env=child_env)
        if boundary:
            temporary = process_marker.with_suffix('.tmp')
            temporary.write_text(str(proc.pid)); temporary.replace(process_marker)
        connection = None
        try:
            marker = Path(profile) / 'DevToolsActivePort'
            deadline = time.monotonic() + 20
            while not marker.is_file():
                if proc.poll() is not None or time.monotonic() > deadline:
                    diagnostics.seek(0)
                    raise BrowserFailure('Chromium did not start: ' + diagnostics.read().decode(errors='replace')[:1500])
                time.sleep(.1)
            port = marker.read_text().splitlines()[0]
            if boundary:
                registered_port = boundary.register_browser(int(port), proc, profile)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open('http://127.0.0.1:' + port + '/json', timeout=10) as response:
                target = next(t for t in json.load(response) if t['type'] == 'page')
            connection = websocket.create_connection(target['webSocketDebuggerUrl'], timeout=30,
                                                     origin='http://localhost', http_proxy_host=None,
                                                     http_no_proxy=['127.0.0.1', '::1', 'localhost'])
            cdp = CDP(connection)
            cdp.test_offline = boundary is not None
            cdp.call('Runtime.enable')
            cdp.call('Page.enable')
            cdp.call('Network.enable')
            if boundary:
                origins = boundary.origins()
                if len(origins) != 1:
                    raise BrowserFailure('test browser requires one private fixture server')
                guard_requests(cdp, origins[0])
            # Analytics has no consent in the test. Block all third-party calls
            # for local bundles; same-origin application data remains available.
            yield cdp
        finally:
            if connection:
                connection.close()
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL); proc.wait()
            # Chromium can exit before its renderer/cache children. Kill the
            # private process group before TemporaryDirectory removes the profile.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            diagnostics.close()
            process_marker.unlink(missing_ok=True)
            if boundary and registered_port is not None:
                boundary.unregister(registered_port)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve(root):
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(root)))
    boundary = None
    if os.environ.get('UUT_TEST_RUNTIME') == '1':
        import uut_browser_boundary as boundary
        boundary.register_server(server)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield 'http://127.0.0.1:' + str(server.server_port)
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)
        if boundary:
            boundary.unregister(server.server_port)


METRICS = r"""(async () => {
  document.querySelectorAll('img').forEach(i => {i.loading='eager';});
  await Promise.race([Promise.all([...document.images].map(i => i.complete ? Promise.resolve() :
    new Promise(r => {i.addEventListener('load',r,{once:true});i.addEventListener('error',r,{once:true});}))),
    new Promise(r=>setTimeout(r,5000))]);
  const width=document.documentElement.clientWidth;
  return {width, scrollWidth:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth),
    background:getComputedStyle(document.body).backgroundColor,
    rootBackground:getComputedStyle(document.documentElement).backgroundColor,
    whiteBoxes:[...document.querySelectorAll('body *')].filter(e=>{
      if(e.tagName==='IMG'||e.tagName==='SVG')return false;
      const r=e.getBoundingClientRect(),s=getComputedStyle(e);
      return r.width>120&&r.height>80&&r.width*r.height>innerWidth*innerHeight*.05&&
        r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth&&
        s.visibility!=='hidden'&&s.display!=='none'&&Number(s.opacity)>0&&
        /^(rgb\(255, 255, 255\)|rgba\(255, 255, 255, 1\))$/.test(s.backgroundColor);
    }).map(e=>e.tagName+'.'+e.className),
    brokenImages:[...document.images].filter(i=>!i.complete||!i.naturalWidth||i.dataset.fallbackApplied==='true')
      .map(i=>i.getAttribute('src')),
    overflow:[...document.querySelectorAll('main *')].filter(e=>{
      const r=e.getBoundingClientRect();return r.width>0&&(r.right>width+1||r.left < -1);
    }).slice(0,8).map(e=>e.tagName+'.'+e.className)};
})()"""


def check_metrics(metrics, errors, label, theme='light'):
    if errors:
        raise BrowserFailure(label + ': script errors: ' + json.dumps(errors, ensure_ascii=False))
    if metrics['scrollWidth'] > metrics['width'] + 1:
        raise BrowserFailure(label + ': sideways overflow: ' + json.dumps(metrics))
    white = ('rgb(255, 255, 255)', 'rgba(255, 255, 255, 1)')
    transparent = ('rgba(0, 0, 0, 0)', 'transparent')
    background = metrics['background']
    if background in transparent:
        background = metrics['rootBackground']
    if theme == 'light' and background not in white:
        raise BrowserFailure(label + ': background is not white: ' + background)
    if theme == 'dark':
        import re
        channels = re.findall(r'[0-9.]+', background)
        if len(channels) < 3 or max(float(c) for c in channels[:3]) > 80:
            raise BrowserFailure(label + ': background is not dark: ' + background)
        if metrics.get('whiteBoxes'):
            raise BrowserFailure(label + ': large white boxes: ' + json.dumps(metrics['whiteBoxes']))
    if metrics['brokenImages']:
        raise BrowserFailure(label + ': broken images: ' + json.dumps(metrics['brokenImages']))


def wait_for(cdp, expression, reason, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if cdp.evaluate(expression):
                return
        except BrowserFailure as error:
            if not any(s in str(error) for s in ('Execution context was destroyed', 'Cannot find context')):
                raise
        time.sleep(.1)
    raise BrowserFailure(reason)


def interact(cdp, path, width):
    # Revoking consent deliberately reloads the document. Do not click a closed
    # dialog's hidden button: consent has already been declined before navigation.
    opened = cdp.evaluate("document.getElementById('consent-dialog')?.open===true")
    if opened:
        cdp.evaluate("document.getElementById('consent-reject').click()")
        wait_for(cdp, "document.readyState==='complete'&&!document.getElementById('consent-dialog')?.open",
                 path + ': consent dismissal did not finish')
    if width == 390:
        if not cdp.evaluate("(() => {const b=document.getElementById('hamburger');"
                            "if(!b)return false;b.click();return b.getAttribute('aria-expanded')==='true'"
                            "&&document.getElementById('main-nav-menu').classList.contains('nav-open')})()"):
            raise BrowserFailure(path + ': mobile menu does not open')
        if not cdp.evaluate("(() => {document.getElementById('menu-close')?.click();"
                            "return document.getElementById('hamburger').getAttribute('aria-expanded')==='false'})()"):
            raise BrowserFailure(path + ': mobile menu does not close')
    if path == '/':
        if not cdp.evaluate("(() => {const b=document.getElementById('header-search-toggle');"
                            "const i=document.getElementById('header-search-input');if(!b||!i)return false;"
                            "b.click();return b.getAttribute('aria-expanded')==='true'&&document.activeElement===i})()"):
            raise BrowserFailure('front page: search does not open/focus')
    if path == '/haku/':
        cdp.evaluate("(() => {const i=document.getElementById('search-input');"
                     "i.value='joulu';i.form.requestSubmit();})()")
        wait_for(cdp, "location.search.includes('q=joulu')&&document.readyState==='complete'",
                 'search: form did not navigate to results')
        wait_for(cdp, "document.querySelectorAll('#search-results a').length>0",
                 'search: no results for joulu')
    if path == '/oma-kunta/':
        wait_for(cdp, "document.querySelectorAll('#oma-kunta-select option').length>2",
                 'municipality picker: data did not load')
        cdp.evaluate("(() => {const s=document.getElementById('oma-kunta-select');"
                     "const o=[...s.options].find(o=>o.value==='helsinki');"
                     "if(!o)throw Error('Helsinki missing');s.value=o.value;"
                     "s.dispatchEvent(new Event('change',{bubbles:true}));"
                     "document.getElementById('oma-kunta-go').click();})()")
        wait_for(cdp, "document.querySelector('#oma-kunta-card')?.textContent.includes('Helsinki')",
                 'municipality picker: Helsinki card did not render')


def _check(base, pages, chromium, local):
    measurements, failures = [], []
    with browser(chromium) as cdp:
        guard_requests(cdp, base)
        for width in (1366, 390):
            cdp.call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': 900,
                                                           'deviceScaleFactor': 1, 'mobile': False})
            for theme in ('light', 'dark'):
                cdp.call('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-color-scheme', 'value': theme}]})
                cdp.call('Page.addScriptToEvaluateOnNewDocument', {
                    'source': "localStorage.removeItem('uutistenlukija-theme');"
                              "localStorage.setItem('cookie_consent_v2',JSON.stringify({v:2,analytics:false}));"})
                for path in pages:
                    label = f'{path} {width} {theme}'
                    cdp.errors.clear()
                    cdp.responses.clear()
                    target_path = '/__release_lane_missing__/' if not local and path == '/404.html' else path
                    target = base.rstrip('/') + target_path
                    cdp.call('Page.navigate', {'url': target})
                    wait_for(cdp, "document.readyState==='complete'&&location.href===" + json.dumps(target),
                             label + ': load timeout', 20)
                    time.sleep(.15)
                    statuses = [r['status'] for r in cdp.responses if r['url'] == target]
                    expected_status = 404 if target_path == '/__release_lane_missing__/' else 200
                    if not statuses or statuses[-1] != expected_status:
                        raise BrowserFailure(label + ': unexpected document HTTP status: ' + str(statuses))
                    if not cdp.evaluate('document.querySelector("main")!==null'):
                        raise BrowserFailure(label + ': missing page content')
                    try:
                        metrics = cdp.evaluate(METRICS)
                    except BrowserFailure as error:
                        raise BrowserFailure(label + ': ' + str(error)) from error
                    try:
                        check_metrics(metrics, cdp.errors, label, theme=theme)
                    except BrowserFailure as error:
                        failures.append(str(error))
                    try:
                        interact(cdp, path, width)
                    except BrowserFailure as error:
                        failures.append(label + ' interaction: ' + str(error))
                    try:
                        after = cdp.evaluate(METRICS)
                    except BrowserFailure as error:
                        raise BrowserFailure(label + ' after interaction: ' + str(error)) from error
                    try:
                        check_metrics(after, cdp.errors, label + ' after interaction', theme=theme)
                    except BrowserFailure as error:
                        failures.append(str(error))
                    measurements.append({'path': path, 'width': width, 'theme': theme, **metrics,
                                         'after_interaction': after})
    report = {'ok': not failures, 'checks': len(measurements), 'pages': measurements, 'failures': failures}
    if failures:
        error = BrowserFailure(failures[0] + f' ({len(failures)} failed checks across {len(measurements)} page views)')
        error.report = report
        raise error
    return report


def guard_requests(cdp, origin):
    parsed = urlsplit(origin)
    cdp.allowed_origin = (parsed.scheme, parsed.netloc)
    cdp.call('Fetch.enable', {'patterns': [{'urlPattern': '*', 'requestStage': 'Request'}]})


def check_pages(root, pages, chromium=None):
    for path in pages:
        name = path.lstrip('/') + ('index.html' if path.endswith('/') else '')
        if not (Path(root) / name).is_file():
            raise BrowserFailure('missing browser route: ' + path)
    with serve(root) as base:
        return _check(base, pages, chromium, True)


def check_live(origin, pages, chromium=None):
    return _check(origin, pages, chromium, False)
