"""One authenticated correction of an immutable, deployed source-review case.

Only the reviewed projection travels with the release. Intake, extra captures and
the before/after comparison stay private. No model or network calls here.
"""
import base64
import sqlite3
import hashlib
import os
from pathlib import Path
import re

from . import official, source_review
from .amendment_preparation import _directory, _object, _read_at
from .amendments import _sha
from .editorial import digest, timestamp
from .release_contract import _archived_source_matches, _reconstruct_official

CASES_SHA = '05334cb9e94ba6a3a7593127ddba1c930c2aa0e5052103640518ca7b0c98d12a'
OODI = 'b153771ef67109639152724dafa23cd207f99e9778b1948aaea2b1673eaa39d8'
UNUSED = 'a1f5fe23914ed5b0da0c995f2f6b31ad984d55cda23cb0f2d115e81629516d87'
ORIGIN = 'https://uutistenlukija.fi'
MAX_RAW = 16 * 1024 * 1024


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _inventory():
    raw = source_review.CASES.read_bytes()
    if sha(raw) != CASES_SHA:
        raise ValueError('Source correction inventory changed')
    return {key: case for key, case in _object(raw).items()
            if key != UNUSED and case.get('decision') == ('attribute' if key == OODI else 'rewrite')}


def check_predecessors(store, jobs):
    # A rewritten jobs row with a new self-consistent vote must never become
    # a shortcut through a routine release or refresh, even before activation.
    cases = _inventory()
    for job in jobs:
        case = cases.get(job['id'])
        if case is None:
            continue
        publication = store.db.execute('SELECT * FROM publications WHERE job_id=?', (job['id'],)).fetchone()
        if not publication:
            raise ValueError('Missing source correction predecessor')
        source_review.bound({**job, 'publication_status': publication['status'],
                             'packet_sha': publication['packet_sha'], 'draft_sha': publication['draft_sha']}, case)


def case_for(identifier):
    _sha(identifier)
    case = _inventory().get(identifier)
    if not case:
        raise ValueError('Outside the cited Yle correction cohort')
    return case


def reserved(identifier):
    return identifier in _inventory()


def _read(directory, names, private=False):
    fd = _directory(directory, private=private)
    try:
        return {name: _read_at(fd, name, limit) for name, limit in names.items()}
    finally:
        os.close(fd)


def _captures(packet, intake_id, state):
    _sha(intake_id)
    directory = Path(state) / 'intake' / intake_id
    captured = _read(directory, {'packet.json': 512*1024, 'receipt.json': 128*1024,
                                 'rights.html': MAX_RAW, 'source.html': MAX_RAW})
    saved, receipt = (_object(captured[key]) for key in ('packet.json', 'receipt.json'))
    basis = packet['publication_basis']
    provider = basis['provider']
    spec = official.policy()['providers'][provider]
    original = packet['supporting_documents'][0]
    expected = {'fixture': False, 'provider': provider, 'source_url': packet['sources'][0]['url'],
                'source_sha256': basis['source_sha256'], 'packet_sha256': intake_id,
                'rights_url': original['url'], 'rights_sha256': original['sha256'],
                'rights_text_sha256': spec['rights_text_sha256'], 'publication_basis': basis,
                'image_status': 'explicit-text-only', 'retrieved_at': original['retrieved_at']}
    without_image = lambda p: {k: v for k, v in p.items() if k not in ('image', 'image_note')}
    if (digest(saved) != intake_id or saved['image'] is not None or
            digest(without_image(saved)) != digest(without_image(packet)) or
            digest(receipt) != digest(expected) or sha(captured['source.html']) != basis['source_sha256'] or
            sha(captured['rights.html']) != original['sha256']):
        raise ValueError('Original capture does not reproduce the predecessor')
    # Historical navigation removal is admissible only when BOTH extractions
    # reproduce byte-for-byte. The new review sees the current parser's result.
    source_raw, parsed = _reconstruct_official(saved, directory, saved)
    primary = packet['sources'][0]
    if source_raw != captured['source.html']:
        raise ValueError('Source capture moved during reconstruction')
    if any(primary.get(k) != v for k, v in parsed.items()):
        if not _archived_source_matches(source_raw, provider, primary, parsed):
            raise ValueError('Primary fields differ from reviewed capture')
        primary = dict(primary, text=parsed['text'])
    if (original['url'] != spec['rights_url'] or
            official.rights_text(captured['rights.html'], provider) != original['text']):
        raise ValueError('Captured grant differs from the current policy')
    return primary, {name: sha(value) for name, value in captured.items()}


