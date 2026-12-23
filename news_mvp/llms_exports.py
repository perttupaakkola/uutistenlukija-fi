"""Deterministic Markdown and llms.txt exports for AI assistants and search crawlers."""
from datetime import datetime, timedelta
from functools import lru_cache
from html.parser import HTMLParser
import re

from . import calendar_feed, services, tanaan, utility_guides

ORIGIN = 'https://uutistenlukija.fi'
UPCOMING_WINDOW_DAYS = 30
MAX_FULL_BYTES = 58_000

_EXCLUDED_SUMMARY_SECTIONS = frozenset({
    'Mitä tästä ei voi päätellä?',
    'Siirry maakuntaan',
    'Sisällys ja ladattava aineisto',
    'Hae oma kunta',
})

_GUIDE_CALENDARS = {
    '/oppaat/kelan-maksupaivat-2026-2027/': (
        ('Kelan maksupäivät 2027 (iCalendar)', calendar_feed.KELA_PATH),
    ),
    '/oppaat/pyhapaivat-2027/': (
        ('Suomen pyhäpäivät 2026–2027 (iCalendar)', calendar_feed.PATH),
    ),
    '/oppaat/liputuspaivat-2026/': (
        ('Suomen pyhäpäivät 2026–2027 (iCalendar)', calendar_feed.PATH),
    ),
    '/oppaat/joulu-2026/': (
        ('Suomen pyhäpäivät 2026–2027 (iCalendar)', calendar_feed.PATH),
    ),
}


def _fi_updated(iso_date):
    year, month, day = str(iso_date).split('-')
    return f'{int(day)}.{int(month)}.{year}'


def _collapse(text):
    return ' '.join(str(text or '').split())


def _trim_sentence(text, limit):
    text = _collapse(text)
    if len(text) <= limit:
        return text
    chunk = text[:limit]
    if text[limit] == ' ' and chunk.endswith(('.', '!', '?')):
        return chunk.strip()
    best = -1
    for match in re.finditer(r'[.!?]\s+(?=[A-ZÅÄÖ])', chunk):
        best = match.start()
    if best >= limit // 3:
        return chunk[:best + 1].strip()
    if text[limit] == ' ':
        return chunk.strip()
    if ' ' in chunk:
        return chunk.rsplit(' ', 1)[0].strip()
    return chunk


def _resolve_href(href, origin):
    href = (href or '').strip()
    if not href or href.startswith('#') or href.lower().startswith('javascript:'):
        return None
    if href.startswith('https://wa.me/'):
        return None
    if href.startswith(('https://', 'http://')):
        return href
    if href.startswith('/'):
        return origin.rstrip('/') + href
    return None


class _PlainTextParser(HTMLParser):
    _SKIP_TAGS = frozenset({'script', 'style', 'nav', 'select', 'option', 'button', 'label', 'noscript', 'svg'})
    _BLOCK_TAGS = frozenset({
        'p', 'div', 'section', 'li', 'ul', 'ol', 'dl', 'dt', 'dd',
        'h2', 'h3', 'h4', 'tr', 'th', 'td', 'caption', 'br', 'summary',
    })

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._parts = []
        self._skip_depth = 0
        self._share_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        classes = set(dict(attrs).get('class', '').split()) if attrs else set()
        if tag in self._SKIP_TAGS or self._skip_depth:
            self._skip_depth += 1
            return
        if 'guide-share' in classes or self._share_depth:
            self._share_depth += 1
            return
        if tag in self._BLOCK_TAGS:
            self._parts.append(' ')

    def handle_endtag(self, tag):
        if self._skip_depth:
            self._skip_depth -= 1
            return
        if self._share_depth:
            self._share_depth -= 1
            return
        if tag.lower() in self._BLOCK_TAGS:
            self._parts.append(' ')

    def handle_data(self, data):
        if not self._skip_depth and not self._share_depth:
            self._parts.append(data)

    def text(self):
        return _collapse(''.join(self._parts))


def html_to_plain_text(fragment):
    """Strip HTML cleanly to normalized plain text, excluding UI navigation controls."""
    return _plain_text(str(fragment or ''))


@lru_cache(maxsize=512)
def _plain_text(fragment):
    parser = _PlainTextParser()
    parser.feed(fragment)
    parser.close()
    return parser.text()


