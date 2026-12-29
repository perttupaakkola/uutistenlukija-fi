"""Shared, progressively usable table markup for guides only."""
from html.parser import HTMLParser
from functools import lru_cache
import re


class _Tables(HTMLParser):
    def __init__(self, headline):
        super().__init__(convert_charrefs=False)
        self.headline = headline
        self.parts = []
        self.stack = []
        self.wrapped = []

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get('class', '')
        if tag == 'table':
            wrapped = not any('guide-summary-table' in cls or 'oma-kunta-table' in cls for _, cls in self.stack)
            self.wrapped.append(wrapped)
            if wrapped:
                self.parts.append('<div class="guide-summary-table" tabindex="0" role="region" aria-label="Vieritettävä taulukko">')
        markup = self.get_starttag_text()
        if 'guide-summary-table' in classes:
            existing = dict(attrs)
            extra = ''.join(' ' + key + '="' + value + '"' for key, value in
                            [('tabindex', '0'), ('role', 'region'), ('aria-label', 'Vieritettävä taulukko')]
                            if key not in existing)
            markup = markup[:-1] + extra + '>'
        self.parts.append(markup)
        if tag not in {'br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr'}:
            self.stack.append((tag, classes))

    def handle_startendtag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.parts.append('</' + tag + '>')
        if tag == 'table' and self.wrapped and self.wrapped.pop():
            self.parts.append('</div>')
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if any(tag in {'h1', 'h2', 'h3', 'th', 'td'} for tag, _ in self.stack):
            self.parts.append(self.headline(data))
        else:
            self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append('&' + name + ';')

    def handle_charref(self, name):
        self.parts.append('&#' + name + ';')


_SOFT = re.compile(r'[^\W\d_]+(?:(?:&shy;|\u00ad)[^\W\d_]+)+')


def readable_tables(body):
    """Readable tables, and long words left whole: static/guide-hyphens.js hyphenates them in the browser.

    ChatGPT's search stores a soft hyphen as a letter and then misses the word (29 Dec 2026).
    A hand-written break in a short word of a narrow column heading stays.
    """
    from .site import esc
    return _SOFT.sub(_whole_word, _readable_tables(body, esc))


def _whole_word(match):
    word = match[0].replace('&shy;', '').replace('\u00ad', '')
    return word if len(word) >= 16 else match[0]


@lru_cache(maxsize=64)
def _readable_tables(body, headline):
    # Complete input bytes and formatter identity bind this immutable result.
    # No dates, evidence, approval decisions, files or page shells are cached.
    parser = _Tables(headline)
    parser.feed(body)
    return ''.join(parser.parts)


def table_roles(table):
    """Explicit roles for a table whose rows become grids on a phone; the browser drops them otherwise."""
    for tag, role in (('table', 'table'), ('thead', 'rowgroup'), ('tbody', 'rowgroup'), ('tr', 'row'), ('td', 'cell')):
        table = re.sub(f'<{tag}(?=[ >])', f'<{tag} role="{role}"', table)
    return table.replace('<th scope="col"', '<th role="columnheader" scope="col"').replace(
        '<th scope="row"', '<th role="rowheader" scope="row"')