def verify(record):
    from . import reviewed_correction as desk
    view = record['view']
    case_for(view['job_id'])
    desk.verify(record)


def assemble(store, identifier, state, raw):
    from . import reviewed_correction as desk
    data = dict(raw)
    choice = _object(data.pop('operator.json'))
    view = desk.prepare(store, identifier, state, data)['view']
    record = {'view': view, 'review': desk.decision(view, choice)}
    verify(record)
    return record


def notice(record):
    return {'kind': 'corrected', 'at': record['review']['reviewed_at'], 'note': record['view']['note']}


def exists(store):
    return (isinstance(getattr(store, 'db', None), sqlite3.Connection) and
            store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_corrections'").fetchone()
            is not None)


def pending(store):
    if not exists(store):
        return None
    rows = store.db.execute("SELECT * FROM source_corrections WHERE status NOT IN ('deployed','rolled_back','abandoned')").fetchall()
    if len(rows) > 1:
        raise ValueError('Multiple unresolved corrections')
    return dict(rows[0]) if rows else None


def restore(store, state, row):
    raw = {k: base64.b64decode(v, validate=True) for k, v in _object(row['inputs']).items()}
    record = assemble(store, row['job_id'], state, raw)
    if digest(record) != row['version'] or digest(record['review']) != row['review_sha']:
        raise ValueError('Correction version or predecessor moved')
    return record


def projections(store, state, version=None):
    if not exists(store):
        if version is not None:
            raise ValueError('No correction owner')
        return {}
    rows = list(store.db.execute("SELECT * FROM source_corrections WHERE status='deployed'"))
    if version is not None:
        owner = pending(store)
        if not owner or owner['version'] != version or owner['status'] != 'preparing':
            raise ValueError('Unowned correction preparation')
        rows.append(owner)
    result = {}
    for row in rows:
        if row['status'] == 'deployed':
            if (not re.fullmatch('[a-f0-9]{40}', row['remote_commit'] or '') or
                    type(row['run_id']) is not int or row['run_id'] <= 0):
                raise ValueError('Missing correction deployment proof')
            _sha(row['receipt_sha'])
        if row['job_id'] in result:
            raise ValueError('Duplicate active correction')
        result[row['job_id']] = restore(store, state, row)
    return result


def release_receipt(records, identifier, files, source_commit):
    record = records[identifier]
    view = record['view']
    return {'schema_version': 6, 'release_kind': 'source_correction', 'public_release_authorized': True,
            'hermes_step': 5, 'origin': ORIGIN, 'ga4_id': 'G-35XERS8V6J', 'source_commit': source_commit,
            'job_id': identifier, 'packet_sha256': digest(view['packet']), 'draft_sha256': digest(view['draft']),
            'image_sha256': (view['draft']['image'] or {}).get('sha256'), 'source_corrections': records,
            'correction_version': digest(record), 'files': files,
            'new_article_files': [view['route'][1:] + 'index.html']}


def receipt_binding(receipt):
    from .release_contract import receipt_media
    records = receipt['source_corrections']
    if not isinstance(records, dict) or not 1 <= len(records) <= 38:
        raise ValueError('Missing source correction history')
    for identifier, record in records.items():
        if identifier != record['view']['job_id']:
            raise ValueError('Correction job identity mismatch')
        verify(record)
    identifier = receipt['job_id']
    if receipt.get('release_kind') == 'source_correction':
        if (identifier not in records or not re.fullmatch('[a-f0-9]{40}', receipt['source_commit']) or
                digest(receipt) != digest(release_receipt(records, identifier, receipt['files'], receipt['source_commit']))):
            raise ValueError('Correction receipt identity mismatch')
        binding = {'image_sha256': receipt['image_sha256'], 'correction_version': receipt['correction_version'],
                   'release_kind': 'source_correction', 'files_sha256': digest(receipt['files'])}
    else:
        if identifier in records or 'correction_version' in receipt:
            raise ValueError('Ordinary receipt cannot own a correction')
        binding = receipt_media({k: v for k, v in receipt.items() if k != 'source_corrections'})
    return dict(binding, source_corrections_sha256=digest(records))