class _MarkdownConverter(HTMLParser):
    """Linear-time stdlib HTML-to-Markdown converter for curated guide fragments."""

    _SKIP_TAGS = frozenset({'script', 'style', 'nav', 'select', 'option', 'button', 'label', 'noscript', 'svg'})
    _VOID_TAGS = frozenset({'br', 'hr', 'img', 'input', 'meta', 'link', 'area', 'base', 'col', 'embed', 'source', 'track', 'wbr'})

    def __init__(self, origin=ORIGIN):
        super().__init__(convert_charrefs=True)
        self.origin = origin.rstrip('/')
        self._out = []
        self._skip_stack = []
        self._list_stack = []  # list of [tag, count]
        self._link_stack = []  # list of (href, parts)
        self._strong_stack = []  # list of parts
        self._em_stack = []  # list of parts
        self._in_table = False
        self._in_thead = False
        self._table_caption = None
        self._table_rows = []
        self._current_row = None
        self._current_row_is_header = False
        self._current_cell = None
        self._in_dt = False
        self._dt_parts = None

    def _emit(self, text):
        if not text:
            return
        if self._link_stack:
            self._link_stack[-1][1].append(text)
        elif self._strong_stack:
            self._strong_stack[-1].append(text)
        elif self._em_stack:
            self._em_stack[-1].append(text)
        elif self._dt_parts is not None:
            self._dt_parts.append(text)
        elif self._current_cell is not None:
            self._current_cell.append(text)
        elif self._table_caption is not None:
            self._table_caption.append(text)
        else:
            self._out.append(text)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr_map = dict(attrs) if attrs else {}
        classes = set((attr_map.get('class') or '').split())

        if self._skip_stack:
            if tag not in self._VOID_TAGS:
                self._skip_stack.append(tag)
            return
        if tag in self._SKIP_TAGS or 'guide-share' in classes:
            if tag not in self._VOID_TAGS:
                self._skip_stack.append(tag)
            return

        if tag == 'table':
            self._in_table = True
            self._in_thead = False
            self._table_caption = None
            self._table_rows = []
            self._current_row = None
            self._current_cell = None
            return
        if self._in_table:
            if tag == 'caption':
                self._table_caption = []
            elif tag == 'thead':
                self._in_thead = True
            elif tag == 'tr':
                self._current_row = []
                self._current_row_is_header = self._in_thead
            elif tag in ('th', 'td'):
                if self._current_row is None:
                    self._current_row = []
                    self._current_row_is_header = self._in_thead
                self._current_cell = []
            elif tag == 'a':
                self._link_stack.append((attr_map.get('href', ''), []))
            elif tag == 'br':
                self._emit(' ')
            return

        if tag in ('h2', 'h3', 'h4', 'summary'):
            prefix = {'h2': '## ', 'h3': '### ', 'h4': '#### ', 'summary': '### '}[tag]
            self._out.append('\n\n' + prefix)
        elif tag == 'p':
            self._out.append('\n\n')
        elif tag == 'br':
            self._emit('\n')
        elif tag in ('ul', 'ol'):
            if not self._list_stack:
                self._out.append('\n\n')
            self._list_stack.append([tag, 0])
        elif tag == 'li':
            if not self._list_stack:
                self._list_stack.append(['ul', 0])
            list_type, count = self._list_stack[-1]
            count += 1
            self._list_stack[-1][1] = count
            indent = '  ' * (len(self._list_stack) - 1)
            marker = f'{count}. ' if list_type == 'ol' else '- '
            self._out.append(f'\n{indent}{marker}')
        elif tag == 'dl':
            self._out.append('\n\n')
        elif tag == 'dt':
            self._in_dt = True
            self._dt_parts = []
        elif tag == 'dd':
            self._out.append('')
        elif tag == 'a':
            self._link_stack.append((attr_map.get('href', ''), []))
        elif tag in ('strong', 'b'):
            self._strong_stack.append([])
        elif tag in ('em', 'i'):
            self._em_stack.append([])

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._skip_stack:
            if tag == self._skip_stack[-1]:
                self._skip_stack.pop()
            elif tag in self._skip_stack:
                while self._skip_stack and self._skip_stack[-1] != tag:
                    self._skip_stack.pop()
                if self._skip_stack:
                    self._skip_stack.pop()
            return

        if tag == 'a' and self._link_stack:
            href, parts = self._link_stack.pop()
            label = _collapse(''.join(parts))
            resolved = _resolve_href(href, self.origin)
            if label:
                if resolved and resolved != label:
                    self._emit(f'[{label}]({resolved})')
                elif resolved:
                    self._emit(resolved)
                else:
                    self._emit(label)
            return

        if self._in_table:
            if tag == 'caption' and self._table_caption is not None:
                caption_text = _collapse(''.join(self._table_caption))
                self._table_caption = None
                if caption_text:
                    self._out.append(f'\n\n**{caption_text}**\n\n')
            elif tag == 'thead':
                self._in_thead = False
            elif tag in ('th', 'td') and self._current_cell is not None:
                cell_text = _collapse(''.join(self._current_cell)).replace('|', '\\|')
                if self._current_row is not None:
                    self._current_row.append(cell_text)
                self._current_cell = None
            elif tag == 'tr' and self._current_row is not None:
                if any(self._current_row):
                    self._table_rows.append((self._current_row_is_header, self._current_row))
                self._current_row = None
                self._current_row_is_header = False
            elif tag == 'table':
                self._flush_table()
                self._in_table = False
            return

        if tag in ('strong', 'b') and self._strong_stack:
            text = _collapse(''.join(self._strong_stack.pop()))
            if text:
                self._emit(f'**{text}**')
        elif tag in ('em', 'i') and self._em_stack:
            text = _collapse(''.join(self._em_stack.pop()))
            if text:
                self._emit(f'*{text}*')
        elif tag in ('h2', 'h3', 'h4', 'summary', 'p'):
            self._out.append('\n\n')
        elif tag in ('ul', 'ol'):
            if self._list_stack:
                self._list_stack.pop()
            if not self._list_stack:
                self._out.append('\n\n')
        elif tag == 'dt' and self._in_dt:
            term = _collapse(''.join(self._dt_parts or ()))
            self._in_dt = False
            self._dt_parts = None
            if term:
                self._out.append(f'\n- **{term}**: ')
        elif tag == 'dd':
            self._out.append('\n')
        elif tag == 'dl':
            self._out.append('\n\n')

    def handle_data(self, data):
        if self._skip_stack:
            return
        self._emit(data)

    def _flush_table(self):
        if not self._table_rows:
            return
        col_count = max(len(cells) for _, cells in self._table_rows)
        if col_count == 0:
            return
        header_idx = next((i for i, (is_hdr, _) in enumerate(self._table_rows) if is_hdr), 0)
        header = list(self._table_rows[header_idx][1])
        header += [''] * (col_count - len(header))
        lines = [
            '| ' + ' | '.join(header) + ' |',
            '| ' + ' | '.join(['---'] * col_count) + ' |',
        ]
        for idx, (_, cells) in enumerate(self._table_rows):
            if idx == header_idx:
                continue
            padded = list(cells) + [''] * (col_count - len(cells))
            lines.append('| ' + ' | '.join(padded) + ' |')
        self._out.append('\n\n' + '\n'.join(lines) + '\n\n')

    def markdown(self):
        raw = ''.join(self._out)
        cleaned_lines = []
        for line in raw.splitlines():
            stripped = line.rstrip()
            if re.match(r'^\s*(?:- |\d+\. )', stripped) or stripped.startswith(('## ', '### ', '#### ', '| ')):
                cleaned_lines.append(stripped)
            else:
                cleaned_lines.append(_collapse(stripped) if stripped else '')
        text = '\n'.join(cleaned_lines)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()


