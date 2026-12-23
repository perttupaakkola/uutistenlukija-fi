"""Conservative AST gate for guide fact literals; never normalize executable code."""
import ast
from html.parser import HTMLParser
import re
import subprocess

MODULES = {'news_mvp/utility_guides.py', 'news_mvp/new_year.py',
           'news_mvp/christmas_hours.py', 'news_mvp/services.py'}


class Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
    def handle_starttag(self, tag, attrs):
        self.parts.append(('start', tag, attrs))
    def handle_startendtag(self, tag, attrs):
        self.parts.append(('empty', tag, attrs))
    def handle_endtag(self, tag):
        self.parts.append(('end', tag))
    def handle_entityref(self, name):
        self.parts.append(('entity', name))
    def handle_charref(self, name):
        self.parts.append(('char', name))
    def handle_comment(self, data):
        self.parts.append(('comment', data))
    def handle_decl(self, data):
        self.parts.append(('decl', data))


def normalized(source):
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or type(node.value) not in (str, int, float):
            continue
        parent = parents.get(node)
        # Dictionary keys, slices, comparisons, regexes, f-strings and code call
        # arguments stay exact. Only values in literal data containers qualify.
        if isinstance(parent, ast.Dict) and node in parent.keys:
            continue
        eligible = isinstance(parent, (ast.List, ast.Tuple, ast.Dict))
        if isinstance(parent, ast.keyword):
            call = parents.get(parent)
            eligible = isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in ('dict', 'Window')
            if parent.arg in ('path', 'source', 'url', 'href', 'source_url'):
                eligible = False
        if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id == 'Window':
            eligible = True
        if isinstance(parent, ast.Assign):
            eligible = any(isinstance(t, ast.Name) and t.id.endswith(('_UPDATED', '_TITLE')) for t in parent.targets)
        # A collection used as code input (comparison, subscript, validator call)
        # is executable logic. Data containers must be assigned, returned, or
        # nested inside another container/guide constructor.
        cursor = parent
        while eligible and cursor is not None:
            outer = parents.get(cursor)
            if isinstance(outer, (ast.Assign, ast.AnnAssign, ast.Return, ast.Module)):
                break
            if isinstance(outer, (ast.List, ast.Tuple, ast.Dict, ast.keyword)):
                cursor = outer
                continue
            if isinstance(outer, ast.Call) and isinstance(outer.func, ast.Name) and outer.func.id in ('dict', 'Window'):
                cursor = outer
                continue
            eligible = False
        if not eligible:
            continue
        if isinstance(node.value, str):
            value = node.value
            # Routes, references, interpolation and escapes remain exact. HTML
            # text may change, but its complete tag/attribute/URL structure may not.
            if value.startswith(('/', '#')) or '{' in value or '}' in value or '\\' in value:
                continue
            if re.search(r'<\s*(?:script|style)\b', value, re.I):
                continue
            parser = Markup()
            parser.feed(value)
            urls = re.findall(r'(?:https?://|mailto:)[^\s<>\"\']+', value)
            raw_tags = re.findall(r'''<(?:[^<>"']|"[^"]*"|'[^']*')*>''', value)
            node.value = repr(('guide text', parser.parts, raw_tags, urls))
        else:
            node.value = 0
    return ast.dump(tree, include_attributes=False)


def content_only(repo, before, after):
    try:
        from .release import git
    except ImportError:
        from release import git
    paths = git(repo, 'diff', '--name-only', before, after).splitlines()
    if not paths:
        return False
    for path in paths:
        if path.startswith(('data/', 'guides/')) and path.rsplit('.', 1)[-1] in ('json', 'csv', 'txt', 'md'):
            # Existing data/ and guide-text lane; fact/lookup/render/contract
            # checks validate references and reviewed data before preparation.
            continue
        if path not in MODULES:
            return False
        try:
            if normalized(git(repo, 'show', before + ':' + path)) != normalized(git(repo, 'show', after + ':' + path)):
                return False
        except (SyntaxError, ValueError, subprocess.CalledProcessError):
            return False
    return True