def check_story(html, record, files):
    from . import site, index_policy, seo, text_only
    from .release_contract import _check_reviewed_article, check_article
    view = record['view']
    route, packet, draft = view['route'], view['packet'], view['draft']
    canonical = ORIGIN + route
    modified, published = record['review']['reviewed_at'], view['published']
    metadata = {'canonical': canonical, 'datePublished': published,
                'dateModified': modified, 'notice': notice(record), 'source_correction': True}
    image = draft['image']
    if image is None:
        image_url = None
        text_only.validate_variant(packet, draft)
        text_only.check_html(html, dict(packet, article_status=notice(record)), draft, canonical, correction_route=route)
    elif image.get('hotlink'):
        image_url = image['url']
    else:
        image_url = '/mvp-assets/' + image['sha256'] + '.jpg'
        if files.get(image_url[1:]) != image['sha256']:
            raise ValueError('Correction image changed')
    if image is not None:
        check_article(html, packet, draft, canonical, source_correction=True)
    _check_reviewed_article(html, draft, packet['sources'], metadata, image_url)
    description = seo.article_description(draft['title'], draft['summary'], [p['text'] for p in draft['paragraphs']])
    head = seo.article_head(seo.meta_title(draft['title']), description, route, image_url=image_url,
                            published=timestamp(published).isoformat(), modified=timestamp(modified).isoformat(),
                            index=index_policy.indexable(route))
    title = '<title>' + site.esc(draft['title']) + ' · Uutistenlukija</title>'
    if (html.count(head) != 1 or html.count('data-source-correction="1"') != 1 or
            html.count('<title>') != 1 or title not in html):
        raise ValueError('Correction metadata changed')


def check_surfaces(root, record, files):
    from email.utils import format_datetime
    import json
    from xml.etree import ElementTree as ET
    from . import site, index_policy
    view = record['view']
    route, packet, draft = view['route'], view['packet'], view['draft']
    canonical = ORIGIN + route
    article = route[1:] + 'index.html'
    identifier = view['job_id']
    if [p for p in files if p.startswith('uutiset/') and p.endswith('-'+identifier[:12]+'/index.html')] != [article]:
        raise ValueError('Missing or duplicate correction path')
    html = (root / article).read_text()
    check_story(html, record, files)
    modified, published = record['review']['reviewed_at'], view['published']
    row = (f'<li><a href="{route}">{site.esc(draft["title"])}</a> – '
           f'korjattu {site.time_html(modified)}. {site.esc(view["note"])}</li>')
    listing = (root / 'korjaukset/index.html').read_text()
    if listing.count(row) != 1 or listing.count(f'href="{route}"') != 1:
        raise ValueError('Missing or ambiguous dated correction')
    search = json.loads((root / site.SEARCH_INDEX_PATH[1:]).read_text())
    if [s for s in search if s['path'] == route] != [
            {'path': route, 'published': site.semantic_datetime(published)[0],
             'summary': draft['summary'], 'title': draft['title']}]:
        raise ValueError('Correction search mismatch')
    items = ET.parse(root / 'rss.xml').findall('./channel/item')
    matched = [item for item in items if canonical in (item.findtext('link'), item.findtext('guid'))]
    expected = {'title': draft['title'], 'link': canonical, 'guid': canonical,
                'pubDate': format_datetime(timestamp(published)), 'description': draft['summary']}
    cat = site.category_display(draft.get('category'))
    if cat:
        expected['category'] = cat
    if (len(matched) != 1 or len(matched[0]) != len(expected) or
            {node.tag: node.text for node in matched[0]} != expected or
            matched[0].find('guid').get('isPermaLink') != 'true'):
        raise ValueError('Correction RSS mismatch')
    entries = ET.parse(root / 'sitemap.xml').findall('{*}url')
    if ([e.findtext('{*}lastmod') for e in entries if e.findtext('{*}loc') == canonical] !=
            ([modified] if index_policy.indexable(route) else [])):
        raise ValueError('Correction sitemap mismatch')


def require_idle(store):
    if pending(store):
        raise ValueError('Reconcile the pending source correction first')


def check_history(store, state, live):
    records = projections(store, state)
    if ('correction_version' in live or live.get('release_kind') == 'source_correction' or
            bool(records) != ('source_corrections_sha256' in live) or
            records and live['source_corrections_sha256'] != digest(records)):
        raise ValueError('Deployment source correction history changed')