def html_to_markdown(fragment, *, origin=ORIGIN):
    """Convert curated HTML section content into clean Markdown preserving tables and source links."""
    return _markdown(str(fragment or ''), origin)


@lru_cache(maxsize=1024)
def _markdown(fragment, origin):
    # Share immutable projections by exact input, including link-resolution origin.
    converter = _MarkdownConverter(origin=origin)
    converter.feed(fragment)
    converter.close()
    return converter.markdown()


def _guide_downloads(guide, origin=ORIGIN):
    """Ordered (label, url) pairs for CSV/XML/ICS files linked to a guide."""
    base = origin.rstrip('/')
    items = []
    for filename in sorted(guide.get('downloads', ())):
        if filename.endswith('.csv'):
            label = f'Lataa CSV ({filename})'
        elif filename.endswith('.xml'):
            label = f'Muutossyöte ({filename})'
        else:
            label = filename
        items.append((label, f'{base}{guide["path"]}{filename}'))
    for label, cal_path in _GUIDE_CALENDARS.get(guide['path'], ()):
        items.append((label, f'{base}{cal_path}'))
    return items


def _structured_events_markdown(guide, origin=ORIGIN):
    """Render structured event records (e.g. New Year guide) cleanly as Markdown."""
    events = guide.get('events') or ()
    if not events:
        return ''
    lines = ['## Tapahtumat lyhyesti', '']
    if guide.get('calendar_note'):
        lines.append(_collapse(guide['calendar_note']))
        lines.append('')
    lines.append('| Kunta | Aika ja ohjelma | Paikka |')
    lines.append('| --- | --- | --- |')
    for event in sorted(events, key=lambda row: row['town']):
        town = _collapse(event['town']).replace('|', '\\|')
        prog = _collapse(event.get('programme', '')).replace('|', '\\|')
        place = _collapse(event.get('place', '')).replace('|', '\\|')
        lines.append(f'| {town} | {prog} | {place} |')
    lines.append('')
    lines.append('## Tapahtumat kunnittain')
    lines.append('')
    topic = guide.get('event_topic') or guide['title']
    towns = list(dict.fromkeys(event['town'] for event in events))
    by_town = {town: [] for town in towns}
    locatives = {}
    for event in events:
        by_town[event['town']].append(event)
        locatives[event['town']] = event.get('locative', event['town'])
    for town in towns:
        lines.append(f'### {topic} {locatives[town]} 2026')
        lines.append('')
        for event in by_town[town]:
            item_md = html_to_markdown(event['html'], origin=origin)
            if item_md:
                lines.append(f'- {item_md}')
        lines.append('')
    return '\n'.join(lines).strip()


