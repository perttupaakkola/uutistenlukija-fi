"""Explicit image-free publication. The existing text_only key is source provenance."""
import hashlib
import json
import re
from pathlib import Path

from .editorial import digest, validate_review

VARIANT = 'text-only-v1'
SCHEMA = 5
REVIEW_SHA = 'text_only_review_sha256'
# Explicit publishing scope; Fintraffic's canonical provider id includes -traffic.
IMAGE_FREE_PROVIDERS = ('fmi-warnings', 'fintraffic-traffic')


def forced(packet):
    return (eligible(packet) and
            packet['publication_basis'].get('provider') in IMAGE_FREE_PROVIDERS)


def enabled(config, packet=None):
    value = config.get('allow_text_only', False)
    if type(value) is not bool:
        raise ValueError('allow_text_only must be a boolean')
    if value and type(config.get('illustrations', True)) is not bool:
        raise ValueError('illustrations must be a boolean in optional image mode')
    return value or (packet is not None and forced(packet))


def eligible(packet):
    # Image-dependent intake (including MODIS) and private exercises never opt in.
    return (packet.get('fixture') is False and packet.get('private_only', False) is False
            and packet.get('historical_experiment', False) is False
            and isinstance(packet.get('publication_basis'), dict)
            and 'schema' not in packet and 'image' in packet)


def variant(packet):
    return {'mode': VARIANT, 'packet_sha256': digest(packet)}


def validate_variant(packet, draft):
    if ('publication_variant' in packet or not eligible(packet)
            or packet['image'] is not None or 'image' not in draft or draft['image'] is not None
            or draft.get('publication_variant') != variant(packet)
            or set(draft) - {'publication_variant', 'kind', 'title', 'summary',
                             'category', 'paragraphs', 'image'}
            or set(packet) & {'stock_image', 'image_sha256', 'image_backfill', 'pixel_review'}):
        raise ValueError('Invalid text-only draft or changed source packet')


def validate_decision(review, draft):
    if 'publication_variant' not in draft:
        if 'publication_variant' in review:
            raise ValueError('Unexpected publication variant in image review')
        return
    marker = draft['publication_variant']
    if (not isinstance(marker, dict) or marker.get('mode') != VARIANT
            or draft.get('image', False) is not None or review.get('image_retryable') is True
            or set(review) & {'archive_image_only', 'image', 'image_sha256', 'stock_image'}
            or (review['approved'] and review.get('publication_variant') != VARIANT)
            or review.get('publication_variant', VARIANT) != VARIANT):
        raise ValueError('Expected an independent text-only decision')


def reviewed_binding(binding, packet, draft, review):
    """Add the whole decision to both the immutable receipt and deployment evidence."""
    if 'publication_variant' not in draft:
        if 'publication_variant' in review:
            raise ValueError('Unbound publication variant')
        return binding
    validate_variant(packet, draft)
    if (not validate_review(review, draft)['approved'] or
            set(binding) != {'image_sha256', 'text_only'} or binding['image_sha256'] is not None):
        raise ValueError('Missing approved text-only publication evidence')
    return {**binding, REVIEW_SHA: digest(review)}


def original_packet(packet, state):
    """Recover only an exact captured null-image packet, including its intake note."""
    from .release_contract import _original_intake, verify_intake
    root = Path(state) / 'intake'
    if packet['image'] is not None:
        _, packet = _original_intake(packet, root)
    if not eligible(packet) or packet['image'] is not None:
        raise ValueError('Text-only publication requires explicit null-image intake')
    directory = root / digest(packet)
    saved = json.loads((directory / 'packet.json').read_text())
    receipt = json.loads((directory / 'receipt.json').read_text())
    if (not isinstance(receipt, dict) or digest(saved) != digest(packet)
            or receipt.get('packet_sha256') != digest(packet)
            or receipt.get('fixture') is not False
            or (packet.get('kind') != 'explainer' and (
                receipt.get('image_status') != 'explicit-text-only'
                or receipt.get('publication_basis') != packet['publication_basis']))):
        raise ValueError('Text-only intake record changed')
    basis = packet['publication_basis']
    if basis.get('policy') == 'official-text-v1':
        rights, = packet['supporting_documents']
        expected = dict(provider=basis['provider'], source_url=packet['sources'][0]['url'],
                        source_sha256=basis['source_sha256'], rights_url=rights['url'],
                        rights_sha256=rights['sha256'], retrieved_at=rights['retrieved_at'],
                        rights_text_sha256=hashlib.sha256(rights['text'].encode()).hexdigest())
        if any(receipt.get(k) != v for k, v in expected.items()):
            raise ValueError('Text-only source or rights receipt changed')
    verify_intake(packet, state)
    return packet


