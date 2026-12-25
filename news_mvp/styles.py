"""The site's ordered stylesheet sources and their ownership contract.

No network, third-party CSS parser or generated source files are required.
The scanner deliberately rejects unsupported directives instead of silently
building a different cascade. Public and preview pages use identical bytes.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

SECTIONS = ('tokens', 'base', 'shell', 'cards', 'article', 'guides', 'services', 'search', 'consent')
SOURCES = tuple(f'styles/{i:02d}-{name}.css' for i,name in enumerate(SECTIONS))


@dataclass(frozen=True)
class Rule:
    selector: str
    body: str
    context: tuple[str, ...] = ()
    reason: str = ''


def uncomment(text):
    """Remove CSS comments while preserving comment-like quoted text."""
    out=[];quote=None;i=0
    while i<len(text):
        c=text[i]
        if quote:
            out.append(c)
            if c=='\\' and i+1<len(text):out.append(text[i+1]);i+=2;continue
            if c==quote:quote=None
        elif c in ('"',"'"):quote=c;out.append(c)
        elif text.startswith('/*',i):
            end=text.find('*/',i+2)
            if end<0:raise ValueError('Unclosed CSS comment')
            i=end+2;continue
        else:out.append(c)
        i+=1
    return ''.join(out)


def split(text, delimiter=','):
    """Split CSS outside quoted strings, comments and parentheses/brackets."""
    result=[];start=0;quote=None;depth=0;i=0
    while i<len(text):
        c=text[i]
        if quote:
            if c=='\\':i+=2;continue
            if c==quote:quote=None
        elif text.startswith('/*',i):
            end=text.find('*/',i+2)
            if end<0:raise ValueError('Unclosed CSS comment')
            i=end+2;continue
        elif c in ('"',"'"):quote=c
        elif c in '([':depth+=1
        elif c in ')]':depth-=1
        elif c==delimiter and depth==0:
            result.append(text[start:i].strip());start=i+1
        i+=1
    if quote or depth:raise ValueError('Unbalanced CSS value')
    result.append(text[start:].strip())
    return [s for s in result if s]


def rules(text, context=()):
    """Parse ordinary CSS rules and nested media/supports/keyframe blocks."""
    if text.startswith('\ufeff'):raise ValueError('File-scoped CSS byte-order mark')
    i=0
    while i<len(text):
        while i<len(text) and text[i].isspace():i+=1
        comments=[]
        while text.startswith('/*',i):
            end=text.find('*/',i+2)
            if end<0:raise ValueError('Unclosed CSS comment')
            comments.append(text[i+2:end].strip());i=end+2
            while i<len(text) and text[i].isspace():i+=1
        if i==len(text):break
        start=i;quote=None;depth=0
        while i<len(text):
            c=text[i]
            if quote:
                if c=='\\':i+=2;continue
                if c==quote:quote=None
            elif text.startswith('/*',i):
                end=text.find('*/',i+2)
                if end<0:raise ValueError('Unclosed CSS comment')
                i=end+2;continue
            elif c in ('"',"'"):quote=c
            elif c in '([':depth+=1
            elif c in ')]':depth-=1
            elif not depth and c in '{;':break
            i+=1
        if i==len(text) or text[i]!='{':raise ValueError('Expected CSS block: '+text[start:i+1])
        selector=uncomment(text[start:i]).strip();i+=1
        body_start=i;braces=1;quote=None
        while i<len(text) and braces:
            c=text[i]
            if quote:
                if c=='\\':i+=2;continue
                if c==quote:quote=None
            elif text.startswith('/*',i):
                end=text.find('*/',i+2)
                if end<0:raise ValueError('Unclosed CSS comment')
                i=end+2;continue
            elif c in ('"',"'"):quote=c
            elif c=='{':braces+=1
            elif c=='}':braces-=1
            i+=1
        if braces:raise ValueError('Unclosed CSS block '+selector)
        body=text[body_start:i-1].strip()
        reason=' '.join(comments)
        if selector.startswith(('@media','@supports','@container')):
            yield from rules(body,context+(selector,))
        elif selector.startswith('@') and not selector.startswith(('@keyframes','@-webkit-keyframes','@page','@font-face')):
            raise ValueError('Unsupported CSS directive '+selector)
        else:yield Rule(selector,body,context,reason)


def declarations(body):
    for value in split(uncomment(body),';'):
        if ':' not in value:raise ValueError('Expected CSS declaration '+value)
        prop,raw=value.split(':',1)
        prop=prop.strip()
        if not re.fullmatch(r'--?[a-zA-Z_][\w-]*|[a-zA-Z_][\w-]*',prop):
            raise ValueError('Expected CSS property, not nested rule: '+prop)
        yield prop,raw.strip()


def owner(selector):
    """Ownership follows the component being styled, including its variants.

    Shared tag/reset rules belong to base; root custom properties to tokens.
    Contextual guide and service components own their article/table adaptations.
    """
    s=selector.lower()
    if selector.startswith('@keyframes') or selector.startswith('@-webkit-keyframes'):return 'base'
    if selector.startswith('@page'):return 'base'
    if re.search(r'consent|#cookie|\.cm-|dialog',s):return 'consent'
    if re.search(r'guide-|\.holiday-hours|\.municipal-tax|\.tree-table|\.(?:programme|value|holiday|pair)-table|#aukioloajat',s):return 'guides'
    if re.search(r'oma-kunta|tanaan-|seuraa-|junavahti|train-|calendar-subscribe',s):return 'services'
    if re.search(r'search-toggle|site-search|portal-search|header-search',s):return 'shell'
    if re.search(r'search|\.missing',s):return 'search'
    if re.search(r'portal-(?:masthead|logo|icon-button|action|header|weather|date|clock)|site-(?:header|title|tagline|footer)|main-nav|nav-open|menu-|hamburger|theme-toggle|theme-menu|theme-logo|header-banner|scroll-to-top',s):return 'shell'
    if re.search(r'portal-|home-|homepage|lead-article|lead-story|category-|article-card|news-grid|news-card|briefing-|quick-briefing|other-topics|\.pager|\.page-|\.section-|\.topic-|\.front-',s):return 'cards'
    if re.search(r'article|story|\.content\b|\.sources|\.citations|author-|journalist-|sponsor|newsletter|related-|source-|image-|\.byline|\.reading-|\.fact-|\.correction',s):return 'article'
    if re.fullmatch(r':root(?::not\([^)]*\)|\[[^]]*\])?|\[data-theme=[^]]+\]',selector):return 'tokens'
    return 'base'


def build(static_root):
    """Compile the explicit order once per immutable set of input bytes."""
    from . import bundle_io
    return _compile(tuple(bundle_io.read_bytes(Path(static_root)/p) for p in SOURCES))


@lru_cache(maxsize=4)
def _compile(parts):
    output=[]
    for part in parts:
        for rule in rules(part.decode('utf-8')):
            if rule.selector.startswith(('@keyframes','@-webkit-keyframes')):
                body=rule.body
            else:
                body=';'.join(prop+':'+value for prop,value in declarations(rule.body))
            text=rule.selector+'{'+body+'}'
            for context in reversed(rule.context):text=context+'{'+text+'}'
            output.append(text)
    return ('\n'.join(output)+'\n').encode('utf-8')


def validate(static_root):
    root=Path(static_root)
    expected={root/p for p in SOURCES}
    actual={p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in ('.css','.scss','.sass','.less')}
    errors=[f'Stray or missing stylesheet: {p.relative_to(root)}' for p in sorted(actual^expected)]
    seen={};declared={}
    for section,name in zip(SECTIONS,SOURCES):
        path=root/name
        if not path.is_file():continue
        try:items=list(rules(path.read_text()))
        except ValueError as exc:
            errors.append(f'{name}: {exc}');continue
        for rule_number,rule in enumerate(items):
            for selector in split(rule.selector):
                component=owner(selector)
                if component!=section:errors.append(f'{name}: wrong section for {selector} (belongs to {component})')
                normalized=re.sub(r'\s+',' ',selector.strip())
                if normalized in seen and seen[normalized]!=section:
                    errors.append(f'{name}: duplicate component selector {normalized} in {seen[normalized]} and {section}')
                seen[normalized]=section
                if not selector.startswith(('@keyframes','@-webkit-keyframes')):
                    context=tuple(re.sub(r'\s+','',c) for c in rule.context)
                    try:properties=list(declarations(rule.body))
                    except ValueError as exc:
                        errors.append(f'{name}: {exc}');continue
                    for prop,value in properties:
                        key=normalized,context,prop
                        origin=(name,rule_number)
                        if key in declared and declared[key]!=origin:
                            errors.append(f'{name}: duplicate declaration for {normalized} {prop} under {context}')
                        declared[key]=origin
            if re.search(r'!\s*important\b',rule.body,re.I) and not re.search(r'important:\s*\S',rule.reason,re.I):
                errors.append(f'{name}: unexplained !important on {rule.selector}')
    return errors