def guide_markdown(guide, *, origin=ORIGIN):
    """Render a clean, citation-ready Markdown mirror (/oppaat/<slug>/index.md) for a guide."""
    base = origin.rstrip('/')
    title = _collapse(guide['title'])
    canonical = base + guide['path']
    updated = guide['updated']
    source_label = _collapse(guide.get('source_label', guide['source']))
    source_url = guide['source']

    blocks = [
        f'# {title}',
        (f'- Kanoninen sivu: {canonical}\n'
         f'- Päivitetty: {updated}\n'
         f'- Ensisijainen lähde: [{source_label}]({source_url})'),
        _collapse(guide['answer']),
    ]
    if guide.get('past_notice'):
        blocks.insert(2, _collapse(guide['past_notice']))

    if guide.get('events'):
        events_md = _structured_events_markdown(guide, origin=base)
        if events_md:
            blocks.append(events_md)

    sections = list(guide.get('sections', ()))
    sections.extend(section for notes in guide.get('town_notes', {}).values() for section in notes)
    for heading, fragment in dict.fromkeys(sections):
        section_md = html_to_markdown(fragment, origin=base)
        if not section_md:
            continue
        blocks.append(f'## {_collapse(heading)}\n\n{section_md}')

    downloads = _guide_downloads(guide, origin=base)
    if downloads:
        dl_lines = ['## Ladattavat tiedostot', '']
        dl_lines.extend(f'- [{label}]({url})' for label, url in downloads)
        blocks.append('\n'.join(dl_lines))

    related = guide.get('related') or ()
    rel_lines = ['## Jatka lukemista', '']
    seen = set()
    for path, label in related:
        resolved = _resolve_href(path, base)
        if not resolved or resolved in seen:
            continue
        seen.add(resolved)
        rel_lines.append(f'- [{_collapse(label)}]({resolved})')
    all_guides_url = f'{base}/oppaat/'
    if all_guides_url not in seen:
        rel_lines.append(f'- [Kaikki oppaat]({all_guides_url})')
    blocks.append('\n'.join(rel_lines))

    return '\n\n'.join(block for block in blocks if block) + '\n'


_LEGACY_EVENTS_CACHE = {}


def remember_legacy_events(guide, events):
    """Cache static legacy event parses by exact section content to avoid redundant re-parsing."""
    if guide['path'] == utility_guides.GUIDE_PATHS[31]:
        return
    event_sections = guide.get('event_sections') or ()
    if not event_sections:
        return
    key = (guide['path'], tuple(guide['sections'][i] for i in event_sections))
    _LEGACY_EVENTS_CACHE[key] = tuple(events)


