"""Bounded release planning and exact-input live measurement caching.

Cache keys bind page bytes, first-party CSS/JS/data/images, Chromium, rules,
policy, design, variants and the caller's exact content clock. Cache misses fail
open only toward measuring, never toward approving. No production state writes.
"""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit


class Shell(HTMLParser):
    """Set of structural shapes: story text, hrefs and repeated rows are content.

    This is a scheduling hint only. Every type still has safety measurements;
    any changed shell gets an additional page, including a one-off guide edit.
    """
    def __init__(self, html):
        super().__init__();self.shapes=set();self.parents=[];self.inline=False;self.code=[]
        self.shared=None;self.chunks=[];self.modules={};self.feed(html)
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        module=a.get('data-reader-module','')
        if tag in ('style','script') and re.fullmatch(r'[a-z][a-z0-9-]{0,63}',module):
            self.shared=(tag,module);self.chunks=[]
            return
        stable=tuple(sorted((k,v) for k,v in attrs if k in ('class','style','role','type','hidden','tabindex','aria-controls','sizes')))
        presence=tuple(k for k in ('srcset',) if k in a)
        self.shapes.add((tuple(self.parents[-3:]),tag,stable,presence))
        if tag in ('style','script'):self.inline=True
        if tag not in ('img','input','meta','link','br','hr','source','wbr'):self.parents.append(tag)
    def handle_endtag(self,tag):
        if self.shared and tag==self.shared[0]:
            key='inline:'+':'.join(self.shared)
            value=hashlib.sha256(''.join(self.chunks).encode()).hexdigest()
            if key in self.modules and self.modules[key]!=value:
                raise ValueError('Conflicting shared inline module')
            self.modules[key]=value;self.shared=None;self.chunks=[]
            return
        if tag in self.parents:self.parents=self.parents[:len(self.parents)-1-self.parents[::-1].index(tag)]
        if tag in ('script','style'):self.inline=False
    def handle_data(self,text):
        if self.shared:
            self.chunks.append(text)
            return
        if self.inline and not text.lstrip().startswith(('{','[')):self.code.append(text)
    def fingerprint(self):
        return hashlib.sha256(repr((sorted(self.shapes),self.code)).encode()).hexdigest()


def implementation(html, read):
    """Bind every declared stylesheet/script, including CSS imports, to a shell."""
    from urllib.parse import urlsplit
    class Dependencies(HTMLParser):
        def __init__(self):super().__init__();self.files=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='script' and a.get('src'):self.files.append(a['src'])
            if tag=='link' and 'stylesheet' in a.get('rel','').split():self.files.append(a.get('href',''))
    doc=Dependencies();doc.feed(html)
    shell=Shell(html)
    # Explicit shared inline code is an executable dependency, just like a
    # stylesheet URL. Hash actual bytes: a one-page mutation still gets its own
    # measurement. Unmarked inline code keeps conservative per-page coverage.
    files=dict(shell.modules);pending=doc.files[:]
    while pending:
        name=pending.pop();uri=urlsplit(name)
        if uri.scheme or uri.netloc:
            # Unversioned remote code cannot justify a skip.
            raise ValueError('External executable dependency needs measurement')
        path=uri.path.lstrip('/')
        if not path or path in files:continue
        raw=read(path);files[path]=hashlib.sha256(raw).hexdigest()
        if path.endswith('.css'):
            for imported in re.findall(r'@import\s+(?:url\()?["]?([^\s";)]+)',raw.decode()):
                pending.append(urljoin('/'+path,imported.strip("'")))
    return (shell.fingerprint(),files)


def module_states(implementation_pair):
    """Use logical module paths, independent of content-addressed URL prefixes."""
    def names(files):
        return {re.sub(r'/versioned/[0-9a-f]+/','/',name):value for name,value in files.items()}
    before,after=map(names,implementation_pair)
    return {(name,before.get(name),after.get(name)) for name in before.keys()|after.keys()
            if before.get(name)!=after.get(name)}