def deferred_original(job, packet, draft, state):
    """Old deferred refusals dropped image_note. Restore only with the matching audit."""
    review = json.loads(job['review'])
    if not isinstance(review, dict):
        raise ValueError('Malformed prior image refusal')
    sha = review.get('draft_sha256')
    if (job['id'] != digest(packet['story_key']) or not isinstance(sha, str)
            or not re.fullmatch('[0-9a-f]{64}', sha) or review.get('image_retryable') is not True):
        raise ValueError('Invalid prior image refusal')
    path = Path(state) / 'image-rejections' / job['id'] / (sha + '.json')
    history = json.loads(path.read_text())
    old_packet, old_draft = history['packet'], history['draft']
    if (history['review'] != review or old_draft.get('image') is None
            or {**old_packet, 'image': None} != packet or {**old_draft, 'image': None} != draft
            or validate_review(review, old_draft)['approved']):
        raise ValueError('Deferred image refusal does not match the saved text')
    validate_candidate(old_packet, old_draft, state)
    return original_packet(old_packet, state)


def validate_candidate(packet, draft, state):
    """Integrity failures are terminal for this attempt, never an image absence."""
    from .release_contract import media
    from .imagery import validate_pixel_review
    from .site import display_image
    media(packet, draft)
    image = draft['image']
    if image is not None:
        if 'image_note' in packet or not display_image(image):
            raise ValueError('Contradictory or excluded image record')
        validate_pixel_review(image, draft)
        if image.get('local_path'):
            data = (Path(state) / image['local_path']).read_bytes()
            if hashlib.sha256(data).hexdigest() != image['sha256']:
                raise ValueError('Reviewed image bytes changed')


def article_file(packet, draft):
    from .site import article_path
    return article_path({'id': digest(packet['story_key']), 'draft': draft, 'packet': packet}) + 'index.html'


def receipt_binding(receipt, binding, *, refresh=False):
    """No empty/foreign article list, downgraded schema, mixed media or correction."""
    packet, draft, review = (receipt[key] for key in ('packet', 'draft', 'review'))
    expected = reviewed_binding(binding, packet, draft, review)
    required = {'public_release_authorized', 'hermes_step', 'origin', 'ga4_id', 'source_commit',
                'job_id', 'schema_version', 'packet', 'draft', 'review', 'packet_sha256',
                'draft_sha256', 'new_article_files', 'files'} | set(expected)
    if refresh:
        required |= {'release_kind', 'anchor_job_id', 'anchor_article_file', 'style_sha256'}
    from .slugs import receipt_article_file
    path = receipt_article_file(receipt)
    if (REVIEW_SHA not in expected or set(receipt) != required
            or receipt['public_release_authorized'] is not True or receipt['hermes_step'] != 5
            or receipt['origin'] != 'https://uutistenlukija.fi' or receipt['ga4_id'] != 'G-35XERS8V6J'
            or receipt['job_id'] != digest(packet['story_key'])
            or not isinstance(receipt['source_commit'], str)
            or not re.fullmatch('[0-9a-f]{40}', receipt['source_commit'])
            or receipt['packet_sha256'] != digest(packet) or receipt['draft_sha256'] != digest(draft)
            or any(receipt[key] != value for key, value in expected.items())
            or receipt['new_article_files'] != ([] if refresh else [path])
            or (refresh and receipt['anchor_article_file'] != path)
            or not isinstance(receipt['files'], dict) or path not in receipt['files']
            or 'index.html' not in receipt['files']):
        raise ValueError('Text-only receipt identity mismatch')
    return expected