def _guide_events_for_catalogue(guide):
    if guide['path'] == utility_guides.GUIDE_PATHS[31]:
        return guide['events']
    event_sections = guide.get('event_sections') or ()
    if not event_sections:
        return ()
    key = (guide['path'], tuple(guide['sections'][i] for i in event_sections))
    cached = _LEGACY_EVENTS_CACHE.get(key)
    if cached is None:
        cached = tuple(utility_guides.guide_events(guide))
        _LEGACY_EVENTS_CACHE[key] = cached
    return cached


def _build_guides_and_catalogue(now, guides_list=None, services_catalogue=None):
    if guides_list is None:
        guides_list = utility_guides.guides(now)
    if services_catalogue is None:
        local = now.astimezone(services.HELSINKI)
        events = {}
        for g in guides_list:
            path = g['path']
            if path == utility_guides.GUIDE_PATHS[31]:
                events[path] = g['events']
            elif g.get('event_sections'):
                window = services.WINDOWS.get(path)
                events[path] = _guide_events_for_catalogue(g) if (window and window.includes(local)) else ()
            else:
                events[path] = ()
        services_catalogue = services.catalogue(now, guides_list, events)
    return guides_list, services_catalogue


def _guide_llms_line(guide, origin=ORIGIN):
    base = origin.rstrip('/')
    title = _collapse(guide['title'])
    desc = _collapse(guide.get('description', ''))
    updated = _fi_updated(guide['updated'])
    path = guide['path']
    extras = [f'[Markdown]({base}{path}index.md)']
    for filename in sorted(guide.get('downloads', ())):
        if filename.endswith('.csv'):
            extras.append(f'[CSV]({base}{path}{filename})')
    return (f'- [{title}]({base}{path}) (päivitetty {updated}): {desc} · '
            + ' · '.join(extras))