def representatives(pages, read, live_pages, live_read):
    chosen, skipped, seen = [], [], set()
    covered={};capabilities={}
    live_routes={p['path']:p for p in live_pages}
    for page in pages:
        kind,path=page['type'],page['path']
        route=path.split('?')[0]
        file=route.lstrip('/')+('index.html' if route.endswith('/') else '')
        html=read(file).decode()
        needs={key for key in ('tables','picker') if page.get(key)}
        reason=None;states=set()
        try:
            old_html=live_read(file).decode() if path in live_routes else ''
            a=implementation(html,read);b=implementation(old_html,live_read)
            states=module_states((b[1],a[1]))
            if kind not in seen:reason='Representative of required page type'
            elif needs-capabilities.get(kind,set()):reason='Additional table/picker capability of this page type'
            elif a[0]!=b[0]:reason='HTML shell changed'
            elif states-covered.get(kind,set()):reason='Additional changed executable module for this page type'
            elif states:skip='Changed shared CSS/JS is covered by this page type and its table/picker representatives'
            else:skip='Unchanged HTML shell, CSS and JS; representative of this type covers shared code'
        except (OSError,ValueError):
            reason='Executable dependency unavailable: measure conservatively'
        if reason:
            chosen.append(dict(page,selection_reason=reason));seen.add(kind)
            covered.setdefault(kind,set()).update(states)
            capabilities.setdefault(kind,set()).update(needs)
        else:
            skipped.append({'type':kind,'page':path,'reason':skip+'. Complete page retained by nightly.'})
    return chosen,skipped


def measurement_key(pages, read, clock, rules, chromium):
    """Content-address each page and its declared first-party dependencies.

    Include data JSON referenced by scripts (dynamic fetches) and stylesheets'
    imports. Local callers supply a tree digest too; URL callers that cannot
    supply a complete immutable build identifier deliberately don't cache.
    """
    return hashlib.sha256(json.dumps({'pages':pages,'clock':clock,'rules':rules,
        'chromium':chromium},sort_keys=True).encode()).hexdigest()


def tree_hash(root):
    """Hash the actual bundle. Media bytes are included, streamed once per side."""
    result=hashlib.sha256()
    for path in sorted(Path(root).rglob('*')):
        if not path.is_file():continue
        result.update(str(path.relative_to(root)).encode()+b'\0')
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()


def measurement_case_key(row):
    return tuple(row.get(k) for k in ('page','type','width','theme','media'))


def reuse_measurements(pages, cached, variants):
    """Reuse a page only if every required variant is present and unique."""
    cached=cached if isinstance(cached,dict) else {}
    pool=cached.get('cases',[]);pool=pool if isinstance(pool,list) else []
    findings=cached.get('findings',[]);findings=findings if isinstance(findings,list) else []
    missing,reused=[],[]
    for page in pages:
        expected=set(variants(page))
        rows=[c for c in pool if isinstance(c,dict) and c.get('requested_page')==page['path'] and c.get('type')==page['type']]
        got=[(c.get('width'),c.get('theme'),c.get('media')) for c in rows]
        if expected and len(got)==len(expected) and set(got)==expected:
            reused+=rows
        else:missing.append(page)
    keys={measurement_case_key(c) for c in reused}
    return missing,reused,[f for f in findings if isinstance(f,dict) and measurement_case_key(f) in keys]


def merge_measurements(cached, cases, findings):
    cached=cached if isinstance(cached,dict) else {}
    old_cases=cached.get('cases',[]);old_cases=old_cases if isinstance(old_cases,list) else []
    old_findings=cached.get('findings',[]);old_findings=old_findings if isinstance(old_findings,list) else []
    replacements={measurement_case_key(c) for c in cases}
    pool={c['id']:c for c in old_cases if isinstance(c,dict) and 'id' in c}
    pool.update({c['id']:c for c in cases})
    return {'cases':list(pool.values()),'findings':[f for f in old_findings if isinstance(f,dict) and measurement_case_key(f) not in replacements]+findings}


def load_cache(path,key):
    try:
        doc=json.loads((Path(path)/(key+'.json')).read_text())
        if doc['key']==key and doc['version']==1 and doc['complete']:
            return doc['measurement']
    except (OSError,ValueError,KeyError,TypeError):pass
    return None


def save_cache(path,key,measurement):
    root=Path(path);root.mkdir(parents=True,exist_ok=True)
    temp=root/(key+'.tmp')
    temp.write_text(json.dumps({'version':1,'key':key,'complete':True,'measurement':measurement},ensure_ascii=False))
    temp.replace(root/(key+'.json'))