def check_state(store, job, packet, draft, *, deployed=False, remote_commit=None):
    """The supplied job, durable review input and any existing publication must agree."""
    current = store.get(job['id'])
    if (not current or current['status'] not in ('approved', 'rendered')
            or job.get('status') not in ('approved', 'rendered')
            or digest(json.loads(current['packet'])) != digest(packet)
            or digest(json.loads(current['draft'])) != digest(draft)
            or any(current[k] != job[k] for k in ('packet', 'draft', 'review', 'created_at'))
            or job['id'] != digest(packet['story_key']) or current['story_key'] != packet['story_key']
            or current['source_url'] != packet['sources'][0]['url']):
        raise ValueError('Text-only job differs from reviewed state')
    row = store.db.execute('SELECT * FROM publications WHERE job_id=?', (job['id'],)).fetchone()
    if remote_commit is not None and (row is None or row['remote_commit'] != remote_commit):
        raise ValueError('Text-only release commit changed')
    if (deployed and (row is None or row['status'] != 'deployed')) or (row is not None and (
            row['image_sha'] is not None or row['packet_sha'] != digest(packet)
            or row['draft_sha'] != digest(draft))):
        raise ValueError('Text-only publication identity changed')
    return row


def check_deployment(live, binding, job_id):
    if REVIEW_SHA not in binding and REVIEW_SHA not in live:
        return
    if (REVIEW_SHA not in binding or live.get('job_id') != job_id
            or any(k not in live or live[k] != v for k, v in binding.items())
            or set(live) & {'stock_image', 'data_chart', 'text_provenance', 'amendment', 'image_backfill_sha256'}):
        raise ValueError('Deployment text-only decision mismatch')