def llms_txt(now, *, technology_populated=False, services_catalogue=None,
             guides_list=None, include_seuraa=False):
    """Plain Markdown index for AI assistants (llms.txt), prioritizing active guides."""
    from .site import ABOUT_PATH, CATEGORY_PAGES, CORRECTIONS_PATH, LATEST_PATH, OMA_KUNTA_PATH, OPPAAT_PATH, SOURCES_PATH, TANAAN_PATH

    guides_list, services_catalogue = _build_guides_and_catalogue(
        now, guides_list=guides_list, services_catalogue=services_catalogue)
    guides_by_path = {g['path']: g for g in guides_list}
    local = now.astimezone(services.HELSINKI)

    current_guides = []
    seen_paths = set()
    for entry in services.current(services_catalogue):
        if entry.path in guides_by_path and entry.path not in seen_paths:
            current_guides.append(guides_by_path[entry.path])
            seen_paths.add(entry.path)

    # Order remaining non-current guides: upcoming windows first, then evergreen/undated, then past.
    all_order = {g['path']: idx for idx, g in enumerate(guides_list)}

    def _other_sort_key(guide):
        entry = services_catalogue.get(guide['path'])
        window = entry.window if entry else None
        if window is not None:
            start_dt = datetime.fromisoformat(window.start).replace(tzinfo=services.HELSINKI)
            if start_dt > local:
                return (0, start_dt.isoformat(), window.priority, all_order[guide['path']])
            return (2, window.priority, '', all_order[guide['path']])
        return (1, '', 0, all_order[guide['path']])

    other_guides = sorted(
        (g for g in guides_list if g['path'] not in seen_paths),
        key=_other_sort_key,
    )

    lines = [
        '# Uutistenlukija',
        '',
        '> Suomenkielinen maksuton uutissivusto: kotimaan uutiset, paikalliset viranomaistiedotteet, '
        'selittäjät ja päivättyjä käytännön oppaita (päivämäärät, aikataulut, säännöt). '
        'Jokainen sivu nimeää lähteensä.',
        '',
        '## Ajankohtaiset oppaat nyt',
        '',
    ]
    for g in current_guides:
        lines.append(_guide_llms_line(g))

    lines += [
        '',
        '## Palvelut ja syötteet',
        '',
        f'- [Tänään]({ORIGIN}{TANAAN_PATH}): Päivän uutiskooste, tulevat pyhäpäivät ja Kelan maksupäivät, sää, markkinat ja junat.',
        f'- [Oma kunta]({ORIGIN}{OMA_KUNTA_PATH}): Kaikkien 308 Suomen kunnan kunnallisvero 2027, paikalliset uutiset, ajankohtaiset oppaat ja junaliikenteen täsmällisyys.',
        f'- [Junavahti]({ORIGIN}/junavahti/): Matkustajajunien täsmällisyys lähtöpäivittäin.',
    ]
    if include_seuraa:
        lines.append(
            f'- [Seuraa]({ORIGIN}/seuraa/): Seurattavat aiheet, RSS-syötteet ja kalenterit.'
        )
    lines += [
        f'- [Laaja konekooste (llms-full.txt)]({ORIGIN}/llms-full.txt): Ajankohtaisten oppaiden täydet vastaukset, lähteet ja tiivistelmät yhtenä Markdown-tiedostona.',
        f'- [RSS]({ORIGIN}/rss.xml): Tuoreimmat uutiset RSS-syötteenä.',
        f'- [Suomen pyhäpäivät kalenteriin (iCalendar)]({ORIGIN}{calendar_feed.PATH})',
        f'- [Kelan maksupäivät 2027 kalenteriin (iCalendar)]({ORIGIN}{calendar_feed.KELA_PATH})',
    ]

    if other_guides:
        lines += ['', '## Muut oppaat', '']
        for g in other_guides:
            lines.append(_guide_llms_line(g))

    lines += [
        '',
        '## Osastot',
        '',
        f'- [Kaikki oppaat]({ORIGIN}{OPPAAT_PATH})',
        f'- [Tuoreimmat uutiset]({ORIGIN}{LATEST_PATH})',
    ]
    for slug, display in CATEGORY_PAGES:
        if slug == 'teknologia' and not technology_populated:
            continue
        lines.append(f'- [{display}]({ORIGIN}/categories/{slug}/)')
    lines += [
        f'- [Tietoa sivustosta]({ORIGIN}{ABOUT_PATH})',
        f'- [Lähteet]({ORIGIN}{SOURCES_PATH})',
        f'- [Korjausperiaatteet]({ORIGIN}{CORRECTIONS_PATH})',
        '',
    ]
    return '\n'.join(lines)


def _select_full_guides(now, guides_list, services_catalogue):
    guides_by_path = {g['path']: g for g in guides_list}
    local = now.astimezone(services.HELSINKI)
    horizon = local + timedelta(days=UPCOMING_WINDOW_DAYS)

    selected = []
    seen = set()
    for entry in services.current(services_catalogue):
        if entry.path in guides_by_path and entry.path not in seen:
            selected.append(guides_by_path[entry.path])
            seen.add(entry.path)

    upcoming = []
    for path, entry in services_catalogue.items():
        if path in seen or path not in guides_by_path or entry.window is None:
            continue
        start_dt = datetime.fromisoformat(entry.window.start).replace(tzinfo=services.HELSINKI)
        if local < start_dt <= horizon:
            upcoming.append((start_dt, entry.window.priority, guides_by_path[path]))
    upcoming.sort(key=lambda item: (item[0], item[1]))
    for _, _, guide in upcoming:
        selected.append(guide)
        seen.add(guide['path'])

    if not selected:
        selected = list(guides_list[:8])
    return selected


def _guide_full_block(guide, *, section_limit=8, excerpt_chars=240):
    title = _collapse(guide['title'])
    path = guide['path']
    updated = guide['updated']
    updated_fi = _fi_updated(updated)
    source_label = _collapse(guide.get('source_label', guide['source']))
    lines = [
        f'## {title}',
        '',
        f'- URL: {ORIGIN}{path}',
        f'- Markdown: {ORIGIN}{path}index.md',
        f'- Päivitetty: {updated} ({updated_fi})',
        f'- Ensisijainen lähde: [{source_label}]({guide["source"]})',
    ]
    downloads = _guide_downloads(guide)
    if downloads:
        lines.append('- Ladattavat tiedostot: ' + ' · '.join(f'[{label}]({url})' for label, url in downloads))
    lines += ['', _collapse(guide['answer'])]

    excluded = set(guide.get('event_sections', ()))
    highlights = []
    for index, (heading, fragment) in enumerate(guide.get('sections', ())):
        if index in excluded:
            continue
        clean_heading = _collapse(heading)
        if not clean_heading or clean_heading in _EXCLUDED_SUMMARY_SECTIONS:
            continue
        plain = html_to_plain_text(fragment)
        if not plain:
            continue
        highlights.append(f'- **{clean_heading}**: {_trim_sentence(plain, excerpt_chars)}')
        if len(highlights) >= section_limit:
            break

    if guide.get('events'):
        towns = len({ev['town'] for ev in guide['events']})
        highlights.insert(
            0,
            f'- **Kattavuus**: {len(guide["events"])} tarkistettua tapahtumariviä {towns} kunnassa. '
            f'Täydet kuntalistat ja lähteet: {ORIGIN}{path}index.md',
        )
    elif excluded:
        highlights.insert(
            0,
            f'- **Kattavuus**: Paikkakuntakohtainen tapahtumalistaus ja alkuperäislähteet: {ORIGIN}{path}index.md',
        )

    if highlights:
        lines += ['', '### Keskeiset kohdat', ''] + highlights
    return '\n'.join(lines)


def llms_full_txt(now, *, guides_list=None, tanaan_summary=None, services_catalogue=None):
    """Bounded plain UTF-8 Markdown briefing (~20-60 KB) of active & upcoming guides."""
    guides_list, services_catalogue = _build_guides_and_catalogue(
        now, guides_list=guides_list, services_catalogue=services_catalogue)
    local = now.astimezone(services.HELSINKI)
    today = local.date()

    header = '\n'.join([
        '# Uutistenlukija – ajankohtaiset oppaat ja lähteet (llms-full.txt)',
        '',
        f'- Sivusto: {ORIGIN}/',
        f'- Lyhyt hakemisto: {ORIGIN}/llms.txt',
        f'- Päivän kooste: {ORIGIN}/tanaan/',
        f'- Oma kunta (308 kuntaa): {ORIGIN}/oma-kunta/',
        f'- Junavahti: {ORIGIN}/junavahti/',
        f'- Kaikki oppaat: {ORIGIN}/oppaat/',
        '',
        '> Suomenkielinen maksuton uutis- ja tietopalvelu. Jokainen uutinen ja opas perustuu '
        'nimettyihin viranomais-, tilasto- tai järjestäjälähteisiin ja ilmoittaa päiväyksensä. '
        f'Lähteet ja käyttöperiaatteet: {ORIGIN}/lahteet/ · Korjaukset: {ORIGIN}/korjaukset/',
    ])

    tanaan_lines = []
    if tanaan_summary:
        if isinstance(tanaan_summary, str):
            clean = html_to_plain_text(tanaan_summary)
            if clean:
                tanaan_lines.append(clean)
        else:
            for item in tanaan_summary:
                clean = html_to_plain_text(item)
                if clean:
                    tanaan_lines.append(f'- {clean}')

    upcoming_cal = tanaan.upcoming_calendar(today)
    if upcoming_cal:
        cal_lines = [
            f'- {day.day}.{day.month}.{day.year}: {_collapse(summary)} ({ORIGIN}{path})'
            for day, summary, path in upcoming_cal
        ]
        if tanaan_lines:
            tanaan_lines.append('')
        tanaan_lines.append('### Tulevat pyhäpäivät ja Kelan maksupäivät (14 vrk)')
        tanaan_lines.append('')
        tanaan_lines.extend(cal_lines)

    intro_blocks = [header]
    if tanaan_lines:
        intro_blocks.append('## Tänään\n\n' + '\n'.join(tanaan_lines))

    selected = _select_full_guides(now, guides_list, services_catalogue)

    # Render with progressively tighter excerpts only if needed to stay under MAX_FULL_BYTES.
    for section_limit, excerpt_chars in ((8, 240), (5, 160), (2, 120), (0, 0)):
        blocks = list(intro_blocks)
        for guide in selected:
            blocks.append(_guide_full_block(
                guide, section_limit=section_limit, excerpt_chars=excerpt_chars))
        rendered = '\n\n'.join(blocks) + '\n'
        if len(rendered.encode('utf-8')) <= MAX_FULL_BYTES:
            return rendered
    return rendered