def check_html(html, packet, draft, canonical, *, correction_route=None):
    """The same visible, cited story and image-free metadata at build and readback."""
    from . import site, seo
    from .release_contract import (_amendment_fragment, _amendment_nodes, _amendment_one,
                                   _only_branding_images)
    route = correction_route or (canonical.removeprefix('https://uutistenlukija.fi') if canonical else
                                 '/' + article_file(packet, draft).removesuffix('index.html'))
    from .addresses import validate
    validate(digest(packet['story_key']), route.lstrip('/'))
    url = seo.SITE + route
    if (canonical is not None and canonical != url) or len(html) > 2_000_000:
        raise ValueError('Text-only canonical or article size mismatch')
    if not _only_branding_images(html) or any(marker in html.casefold() for marker in (
            'yksityinen esikatselu', 'tekstiversion yksityinen', 'tämä uutinen julkaistaan ilman kuvaa.',
            'ei kuvaa:', 'luonnos · julkaistu', 'noindex,nofollow', 'keksitty uutinen')):
        raise ValueError('Unexpected image or private notice on text-only page')

    nodes = list(_amendment_nodes(_amendment_fragment(html)))
    story = _amendment_one(nodes, 'article', 'single-article')
    children = list(_amendment_nodes(story))
    preview = seo.DEFAULT_PREVIEW_IMAGE if forced(packet) else None
    preview_tags = []
    for tag, attrs, _ in nodes:
        if tag == 'meta' and (attrs.get('property') == 'og:image' or attrs.get('name') == 'twitter:image'):
            expected_attrs = ({'property': 'og:image', 'content': preview} if
                              attrs.get('property') == 'og:image' else
                              {'name': 'twitter:image', 'content': preview})
            if not preview or attrs != expected_attrs:
                raise ValueError('Unexpected text-only social image')
            preview_tags.append(attrs.get('property') or attrs.get('name'))
            continue
        if (tag in ('figure', 'figcaption', 'picture', 'source', 'image', 'object', 'embed',
                    'video', 'iframe', 'style') or 'poster' in attrs or 'srcset' in attrs
                or 'background' in attrs or 'url(' in (attrs.get('style') or '').lower()
                or {'image-rights', 'image-note', 'article-hero', 'preview'} &
                   set((attrs.get('class') or '').split())
                or any((attrs.get(key) or '').lower().startswith(('og:image', 'twitter:image', 'image'))
                       and not (tag == 'meta' and attrs.get(key) in ('og:image', 'twitter:image')
                                and attrs.get('content') == seo.PUBLISHER_LOGO)
                       for key in ('name', 'property', 'itemprop'))
                or (tag == 'link' and attrs.get('as') == 'image')):
            raise ValueError('Unexpected media on text-only page')
    if sorted(preview_tags) != (['og:image', 'twitter:image'] if preview else []):
        raise ValueError('Missing or duplicated default social image')
    for node in nodes:
        if node is story or any(child is story for child in _amendment_nodes(node)):
            if (node[0] in ('template', 'head', 'noscript') or 'style' in node[1] or
                    'hidden' in node[1] or 'inert' in node[1] or node[1].get('aria-hidden') == 'true'):
                raise ValueError('Hidden text-only article')

    def match(tag, cls, expected):
        actual = _amendment_one(children, tag, cls)
        if actual != next(_amendment_nodes(_amendment_fragment(expected))):
            raise ValueError('Text-only reviewed content mismatch: ' + (cls or tag))
        return actual

    title = match('h1', None, '<h1>' + site.headline_html(draft['title']) + '</h1>')
    lead = match('p', 'lead', '<p class="lead">' + site.esc(draft['summary']) + '</p>')
    grid = _amendment_one(children, 'div', 'article-reading-grid')
    body = match('div', 'article-reading-main',
                 '<div class="article-reading-main"><div class="content">' +
                 site.article_paragraphs_html(route, packet, draft) + '</div>' +
                 site.earnings_baseline_html(packet) + '</div>')
    from .explainers import cited_sources
    sources = cited_sources(packet, draft)
    count = '1 uutislähde' if len(sources) == 1 else f'{len(sources)} uutislähdettä'
    evidence = match('div', 'article-evidence',
                     '<div class="article-evidence"><section class="sources"><h2>Lähteet</h2>'
                     f'<p class="source-count">{count}</p><ol>' + site.source_list_html(packet['sources'], draft) +

                     '</ol></section>' + site.reuse_rights_html(sources, correction=bool(correction_route)) +
                     site.article_correction_html() + ' ' + site.article_report_html() + '</div>')
    after = _amendment_one(children, 'div', 'article-afterword')
    if (title not in story[2] or lead not in story[2] or grid not in story[2]
            or body not in grid[2] or after not in grid[2] or evidence not in after[2]
            or grid[1] != {'class': 'article-reading-grid'} or after[1] != {'class': 'article-afterword'}):
        raise ValueError('Text-only article structure changed')

    # Extra prose cannot sit beside (or outside) the authenticated reading column.
    for parent, allowed in ((story, {'article-breadcrumb', 'article-kicker', 'article-meta',
                                     'article-status', 'lead', 'article-reading-grid'}),
                            (grid, {'article-reading-main', 'article-actions', 'article-afterword',
                                    'article-context'}), (after, {'article-evidence', 'related'})):
        seen = set()
        for child in parent[2]:
            if isinstance(child, str):
                if child.strip():
                    raise ValueError('Unexpected article prose')
                continue
            if child is title:
                continue
            classes = set(child[1].get('class', '').split()) & allowed
            if len(classes) != 1 or classes & seen:
                raise ValueError('Unexpected text-only article module')
            seen.update(classes)

    links = [a.get('href') for t, a, _ in nodes if t == 'link' and 'canonical' in a.get('rel', '').split()]
    cards = [a.get('content') for t, a, _ in nodes if t == 'meta' and a.get('name') == 'twitter:card']
    scripts = [n for n in nodes if n[0] == 'script' and n[1].get('type') == 'application/ld+json']
    if links != [url] or cards != ['summary_large_image' if preview else 'summary'] or len(scripts) != 1:
        raise ValueError('Text-only canonical or social metadata changed')
    payload = json.loads(''.join(scripts[0][2]))
    if not isinstance(payload, dict) or not isinstance(payload.get('datePublished'), str):
        raise ValueError('Text-only publication metadata missing')
    published = payload['datePublished']
    explainer = packet.get('kind') == 'explainer'
    meta = _amendment_one(children, 'p', 'article-meta')
    if (meta not in story[2] or meta[1].get('data-category') != draft['category']
            or '<span>Julkaistu&nbsp;' + site.time_html(published) + '</span>' not in html
            or explainer != ('<p class="article-kicker">Selittäjä</p>' in html)
            or html.count('data-article-kind="explainer"') != (2 if explainer else 0)):
        raise ValueError('Text-only visible publication metadata changed')
    description = seo.article_description(draft['title'], draft['summary'],
                                           [p['text'] for p in draft['paragraphs']])
    status = packet.get('article_status') or {}
    modified = (site.timestamp(status['at']).isoformat()
                if status.get('kind') in ('updated', 'corrected') else published)
    expected = seo.news_article_jsonld(draft['title'], description, route, published, modified,
        category='explainer' if explainer else draft['category'], sources=sources)
    if scripts[0] != next(_amendment_nodes(_amendment_fragment(expected))):
        raise ValueError('Text-only structured data differs from reviewed article')
