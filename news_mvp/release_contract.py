"""Explicit official-text provenance; legacy imaged releases keep their original meaning."""
from . import text_only
from .primary_data import reconstruct_primary, validate_binding
import hashlib
import json
import math
import re
from copy import deepcopy
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from .editorial import digest, validate_draft, validate_review

TEXT_POLICY = 'official-text-v1'
SHA = r'[0-9a-f]{64}'
# Mirrors validate_packet's hard cap: the official source plus up to 7 related corroborating
# sources. Kept here too so the release contract does not depend on the editor module.
MAX_PACKET_SOURCES = 8

# Reader-visible chrome may carry exactly these site-local assets, and only inside an
# outer header/footer. Anything else on a text-only page is editorial or foreign.
BRANDING_LOGO_SRCS = frozenset({
    '/mvp-assets/images/logo-compact.webp',
    '/assets/images/logo-compact.webp',
    '/mvp-assets/images/logo.png',
    '/assets/images/logo.png',
    '/mvp-assets/images/logo-light.png',
    '/assets/images/logo-light.png',
    '/mvp-assets/images/logo-dark.png',
    '/assets/images/logo-dark.png',
})
BRANDING_LOGO_SRC = '/mvp-assets/images/logo-light.png'
GENERATED_READER_CREDIT = 'AI-kuvitus'
_BRANDING_SECTIONS = ('header', 'footer')
_HTML_VOID_ELEMENTS = frozenset({
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
    'meta', 'param', 'source', 'track', 'wbr',
})


class _ImageSources(HTMLParser):
    """Collect <img> src/srcset plus whether the tag sits in header/footer chrome."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._open_elements = []
        self._blocked = 0
        self._picture = 0
        self.has_alternative = False
        self.images = []

    def _record(self, attrs, blocked=False):
        names = [name.lower() for name, _value in attrs]
        values = {name.lower(): value for name, value in attrs}
        self.images.append({
            'src': values.get('src'),
            'alt': values.get('alt'),
            'srcset': values.get('srcset'),
            'chrome': any(tag in _BRANDING_SECTIONS for tag, _blocks, _classes in self._open_elements)
                      and not blocked,
            'related': any(tag == 'section' and 'related' in classes
                           for tag, _blocks, classes in self._open_elements),
            'hero': any(tag == 'figure' and 'article-hero' in classes
                        for tag, _blocks, classes in self._open_elements),
            'width': values.get('width'),
            'height': values.get('height'),
            'duplicate': len(names) != len(set(names)),
            'alternative': self._picture > 0 or self.has_alternative,
        })

    def _start(self, tag, attrs, self_closing=False):
        values = {name.lower(): value for name, value in attrs}
        classes = (values.get('class') or '').split()
        blocks = int(tag in ('main', 'article'))
        if any(token == 'teaser' or 'teaser' in token or token == 'article' or token.startswith('article-')
               or token.endswith('-article') or token.startswith('portal-article') for token in classes):
            blocks += 1
        if tag == 'picture':
            self.has_alternative = True
        elif tag == 'source':
            self.has_alternative = True
        elif tag == 'img':
            self._record(attrs, self._blocked + blocks > 0)

        if tag not in _HTML_VOID_ELEMENTS and not self_closing:
            self._open_elements.append((tag, blocks, classes))
            self._blocked += blocks
            if tag == 'picture':
                self._picture += 1

    def handle_starttag(self, tag, attrs):
        self._start(tag.lower(), attrs)

    def handle_startendtag(self, tag, attrs):
        self._start(tag.lower(), attrs, self_closing=True)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _HTML_VOID_ELEMENTS or not self._open_elements:
            return
        if self._open_elements[-1][0] != tag:
            return
        _tag, blocks, _classes = self._open_elements.pop()
        self._blocked -= blocks
        if tag == 'picture':
            self._picture -= 1


_RELATED_SECTION = re.compile(r'<section class="related">.*?</section>', re.S)


def _without_related_stories(html):
    """The article page minus its 'Lue myös' links to other, separately reviewed stories."""
    return _RELATED_SECTION.sub('', html)


def _only_branding_images(html):
    """True when a page's only images are the exact logo asset inside header/footer.

    A text-only public page must not present any editorial or foreign picture. The
    brand logo is chrome, not content: it is accepted only at its exact site path and
    only while a header/footer element is open, so a look-alike path, an off-site
    source, a srcset alternate, or the same logo dropped into the article body all
    stay rejected.
    """
    parser = _ImageSources()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return False
    if parser.has_alternative:
        return False
    if any(
        image['src'] not in BRANDING_LOGO_SRCS or image['srcset'] is not None
        or not image['chrome'] or image['duplicate'] or image['alternative']
        for image in parser.images
    ):
        return False
    # Commented-out or otherwise unparsed image markup must not pass as branding.
    return html.lower().count('<img') == len(parser.images)

_STOCK_PROVENANCE_COMMON = {
    'provider', 'photo_id', 'photographer', 'photographer_url', 'photo_url',
    'query', 'retrieved_at', 'image_url',
}
_STOCK_IMAGE_COMMON = {
    'generated', 'url', 'source_url', 'stock_provenance',
    'stock_provenance_sha256', 'alt', 'caption', 'credit', 'license',
    'license_url', 'pixels', 'depicted',
}
_STOCK_UTC = re.compile(
    r'\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)\Z'
)


def _stock_nonempty(value, field):
    if not isinstance(value, str) or not value or not value.strip() or value != value.strip():
        raise ValueError(f'Invalid stock {field}')
    return value


def _stock_https(value, host, field, query=False):
    if not isinstance(value, str):
        raise ValueError(f'Invalid stock {field} URL')
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError(f'Invalid stock {field} URL') from None
    if (parsed.scheme != 'https' or parsed.hostname != host or
            parsed.username is not None or parsed.password is not None or
            port not in (None, 443) or not parsed.path or parsed.fragment or
            (query and not parsed.query)):
        raise ValueError(f'Invalid stock {field} URL')
    return parsed


def _stock_utm(value, host, field):
    parsed = _stock_https(value, host, field, query=True)
    try:
        query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise ValueError(f'Invalid stock {field} tracking') from None
    if (query.get('utm_source') != ['uutistenlukija'] or
            query.get('utm_medium') != ['referral']):
        raise ValueError(f'Invalid stock {field} tracking')
    return parsed


def _stock_photo_id(value, provider):
    if provider == 'unsplash':
        if (not isinstance(value, str) or
                not re.fullmatch(r'[A-Za-z0-9_-]{6,40}', value)):
            raise ValueError('Invalid stock photo_id')
        return value
    if provider in ('wikimedia', 'google', 'statfi', 'helsinki'):
        if (not isinstance(value, str) or not value.strip() or value != value.strip() or
                not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', value)):
            raise ValueError('Invalid open-source photo_id')
        return value
    if isinstance(value, bool) or (not isinstance(value, (int, str))):
        raise ValueError('Invalid stock photo_id')
    if isinstance(value, int):
        if value <= 0:
            raise ValueError('Invalid stock photo_id')
        return str(value)
    if not value.strip() or value != value.strip() or not value.isdigit() or int(value) <= 0:
        raise ValueError('Invalid stock photo_id')
    return value


def _stock_profile_url(value, host, field, provider):
    if provider == 'unsplash':
        parsed = _stock_utm(value, host, field)
        valid = re.fullmatch(r'/@[A-Za-z0-9._-]+/?', parsed.path)
    elif provider in ('wikimedia', 'google', 'statfi', 'helsinki'):
        parsed = _stock_https(value, host, field)
        valid = bool(parsed.path and parsed.path != '/')
    else:
        parsed = _stock_https(value, host, field)
        valid = bool(re.fullmatch(r'/@[A-Za-z0-9._-]+/?', parsed.path))
    if not valid:
        raise ValueError(f'Invalid stock {field} identity')
    return parsed


def _stock_photo_url(value, host, photo_id, provider):
    parsed = _stock_utm(value, host, 'photo_url') if provider == 'unsplash' else _stock_https(
        value, host, 'photo_url')
    path = parsed.path.rstrip('/')
    if provider == 'unsplash':
        prefix = '/photos/'
        slug = path[len(prefix):] if path.startswith(prefix) else ''
        valid = bool(slug and '/' not in slug and (slug == photo_id or slug.endswith('-' + photo_id)))
    elif provider == 'pexels':
        prefix = '/photo/'
        slug = path[len(prefix):] if path.startswith(prefix) else ''
        valid = bool(slug and '/' not in slug and (slug == photo_id or slug.endswith('-' + photo_id)))
    elif provider == 'wikimedia':
        valid = path.startswith('/wiki/File:') and len(path) > len('/wiki/File:')
    else:
        # Google Custom Search links are the reviewed source page and may use any public HTTPS
        # path; the separate image URL and licence URL still have to be recorded below.
        valid = bool(path and path != '/')
    if not valid:
        raise ValueError('Invalid stock photo_url identity')
    return parsed


def _stock_image_url(value, host, field):
    parsed = _stock_https(value, host, field)
    if not parsed.path or parsed.path == '/':
        raise ValueError(f'Invalid stock {field} URL')
    return parsed


def _stock_retrieved_at(value):
    if not isinstance(value, str) or not _STOCK_UTC.fullmatch(value):
        raise ValueError('Invalid stock retrieved_at')
    try:
        parsed = datetime.fromisoformat(value[:-1] + '+00:00' if value.endswith('Z') else value)
    except ValueError:
        raise ValueError('Invalid stock retrieved_at') from None
    if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError('Invalid stock retrieved_at')


def _stock_pixels(value):
    if not isinstance(value, dict) or set(value) != {'width', 'height', 'mode', 'variance'}:
        raise ValueError('Malformed stock pixels')
    for field in ('width', 'height'):
        dimension = value[field]
        if not isinstance(dimension, int) or isinstance(dimension, bool) or dimension <= 0:
            raise ValueError(f'Invalid stock pixel {field}')
    if not isinstance(value['mode'], str) or not value['mode'] or value['mode'] != value['mode'].strip():
        raise ValueError('Invalid stock pixel mode')
    variance = value['variance']
    values = variance if isinstance(variance, (list, tuple)) else (variance,)
    if not values or any(
            isinstance(item, bool) or not isinstance(item, (int, float)) or
            not math.isfinite(item) or item < 0
            for item in values):
        raise ValueError('Invalid stock pixel variance')


def _stock_depicted(value):
    if value is not None and not isinstance(value, str):
        raise ValueError('Invalid stock depicted field')


def stock_binding(image):
    """Validate and return the complete reviewed stock-image binding.

    The returned value deliberately retains every reviewed image field, not merely its
    provider and hash, so a receipt cannot silently downgrade rights or identity metadata.
    """
    if not isinstance(image, dict) or not isinstance(image.get('stock_provenance'), dict):
        raise ValueError('Missing stock image provenance')
    provenance = image['stock_provenance']
    provider = provenance.get('provider')
    if provider not in ('unsplash', 'pexels', 'wikimedia', 'google', 'statfi', 'helsinki'):
        raise ValueError('Unsupported stock image provider')

    expected_provenance = set(_STOCK_PROVENANCE_COMMON)
    if provider == 'unsplash':
        expected_provenance.add('download_tracking')
    elif provider in ('wikimedia', 'google', 'statfi', 'helsinki'):
        expected_provenance.update({'license', 'license_url'})
        if 'attribution' in provenance:
            expected_provenance.add('attribution')
            attribution = provenance['attribution']
            if (not isinstance(attribution, dict) or
                    set(attribution) not in ({'title', 'changes'}, {'title','changes','source_credit'})):
                raise ValueError('Incomplete open-source attribution notice')
            for field in attribution:
                if len(_stock_nonempty(attribution[field], 'attribution '+field)) > 500:
                    raise ValueError('Oversized open-source attribution notice')
    if provider == 'statfi':
        expected_provenance.add('chart_evidence')
    if provider == 'helsinki':
        expected_provenance.add('news_evidence')
    if set(provenance) != expected_provenance:
        raise ValueError('Unexpected stock provenance fields')
    if provider == 'statfi':
        from .source_charts import validate_provenance
        validate_provenance(provenance)
    if provider == 'helsinki':
        from .source_news_images import validate_provenance
        validate_provenance(provenance)

    photo_id = _stock_photo_id(provenance['photo_id'], provider)
    photographer = _stock_nonempty(provenance['photographer'], 'photographer')
    profile_parts = urlsplit(provenance['photographer_url'])
    profile_host = profile_parts.hostname
    if provider == 'unsplash':
        profile_host = 'unsplash.com'
    elif provider == 'pexels':
        profile_host = 'www.pexels.com'
    elif provider == 'wikimedia':
        profile_host = 'commons.wikimedia.org'
    _stock_profile_url(provenance['photographer_url'], profile_host, 'photographer_url', provider)
    photo_parts = urlsplit(provenance['photo_url'])
    photo_host = photo_parts.hostname
    if provider == 'unsplash':
        photo_host = 'unsplash.com'
    elif provider == 'pexels':
        photo_host = 'www.pexels.com'
    elif provider == 'wikimedia':
        photo_host = 'commons.wikimedia.org'
    _stock_photo_url(
        provenance['photo_url'],
        photo_host,
        photo_id,
        provider,
    )
    _stock_nonempty(provenance['query'], 'query')
    _stock_retrieved_at(provenance['retrieved_at'])
    image_parts = urlsplit(provenance['image_url'])
    image_host = image_parts.hostname
    if provider == 'unsplash':
        image_host = 'images.unsplash.com'
    elif provider == 'pexels':
        image_host = 'images.pexels.com'
    elif provider == 'wikimedia':
        image_host = 'upload.wikimedia.org'
    _stock_image_url(provenance['image_url'], image_host, 'image_url')
    if provider in ('wikimedia', 'google', 'statfi', 'helsinki'):
        _stock_nonempty(provenance['license'], 'provenance license')
        _stock_https(provenance['license_url'], urlsplit(provenance['license_url']).hostname,
                     'provenance license_url')

    if provider == 'unsplash':
        tracking = provenance['download_tracking']
        if not isinstance(tracking, dict) or set(tracking) != {'url', 'successful'}:
            raise ValueError('Malformed stock download tracking')
        if tracking['successful'] is not True:
            raise ValueError('Stock download was not tracked successfully')
        tracking_url = _stock_https(
            tracking['url'], 'api.unsplash.com', 'download_tracking.url'
        )
        if tracking_url.path != f'/photos/{photo_id}/download':
            raise ValueError('Stock download identity mismatch')
    if not isinstance(image.get('stock_provenance_sha256'), str) or not re.fullmatch(
            SHA, image['stock_provenance_sha256']):
        raise ValueError('Malformed stock provenance hash')
    if image['stock_provenance_sha256'] != digest(provenance):
        raise ValueError('Stock provenance hash mismatch')

    review_fields = set(image) & {'classifier_output', 'relevance_check'}
    if review_fields and review_fields != {'classifier_output', 'relevance_check'}:
        raise ValueError('Incomplete image classifier provenance')
    if provider in ('wikimedia', 'google', 'statfi', 'helsinki') and review_fields != {
            'classifier_output', 'relevance_check'}:
        raise ValueError('Open-source image lacks classifier provenance')
    if review_fields:
        from .imagery import validate_image_decision, validate_relevance_record
        validate_image_decision(image['classifier_output'])
        validate_relevance_record(image['relevance_check'])
    if provider == 'unsplash':
        expected_image = _STOCK_IMAGE_COMMON | {'hotlink'}
    else:
        expected_image = _STOCK_IMAGE_COMMON | {'local_path', 'sha256'}
        if 'hotlink' in image:
            expected_image.add('hotlink')
    expected_image |= review_fields
    if provider == 'pexels' and 'license_evidence' in image:
        from .pexels_rights import validate as validate_pexels_rights
        rights = validate_pexels_rights(image['license_evidence'], {
            'photo_id': photo_id, 'photo_page': provenance['photo_url'],
            'name': photographer, 'profile': provenance['photographer_url'],
            'image_url': provenance['image_url'],
        })
        if (image['license'], image['license_url']) != (rights['license'], rights['license_url']):
            raise ValueError('Pexels exact-file licence mismatch')
        expected_image.add('license_evidence')
    if 'pixel_review' in image:
        from .imagery import validate_pixel_review
        validate_pixel_review(image)
        expected_image.add('pixel_review')
    if image.get('classifier_output', {}).get('version') == 'article-first-v1':
        from .imagery import validate_selection_evidence
        validate_selection_evidence(image)
        expected_image.add('selection_evidence')
    elif 'selection_evidence' in image:
        raise ValueError('Archive image cannot claim a new selection audit')
    if set(image) != expected_image:
        raise ValueError('Unexpected stock image fields')
    if image['generated'] is not False:
        raise ValueError('Stock image must not be generated')
    _stock_pixels(image['pixels'])
    _stock_depicted(image['depicted'])
    for field in ('alt', 'caption', 'credit', 'license', 'license_url', 'url', 'source_url'):
        _stock_nonempty(image[field], field)
    if image['source_url'] != provenance['photo_url']:
        raise ValueError('Stock source URL mismatch')
    if provider == 'statfi':
        from .source_charts import CAPTION, CREDIT
        if image['caption'] != CAPTION or image['credit'] != CREDIT:
            raise ValueError('Invalid source-chart credit or caption')
    elif image['caption'] not in {
            'Kuvituskuva. Kuva ei esitä uutisen tapahtumaa.',
            'Arkistokuva artikkelin aiheesta.',
            'Arkistokuva. Kuva ei esitä uutisen tapahtumaa.',
            'Arkistokuva artikkelin aiheesta. Kuva ei esitä uutisen tapahtumapaikkaa.',
    }:
        raise ValueError('Stock image caption is invalid')
    provider_label = {
        'unsplash': 'Unsplash', 'pexels': 'Pexels', 'wikimedia': 'Wikimedia Commons',
        'google': 'Google Custom Search', 'statfi': 'Tilastokeskus', 'helsinki': 'Helsingin kaupunki',
    }[provider]
    if provider == 'helsinki' and image['credit'] != f'Kuva: Helsingin kaupunki / {photographer}':
        raise ValueError('Related-news source and photographer credit required')
    if provider not in ('statfi','helsinki') and image['credit'] != f'Photo by {photographer} on {provider_label}':
        raise ValueError('Stock image credit is invalid')

    if provider == 'unsplash':
        if image['license'] != 'Unsplash License' or image['license_url'] != 'https://unsplash.com/license':
            raise ValueError('Unsplash license is invalid')
        if image['url'] != provenance['image_url'] or image['hotlink'] is not True:
            raise ValueError('Unsplash image URL/hotlink mismatch')
    else:
        # Existing reviewed Pexels records retain their legacy shape. Every new
        # selection carries exact-file evidence; CC0 may never use the old shape.
        if provider == 'pexels' and 'license_evidence' not in image and (
                image['license'] != 'Pexels License' or
                image['license_url'] != 'https://www.pexels.com/license/'):
            raise ValueError('Pexels license is invalid')
        if provider in ('wikimedia', 'google', 'statfi', 'helsinki'):
            _stock_nonempty(image['license'], 'open-source license')
            _stock_https(image['license_url'], urlsplit(image['license_url']).hostname,
                         'open-source license_url')
            if (image['license'] != provenance['license'] or
                    image['license_url'] != provenance['license_url']):
                raise ValueError('Open-source licence provenance mismatch')
        if not isinstance(image['sha256'], str) or not re.fullmatch(SHA, image['sha256']):
            raise ValueError('Local open-source image hash is invalid')
        if image['local_path'] != f"media/{image['sha256']}.jpg":
            raise ValueError('Local open-source image path is invalid')
        if image['url'] != f"https://uutistenlukija.fi/media/{image['sha256']}.jpg":
            raise ValueError('Local open-source image URL is invalid')
        if 'hotlink' in image and image['hotlink'] is not False:
            raise ValueError('Pexels image must not be hotlinked')

    return deepcopy(image)


AMENDMENT_RELEASE = 'published-amendment-release-v1'


def _amendment_media(packet, draft, policy_gate):
    """Pure candidate contract; no intake reconstruction, authority or CAS.

    Raw JSON strings retain capture/preparation byte identities. Only the
    installed review-envelope shape is supported; unknown projections refuse.
    """
    from .amendment_review import build_review_envelope
    from .editorial import encode
    from .amendment_preparation import _object
    from .imagery import validate_pixel_review, validate_selection_evidence

    fields = {'schema', 'preparation_json', 'capture_json', 'selection', 'selection_json',
              'reviewer_prompt', 'final_review_input', 'final_review_result', 'version'}
    if set(packet) != fields:
        raise ValueError('Unsupported amendment release fields')
    raw = packet['preparation_json']
    if not isinstance(raw, str) or len(raw.encode()) > 256 * 1024:
        raise ValueError('Unbounded amendment preparation')
    envelope = build_review_envelope(raw.encode())
    artifact = envelope['preparation']
    captures = packet['capture_json']
    if not isinstance(captures, dict) or set(captures) != {'original', 'update'}:
        raise ValueError('Missing exact amendment capture bytes')
    for role, capture in artifact['captures'].items():
        values = captures[role]
        if not isinstance(values, dict) or set(values) != {'packet', 'receipt'}:
            raise ValueError('Missing capture packet/receipt bytes')
        for key in ('packet', 'receipt'):
            value = values[key]
            if (not isinstance(value, str) or len(value.encode()) > 64 * 1024 or
                    hashlib.sha256(value.encode()).hexdigest() != capture['binding'][key+'_sha256'] or
                    _object(value.encode()) != capture[key]):
                raise ValueError('Amendment capture bytes changed')
        validation = capture['validation_draft']
        captured_packet = capture['packet']
        if (captured_packet.get('publication_basis', {}).get('provider') != 'vantaa' or
                captured_packet.get('image') is not None or
                captured_packet.get('schema') == AMENDMENT_RELEASE):
            raise ValueError('Only ordinary image-null Vantaa captures are supported')
        if 'image' not in validation or validation['image'] is not None:
            raise ValueError('Capture validation requires explicit null image')
        media(captured_packet, validation, policy_gate=policy_gate)
    if (artifact['predecessor']['job']['status'] != 'rendered' or
            artifact['predecessor']['publication']['status'] != 'deployed' or
            artifact['captures']['original']['packet']['story_key'] != artifact['identity']['story_key'] or
            artifact['captures']['original']['packet']['sources'][0]['url'] ==
            artifact['captures']['update']['packet']['sources'][0]['url']):
        raise ValueError('Unsupported amendment predecessor/capture identity')
    selection = packet['selection']
    if (not isinstance(selection, dict) or selection.get('status') != 'selection_completed' or
            selection.get('draft_sha256') != digest(envelope['final_draft'])):
        raise ValueError('Amendment selection predecessor draft mismatch')
    selection_raw = packet['selection_json']
    if (not isinstance(selection_raw, str) or len(selection_raw.encode()) > 128 * 1024 or
            _object(selection_raw.encode()) != selection or
            selection.get('preparation_sha256') != hashlib.sha256(raw.encode()).hexdigest() or
            any(selection.get(key) is not False for key in ('activation', 'release_authorization'))):
        raise ValueError('Amendment raw selection/preparation binding mismatch')
    selection_bytes_sha = hashlib.sha256(selection_raw.encode()).hexdigest()
    image = stock_binding(selection.get('image'))
    if selection.get('selected_image_sha256') != image.get('sha256'):
        raise ValueError('Amendment selected image binding mismatch')
    if image['stock_provenance']['provider'] in ('helsinki', 'statfi'):
        raise ValueError('Amendment source-image relation is unsupported')
    final = deepcopy(envelope['final_draft'])
    final['image'] = image
    validate_pixel_review(image, final)
    validate_selection_evidence(image, final)
    sources = []
    for citation in artifact['citations']:
        source = deepcopy(citation['capture_source'])
        source['id'] = citation['id']
        sources.append(source)
    # Validator view only, not an ordinary corroboration/intake packet.
    validate_draft(final, {'sources': sources, 'image': image})
    envelope['final_draft'] = final
    envelope['final_image'] = deepcopy(image)
    envelope['bindings']['final_draft_sha256'] = digest(final)
    envelope['bindings']['final_image_sha256'] = digest(image)
    request = packet['final_review_input']
    if not isinstance(request, dict) or set(request) != {'source_packet', 'context', 'draft', 'draft_sha256'}:
        raise ValueError('Amendment final review wrapper required')
    reviewed = request['source_packet']
    if not isinstance(reviewed, dict):
        raise ValueError('Amendment review envelope required')
    assessment = reviewed.get('independent_image_assessment')
    if (not isinstance(assessment, dict) or len(encode(assessment).encode()) > 8192 or
            assessment.get('selected_sha256') != image['sha256'] or
            assessment.get('independent_pixel_verdict') != 'ACCEPTED_FOR_ARCHIVAL_MANOR_CONTEXT_ONLY' or
            assessment.get('local_image_sha256_verified') is not True or
            type(assessment.get('fit_score')) is not int or not 8 <= assessment['fit_score'] <= 10 or
            any(assessment.get(k) is not False for k in ('activation', 'normal_approval', 'release')) or
            type(assessment.get('reader_exposure_actions')) is not int or assessment['reader_exposure_actions'] != 0):
        raise ValueError('Unsupported independent combined image assessment')
    envelope['schema'] = 'private-amendment-combined-review-envelope-v1'
    envelope['scope'] = 'COMBINED FINAL TEXT AND IMAGE REVIEW; NO ACTIVATION OR RELEASE AUTHORITY'
    envelope['validation']['capture_reconstruction'] = 'Both exact original captures passed media(policy_gate=True) and verify_intake in this execution'
    envelope['validation']['exact_final_image_execution'] = 'Fresh installed article-first selection and pixel review, validated against complete final draft; exact local image SHA verified'
    # Preserve the observations actually reviewed, never manufacture a replacement.
    envelope['independent_image_assessment'] = deepcopy(assessment)
    envelope['selection_bytes_sha256'] = selection_bytes_sha
    context = {'operation': 'published_amendment_combined_review',
               'review_envelope_sha256': digest(envelope),
               'original_canonical': envelope['public_metadata']['canonical'],
               'source_relationship': envelope['source_relationship'],
               'actual_diff': envelope['actual_diff'],
               'normal_activation': False, 'release_authorization': False}
    if (draft != final or request != {'source_packet': envelope, 'context': context,
                                     'draft': final, 'draft_sha256': digest(final)}):
        raise ValueError('Amendment final draft/review envelope changed')
    result = packet['final_review_result']
    if (not isinstance(result, dict) or result.get('status') != 'completed' or
            result.get('combined_model_approval') is not True or
            result.get('final_draft_sha256') != digest(final) or
            result.get('preparation_sha256') != hashlib.sha256(raw.encode()).hexdigest() or
            result.get('selection_bytes_sha256') != selection_bytes_sha or
            result.get('image_sha256') != image['sha256'] or
            result.get('review_envelope_sha256') != digest(envelope) or
            any(result.get(key) is not False for key in (
                'activation', 'release_authorization', 'production_state_writes',
                'normal_approval_installed')) or
            not validate_review(result.get('review'), final)['approved']):
        raise ValueError('Unapproved or relabeled amendment review result')
    # Narrow historical source pin. Supplied UTF-8 bytes are immutable under this
    # pin; no git execution, environment files or credential-bearing loader.
    # This proves receipt consistency, NOT cryptographic model authentication or
    # source-HTML/intake verification. Caller-created matching receipts remain
    # forgeable without an independently authenticated execution attestation.
    prompt = packet['reviewer_prompt']
    source_ref = '35b2f5a812e4de81621d928c48528b0ea9c83710'
    prompt_sha = 'b9e9f4e1e4aa2a38fca7e4e089f0b9ed818be86c83693ea6d35cba82f71f5269'
    if (not isinstance(prompt, dict) or set(prompt) != {'source_ref', 'text', 'sha256'} or
            prompt['source_ref'] != source_ref or result.get('source_ref') != source_ref or
            not isinstance(prompt['text'], str) or len(prompt['text'].encode()) > 32 * 1024 or
            prompt['sha256'] != prompt_sha or hashlib.sha256(prompt['text'].encode()).hexdigest() != prompt_sha):
        raise ValueError('Amendment reviewer prompt source pin mismatch')
    call = result.get('same_call_receipt')
    expected_prompt = hashlib.sha256((prompt['text']+'\n\nINPUT JSON:\n'+encode(request)).encode()).hexdigest()
    if (not isinstance(call, dict) or call.get('role') != 'reviewer' or
            type(call.get('exit_code')) is not int or call['exit_code'] != 0 or
            not isinstance(call.get('session_id'), str) or not call['session_id'].strip() or
            len(call['session_id']) > 256 or call.get('prompt_sha256') != expected_prompt or
            call.get('response_sha256') != digest(result['review'])):
        raise ValueError('Missing or foreign amendment same-call receipt')
    evidence = artifact['evidence']
    predecessor = {key: evidence[key] for key in (
        'predecessor_packet_sha256', 'predecessor_draft_sha256',
        'predecessor_publication_sha256')}
    content = {'job_id': evidence['job_id'], 'predecessor': predecessor,
               'preparation_sha256': hashlib.sha256(raw.encode()).hexdigest(),
               'captures': {role: deepcopy(c['binding']) for role, c in artifact['captures'].items()},
               'selection_sha256': digest(selection), 'selection_bytes_sha256': selection_bytes_sha,
               'review_input_sha256': digest(request),
               'review_result_sha256': digest(result), 'draft_sha256': digest(final),
               'image_sha256': digest(image), 'public_metadata': deepcopy(envelope['public_metadata'])}
    version = packet['version']
    if (not isinstance(version, dict) or set(version) != {'id', 'content_sha256', 'predecessor'} or
            version['predecessor'] != predecessor or version['content_sha256'] != digest(content) or
            version['id'] != 'sha256:'+digest(content)):
        raise ValueError('Amendment version/predecessor binding mismatch')
    return {'image_sha256': image.get('sha256') or image['pixel_review']['image_sha256'],
            'stock_image': image, 'amendment': {'schema': AMENDMENT_RELEASE,
                'version': deepcopy(version), **content}}


class PolicyChanged(ValueError):
    """The story was captured under a source policy that is no longer the current one."""


def _release_policy(basis):
    """The policy a release is bound to: the one named by its own capture.

    With the gate on this equals today's policy (checked above every use). With it off the
    article was already released, and stamping TODAY'S digest on it made the evidence of a
    release in flight change whenever a source was added (23 Dec 2026).
    """
    value = basis.get('policy_sha256')
    if not isinstance(value, str) or not re.fullmatch(SHA, value):
        raise ValueError('Missing release policy identity')
    return value


def media(packet, draft, policy_gate=True):
    if packet.get('schema') == AMENDMENT_RELEASE:
        return _amendment_media(packet, draft, policy_gate)
    if any(key in packet for key in ('preparation_json', 'capture_json', 'final_review_input',
                                     'final_review_result', 'version')):
        raise ValueError('Amendment release marker missing or unsupported')
    validate_draft(draft, packet)
    if policy_gate:
        from .explainers import validate_cited_sources
        validate_cited_sources(packet, draft)
    if packet.get('fixture') is not False or packet.get('private_only') is True:
        raise ValueError('Fixture/private-only packet cannot be public')
    # An official release is a packet carrying a text publication_basis. It must satisfy the
    # full text policy/provider/source/reuse/rights contract below whether or not the draft
    # also carries an image, so a generated illustration can never displace text provenance.
    official = packet.get('publication_basis') is not None
    image_sha256 = None
    image = draft.get('image')
    stock = None
    chart = None
    if image is not None:
        if set(image) & {'kind', 'chart_provenance', 'chart_provenance_sha256'}:
            from .statfi_charts import validate as validate_data_chart
            chart = validate_data_chart(image, draft, packet)
        if 'stock_provenance' in image or 'stock_provenance_sha256' in image:
            stock = stock_binding(image)
            if stock['stock_provenance']['provider'] == 'helsinki':
                from .source_news_images import validate_relation
                validate_relation(stock['stock_provenance'], packet, draft)
    if policy_gate:
        from .source_policy import check_copy
        check_copy(packet, draft)
    if image is not None:
        # An official text source cannot authorise a third-party IMAGE: its reuse terms cover
        # its text, not its photography, so a scraped source image has no licence basis.
        # A generated image is different in kind: it has no third-party photograph right to
        # infer from the source text. It is admitted only
        # when it carries the full generation provenance recorded by news_mvp/imagery.py, and
        # its article carries the exact generated-image credit.
        generated = image.get('generated') is True
        if official and not generated and stock is None and chart is None:
            raise ValueError('Text-only policy cannot authorize a third-party image')
        if stock is not None:
            image_sha256 = stock.get('sha256')
        else:
            sha = image.get('sha256', '')
            if not re.fullmatch(SHA, sha) or image.get('local_path') != f'media/{sha}.jpg':
                raise ValueError('Required reviewed local image is absent')
            if generated:
                for field in ('model', 'prompt_sha256', 'prompt_version', 'subject'):
                    if not image.get(field):
                        raise ValueError(f'Generated image is missing its {field} provenance')
                if not re.fullmatch(SHA, str(image.get('prompt_sha256'))):
                    raise ValueError('Generated image prompt hash is malformed')
                if 'AI' not in str(image.get('credit', '')):
                    raise ValueError('Generated image must be credited as AI-generated')
            image_sha256 = sha
        if not official:
            # The packet claims no text policy, so it has no text provenance to bind; the
            # image-only binding is labelled as such instead of leaving the field absent.
            result = {'image_sha256': image_sha256, 'text_provenance': 'not-applicable'}
            if stock is not None:
                result['stock_image'] = stock
            return result
    if packet.get('kind') == 'explainer':
        from .explainers import (KIND, POLICY as EXPLAINER_POLICY, OFFICIAL_DOMAINS,
                                 TEXT_BLOCKED_DOMAINS, _domain, _domain_matches,
                                 policy_digest, validate_primary_relevance)
        basis = packet.get('publication_basis')
        sources = packet.get('sources')
        if (packet.get('kind') != KIND or not isinstance(basis, dict) or
                basis.get('policy') != EXPLAINER_POLICY or
                (policy_gate and basis.get('policy_sha256') != policy_digest()) or
                not isinstance(sources, list) or not 2 <= len(sources) <= 6 or
                packet.get('story_key', '').startswith('explainer:') is False):
            raise ValueError('Missing exact explainer source policy')
        hashes = basis.get('source_sha256')
        if not isinstance(hashes, dict) or set(hashes) != {source.get('id') for source in sources}:
            raise ValueError('Explainer source capture identities are missing')
        for index, source in enumerate(sources):
            domain = _domain(source.get('url'))
            if (not re.fullmatch(SHA, str(hashes.get(source.get('id'), ''))) or
                    hashes[source['id']] != hashlib.sha256(source.get('text', '').encode()).hexdigest() or
                    _domain_matches(domain, TEXT_BLOCKED_DOMAINS)):
                raise ValueError('Explainer source is blocked or differs from its capture')
            if index == 0:
                if (source.get('id') != 'A' or source.get('primary') is not True or
                        source.get('primary_type') not in
                        ('official_document', 'original_reporting') or
                        (source.get('primary_type') == 'official_document' and
                         not _domain_matches(domain, OFFICIAL_DOMAINS)) or
                        (source.get('primary_type') == 'original_reporting' and
                         _domain_matches(domain, OFFICIAL_DOMAINS))):
                    raise ValueError('Explainer source A is not a valid primary source')
            elif source.get('related') is not True:
                raise ValueError('Explainer reports must be marked as related evidence')
        if not any(source.get('news_hook') is True for source in sources[1:]):
            if sources[0].get('news_hook') is not True:
                raise ValueError('Explainer has no marked news hook')
        validate_primary_relevance(basis.get('topic_title'), sources[0],
                                   basis.get('primary_relevance'))
        if policy_gate:
            from .explainers import validate_supplementary_relevance
            validate_supplementary_relevance(basis.get('topic_title'), sources,
                                             basis.get('supplementary_relevance'))
        result = {'image_sha256': image_sha256, 'text_only': {
            'policy': EXPLAINER_POLICY, 'policy_sha256': _release_policy(basis),
            'provenance_sha256': digest({'basis': basis, 'sources': sources})}}
        if stock is not None:
            result['stock_image'] = stock
        return result
    if packet.get('kind') == 'earnings':
        from .earnings import policy as earnings_policy, policy_digest as earnings_digest, figure_check
        spec = earnings_policy()
        basis = packet.get('publication_basis', {})
        sources = packet.get('sources', [])
        report = packet.get('earnings')
        if (basis.get('policy') != spec['mode'] or
                (policy_gate and basis.get('policy_sha256') != earnings_digest()) or
                basis.get('provider') != 'earnings' or len(sources) != 1 or
                not isinstance(report, dict)):
            raise ValueError('Missing exact earnings source policy')
        wire = spec['feeds'].get(basis.get('wire_provider'))
        source = sources[0]
        company = next((row for row in spec['companies']
                        if row['name'] == report.get('company')), None)
        if (wire is None or company is None or
                not re.fullmatch(wire['article_pattern'], source.get('url', '')) or
                source.get('publisher') != f"Lähde: {company['name']} (pörssitiedote)" or
                packet.get('story_key') !=
                f"earnings:{company['name']}:{report.get('period_end')}" or
                not re.fullmatch(SHA, str(basis.get('source_sha256', ''))) or
                basis.get('source_fields_sha256') != digest(source)):
            raise ValueError('Earnings source provenance mismatch')
        figure_check(draft, packet)
        result = {'image_sha256': image_sha256, 'text_only': {
            'policy': spec['mode'], 'policy_sha256': _release_policy(basis),
            'provenance_sha256': digest({'basis': basis, 'source': source,
                                         'earnings': report,
                                         'baseline': packet.get('earnings_baseline'),
                                         'guidance': packet.get('guidance_check')})}}
        if stock is not None:
            result['stock_image'] = stock
        return result
    if packet.get('kind') == 'weekly-economy':
        from .weekly_economy import (figure_check, policy as weekly_policy,
                                     policy_digest as weekly_digest)
        spec = weekly_policy()
        basis = packet.get('publication_basis', {})
        sources = packet.get('sources', [])
        hashes = basis.get('source_sha256')
        captures = basis.get('capture_sha256')
        if (basis.get('policy') != spec['mode'] or
                (policy_gate and basis.get('policy_sha256') != weekly_digest()) or
                basis.get('provider') != 'weekly-economy' or
                not isinstance(sources, list) or not 1 <= len(sources) <= 12 or
                not isinstance(hashes, dict) or
                set(hashes) != {source.get('id') for source in sources} or
                not isinstance(captures, dict) or not captures or
                any(not re.fullmatch(SHA, str(value)) for value in captures.values()) or
                basis.get('source_fields_sha256') != digest(sources) or
                not re.fullmatch(r'weekly-economy:\d{4}-\d{2}-\d{2}',
                                 packet.get('story_key', ''))):
            raise ValueError('Missing exact weekly economy source policy')
        for source in sources:
            if (not any(re.fullmatch(pattern, source.get('url', ''))
                        for pattern in spec['source_patterns']) or
                    hashes.get(source.get('id')) !=
                    hashlib.sha256(source.get('text', '').encode()).hexdigest()):
                raise ValueError('Weekly economy source provenance mismatch')
        figure_check(draft, packet)
        result = {'image_sha256': image_sha256, 'text_only': {
            'policy': spec['mode'], 'policy_sha256': _release_policy(basis),
            'provenance_sha256': digest({'basis': basis, 'sources': sources,
                                         'weekly_economy': packet.get('weekly_economy')})}}
        if stock is not None:
            result['stock_image'] = stock
        return result
    from .official import policy, reuse
    spec = policy()
    basis = packet.get('publication_basis', {})
    # policy_gate=False is used when RE-RENDERING an article that was already released: the
    # digest binds a packet to the policy in force at release time, so re-applying today's
    # policy to yesterday's approved article fails every historical page. The structural
    # checks below (provider, article pattern, publisher, reuse terms, rights evidence,
    # source byte hashes) still run in full, so provenance is still enforced.
    if basis.get('policy') != TEXT_POLICY:
        raise ValueError('Missing exact text-only policy')
    if policy_gate and basis.get('policy_sha256') != digest(spec):
        raise PolicyChanged('Missing exact text-only policy')
    provider_key = basis.get('provider')
    provider = spec['providers'].get(provider_key) or spec.get('data_providers',{}).get(provider_key)
    structured = provider_key in spec.get('data_providers',{})
    sources = packet.get('sources', [])
    if provider is None or not sources:
        raise ValueError('Unapproved text-only provider/source count')
    # Source A is the official source itself and carries the provenance that matters: its URL
    # must match the approved article pattern and its reuse record must equal the provider's
    # pinned terms. Related sources (B..H) are corroboration found by search, so they are not
    # required to come from this provider - but each one is still structurally checked below
    # (real HTTPS URL, publisher, title, substantive text, freshness) by validate_packet, and
    # they can never be the basis of the release on their own.
    source = sources[0]
    if 'primary_data' in basis:
        if basis['provider'] != 'stat': raise ValueError('Wrong primary-data provider')
        validate_binding(basis['primary_data'])
    identity_ok = (packet['story_key'] == basis.get('story_key') and
                   re.fullmatch(provider.get('story_key_pattern',''), packet['story_key'])) if structured else (
                   packet['story_key'] == 'url:'+source['url'])
    publisher_ok = source['publisher'] == provider['publisher']
    if provider_key in ('sttinfo', 'epressi'):
        from .official_additional import press_wire_publisher_allowed
        suffix = ' / '+('STT Info' if provider_key == 'sttinfo' else 'ePressi')
        public_name = source['publisher'][:-len(suffix)] if source['publisher'].endswith(suffix) else ''
        publisher_ok = bool(public_name) and press_wire_publisher_allowed(
            public_name, provider, provider=provider_key, text=source.get('text'))[0]
    if (not re.fullmatch(provider['article_pattern'], source['url']) or not identity_ok or
            not publisher_ok or
            (structured and basis.get('source_endpoint') != provider['index'])):
        raise ValueError('Source/reuse policy mismatch')
    # The reuse record is policy-coupled: it is generated from the provider's declared licence,
    # so editing a provider's terms (or adding one) changes it for every historical article.
    # policy_gate=False means "this article was already released under the policy in force then",
    # so its captured reuse record must not be re-derived from today's policy - the same reason
    # the digest check is skipped. Structural provenance above still runs, and verify_intake
    # binds the article to its captured bytes. Re-running this gate for the archive is what
    # made every historical page fail to render after a licence edit, blocking all publishing.
    if policy_gate and source.get('reuse') != reuse(provider):
        raise ValueError('Source/reuse policy mismatch')
    if len(sources) > MAX_PACKET_SOURCES:
        raise ValueError('Too many sources for a reviewed release')
    for extra in sources[1:]:
        if not extra.get('related'):
            raise ValueError('Additional sources must be marked as related corroboration')
        if not str(extra.get('url', '')).startswith('https://'):
            raise ValueError('Related source must be a real HTTPS URL')
        if extra.get('publisher') == provider['publisher']:
            raise ValueError('A publisher cannot corroborate itself')
    docs = packet.get('supporting_documents', [])
    if len(docs) != 1:
        raise ValueError('Missing exact rights evidence')
    rights = docs[0]
    if (rights.get('id') != 'RIGHTS' or rights.get('url') != provider['rights_url'] or
        hashlib.sha256(rights.get('text','').encode()).hexdigest() != provider['rights_text_sha256'] or
        not re.fullmatch(SHA, rights.get('sha256','')) or
        not re.fullmatch(SHA, basis.get('source_sha256','')) or
        basis.get('source_fields_sha256') != digest(source)):
        raise ValueError('Rights/source provenance mismatch')
    result = {'image_sha256': image_sha256, 'text_only': {'policy':TEXT_POLICY,'policy_sha256':_release_policy(basis),
            'provenance_sha256':digest({'basis':basis,'sources':sources,'rights':docs})}}
    if stock is not None:
        result['stock_image'] = stock
    if chart is not None:
        result['data_chart'] = chart
    return result


def _original_intake(packet, root):
    """Find the unique stored text-only original behind a generated illustration.

    The controller replaces a captured original (``image`` None, ``image_note`` present)
    with the reviewed generated image and drops ``image_note``, so the packet digest no
    longer names the intake directory that holds the captured bytes. Identity is the
    original directory name plus a full projection match: every key/value except ``image``
    and ``image_note`` must be equal, so a changed source/rights/policy/corroboration
    field can never match. Malformed unrelated candidates are skipped, never matched.
    """
    current = {key: value for key, value in packet.items() if key not in ('image', 'image_note')}
    try:
        children = sorted(root.iterdir())
    except OSError:
        children = []
    matches = []
    for child in children:
        if not child.is_dir():
            continue
        try:
            candidate = json.loads((child/'packet.json').read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(candidate, dict) or candidate.get('image') is not None:
            continue
        projected = {key: value for key, value in candidate.items() if key not in ('image', 'image_note')}
        if projected != current or child.name != digest(candidate):
            continue
        matches.append((child, candidate))
    if len(matches) != 1:
        raise ValueError('Generated intake original is missing or ambiguous')
    return matches[0]


def _archived_source_matches(raw, provider, source, parsed):
    """Recognise only the exact pre-51d01695 Valtioneuvosto extraction.

    New intake still requires today's extraction. Image-only archive corrections
    retain the already reviewed text, including historical headings/tag clouds.
    Every character must reproduce from the same hash-bound captured HTML.
    """
    if provider != 'valtioneuvosto' or any(source.get(k) != v for k,v in parsed.items() if k != 'text'):
        return False
    from .official import parse
    from .related import strip_navigation
    historical = parse(raw, lambda t,a:'journal-content-article' in a.get('class','').split()).text()
    return (source.get('text') == historical and
            parsed.get('text') == strip_navigation(historical))


def verify_intake(packet, state, *, archive_image_only=False):
    """Bind the stored, reviewed text to actual captured upstream bytes before release."""
    if packet.get('kind') == 'explainer':
        directory = Path(state)/'intake'/digest(packet)
        intake_packet = packet
        image = packet.get('image')
        if not directory.is_dir() and isinstance(image, dict):
            directory, intake_packet = _original_intake(packet, Path(state)/'intake')
        try:
            saved = json.loads((directory/'packet.json').read_text())
            receipt = json.loads((directory/'receipt.json').read_text())
        except (OSError, ValueError) as error:
            raise ValueError('Explainer intake capture is missing') from error
        if (saved != intake_packet or receipt.get('packet_sha256') != digest(intake_packet) or
                receipt.get('kind') != 'explainer' or
                receipt.get('source_sha256') != intake_packet['publication_basis']['source_sha256']):
            raise ValueError('Explainer intake capture identity mismatch')
        return
    if packet.get('kind') == 'earnings':
        from .earnings import extract_report, release_text, policy as earnings_policy
        basis = packet['publication_basis']
        directory = Path(state)/'intake'/digest(packet)
        intake_packet = packet
        if (not directory.is_dir() and isinstance(packet.get('image'), dict) and
                (packet['image'].get('generated') is True or
                 'stock_provenance' in packet['image'] or
                 'stock_provenance_sha256' in packet['image'])):
            directory, intake_packet = _original_intake(packet, Path(state)/'intake')
        try:
            raw = (directory/'source.html').read_bytes()
            saved = json.loads((directory/'packet.json').read_text())
            receipt = json.loads((directory/'receipt.json').read_text())
        except (OSError, ValueError) as error:
            raise ValueError('Earnings intake capture is missing') from error
        source = packet['sources'][0]
        parsed = extract_report(release_text(raw, basis['wire_provider']),
                                packet['earnings']['company'], source['title'],
                                source['published_at'])
        if (hashlib.sha256(raw).hexdigest() != basis['source_sha256'] or
                parsed != packet['earnings'] or saved != intake_packet or
                receipt.get('packet_sha256') != digest(intake_packet) or
                receipt.get('kind') != 'earnings' or
                basis.get('policy') != earnings_policy()['mode']):
            raise ValueError('Earnings intake capture identity mismatch')
        return
    if packet.get('kind') == 'weekly-economy':
        from .weekly_economy import policy as weekly_policy
        basis = packet['publication_basis']
        directory = Path(state)/'intake'/digest(packet)
        intake_packet = packet
        if (not directory.is_dir() and isinstance(packet.get('image'), dict) and
                (packet['image'].get('generated') is True or
                 'stock_provenance' in packet['image'] or
                 'stock_provenance_sha256' in packet['image'])):
            directory, intake_packet = _original_intake(packet, Path(state)/'intake')
        try:
            captures = json.loads((directory/'captures.json').read_text())
            saved = json.loads((directory/'packet.json').read_text())
            receipt = json.loads((directory/'receipt.json').read_text())
        except (OSError, ValueError) as error:
            raise ValueError('Weekly economy intake capture is missing') from error
        expected = {name: hashlib.sha256(value.encode()).hexdigest()
                    for name, value in captures.items()}
        if (expected != basis.get('capture_sha256') or saved != intake_packet or
                receipt.get('packet_sha256') != digest(intake_packet) or
                receipt.get('kind') != 'weekly-economy' or
                basis.get('policy') != weekly_policy()['mode']):
            raise ValueError('Weekly economy intake capture identity mismatch')
        return
    from .official import policy
    basis = packet['publication_basis'];provider = basis['provider']
    directory = Path(state)/'intake'/digest(packet)
    intake_packet = packet
    stock = None
    if isinstance(packet.get('image'), dict) and (
            'stock_provenance' in packet['image'] or
            'stock_provenance_sha256' in packet['image']):
        # Validate before looking for the captured original: a malformed stock record must
        # never be able to fall through to the text-only intake projection.
        stock = stock_binding(packet['image'])
    chart = None
    if isinstance(packet.get('image'), dict) and set(packet['image']) & {
            'kind', 'chart_provenance', 'chart_provenance_sha256'}:
        from .statfi_charts import validate as validate_data_chart
        chart = validate_data_chart(packet['image'], packet=packet)
    if (not directory.is_dir() and isinstance(packet.get('image'), dict) and
            (packet['image'].get('generated') is True or stock is not None or chart is not None)):
        directory, intake_packet = _original_intake(packet, Path(state)/'intake')
    if provider in policy().get('data_providers', {}):
        from .data_sources import verify_intake as verify_data_intake
        return verify_data_intake(packet, directory, intake_packet)
    raw, parsed = _reconstruct_official(packet, directory, intake_packet)
    if any(packet['sources'][0].get(k) != v for k,v in parsed.items()):
        if not (archive_image_only and _archived_source_matches(raw, provider, packet['sources'][0], parsed)):
            raise ValueError('Captured source differs from reviewed packet')


def _reconstruct_official(packet, directory, intake_packet):
    """Return the raw and extracted source. Callers must still compare the reviewed fields."""
    from .official import rights_text, source_fields, policy, ADDITIONAL_PROVIDERS
    basis = packet['publication_basis']
    provider = basis['provider']
    raw = (directory/'source.html').read_bytes();rights = (directory/'rights.html').read_bytes()
    if hashlib.sha256(raw).hexdigest() != basis['source_sha256'] or hashlib.sha256(rights).hexdigest() != packet['supporting_documents'][0]['sha256']:
        raise ValueError('Captured intake bytes changed')
    if rights_text(rights,provider) != packet['supporting_documents'][0]['text']:
        raise ValueError('Captured rights text changed')
    retrieved = datetime.fromisoformat(packet['supporting_documents'][0]['retrieved_at'])
    if provider == 'sttinfo' and 'sttinfo_publisher_id' not in packet['sources'][0]:
        # Only reconstruct old, byte-bound receipts here. First release always
        # requires the canonical issuer ID through media(policy_gate=True).
        from .official_additional import _sttinfo_parts
        parsed = _sttinfo_parts(raw, packet['sources'][0]['url'], retrieved, archive=True)[0]
    else:
        parsed = source_fields(raw, provider, packet['sources'][0]['url'], retrieved)
    if 'secondary_sha256' in basis:
        if (json.loads((directory/'packet.json').read_text()) != intake_packet or
                json.loads((directory/'receipt.json').read_text()).get('packet_sha256') != digest(intake_packet)):
            raise ValueError('Related evidence differs from captured intake')
    parsed = reconstruct_primary(packet, directory, parsed, raw, rights)
    if provider in ADDITIONAL_PROVIDERS:
        receipt = json.loads((directory/'receipt.json').read_text())
        expected = {'fixture':False, 'provider':provider, 'source_url':packet['sources'][0]['url'],
                    'source_sha256':basis['source_sha256'], 'packet_sha256':digest(intake_packet),
                    'rights_url':packet['supporting_documents'][0]['url'],
                    'rights_sha256':packet['supporting_documents'][0]['sha256'],
                    'rights_text_sha256':policy()['providers'][provider]['rights_text_sha256'],
                    'publication_basis':basis, 'image_status':'explicit-text-only',
                    'retrieved_at':packet['supporting_documents'][0]['retrieved_at']}
        if receipt != expected or json.loads((directory/'packet.json').read_text()) != intake_packet:
            raise ValueError('Captured intake receipt/packet identity mismatch')
    return raw, parsed


def receipt_media(receipt):
    if 'hosting' in receipt:
        if not isinstance(receipt['hosting'], dict) or not isinstance(receipt['hosting'].get('capacity'), dict):
            raise ValueError('Invalid hosting receipt report')
        receipt = {key: value for key, value in receipt.items() if key != 'hosting'}
    if 'refresh_request' in receipt:
        # Release lane: which release asked for this refresh. Only a site refresh carries it.
        tag = receipt['refresh_request']
        if receipt.get('release_kind') != 'site_refresh' or not isinstance(tag, str) or not re.fullmatch(SHA, tag):
            raise ValueError('Invalid refresh request identity')
        receipt = {key: value for key, value in receipt.items() if key != 'refresh_request'}
    if 'source_corrections' in receipt:
        from .source_amendment import receipt_binding
        return receipt_binding(receipt)
    if 'correction_version' in receipt or 'source_corrections_sha256' in receipt:
        raise ValueError('Missing reviewed correction history')
    if receipt.get('release_kind') == 'site_refresh':
        if type(receipt.get('schema_version')) is not int or receipt['schema_version'] != 4:
            raise ValueError('Unknown site-refresh receipt schema version')
        required = {'public_release_authorized', 'hermes_step', 'origin', 'ga4_id',
                    'source_commit', 'release_kind', 'schema_version', 'job_id',
                    'anchor_job_id', 'anchor_article_file', 'packet_sha256',
                    'draft_sha256', 'packet', 'draft', 'review', 'image_sha256',
                    'new_article_files', 'style_sha256', 'files'}
        if not required <= receipt.keys():
            raise ValueError('Missing explicit site-refresh contract')
        packet, draft, review = (receipt[key] for key in ('packet', 'draft', 'review'))
        if (receipt['job_id'] != receipt['anchor_job_id'] or
                receipt['new_article_files'] != [] or
                receipt['packet_sha256'] != digest(packet) or
                receipt['draft_sha256'] != digest(draft) or
                not isinstance(receipt['source_commit'], str) or
                not re.fullmatch(r'[0-9a-f]{40}', receipt['source_commit']) or
                not validate_review(review, draft)['approved']):
            raise ValueError('Site-refresh anchor identity mismatch')
        expected = media(packet, draft, policy_gate=False)
        if 'publication_variant' in draft:
            return text_only.receipt_binding(receipt, expected, refresh=True)
        actual = {'image_sha256': receipt['image_sha256']}
        for key in ('stock_image', 'data_chart', 'text_only', 'text_provenance', 'amendment'):
            if key in receipt:
                actual[key] = receipt[key]
        if expected != actual:
            raise ValueError('Site-refresh media binding mismatch')
        if packet.get('schema') == AMENDMENT_RELEASE:
            if (review != packet['final_review_result']['review'] or
                    receipt['job_id'] != expected['amendment']['job_id']):
                raise ValueError('Site-refresh amendment binding mismatch')
        elif any(key in packet for key in ('preparation_json', 'capture_json',
                                            'final_review_input', 'final_review_result',
                                            'version')):
            raise ValueError('Site-refresh amendment marker missing or unsupported')
        allowed = required | set(expected)
        if set(receipt) != allowed:
            raise ValueError('Unexpected site-refresh receipt fields')
        return expected
    if 'release_kind' in receipt:
        raise ValueError('Unknown release kind')
    # Absence is the original legacy schema; no v2 fields may leak into it.
    if 'schema_version' not in receipt:
        legacy={'public_release_authorized','hermes_step','origin','ga4_id','source_commit',
                'job_id','packet_sha256','draft_sha256','image_sha256','new_article_files','files'}
        sha=receipt.get('image_sha256')
        if set(receipt)!=legacy or not isinstance(sha,str) or not re.fullmatch(SHA,sha):
            raise ValueError('Ambiguous or invalid legacy receipt')
        return {'image_sha256':sha}
    if type(receipt['schema_version']) is int and receipt['schema_version'] == text_only.SCHEMA:
        if not all(isinstance(receipt.get(k), dict) for k in ('packet', 'draft', 'review')):
            raise ValueError('Missing text-only review input')
        return text_only.receipt_binding(receipt, media(receipt['packet'], receipt['draft']))
    if (text_only.REVIEW_SHA in receipt or
            any('publication_variant' in (receipt.get(k) or {}) for k in ('packet', 'draft', 'review'))):
        raise ValueError('Text-only receipt downgrade')
    if type(receipt['schema_version']) is not int or receipt['schema_version'] not in (2, 3):
        raise ValueError('Unknown receipt schema version')
    if receipt['schema_version'] == 3:
        required = {'packet', 'draft', 'review', 'packet_sha256', 'draft_sha256',
                    'image_sha256', 'stock_image', 'amendment', 'job_id'}
        if not required <= receipt.keys() or receipt['packet'].get('schema') != AMENDMENT_RELEASE:
            raise ValueError('Missing explicit v3 amendment contract')
        packet, draft = receipt['packet'], receipt['draft']
        if receipt['packet_sha256'] != digest(packet) or receipt['draft_sha256'] != digest(draft):
            raise ValueError('Receipt packet/draft mismatch')
        # media() pins the historic reviewer prompt/source inside the packet.
        # source_commit is instead the actual bundle-building checkout, emitted
        # by public_bundle; equality would falsely relabel every later build as
        # the old review source. This format check is not commit authentication.
        expected = media(packet, draft)
        actual = {key: receipt[key] for key in ('image_sha256', 'stock_image', 'amendment')}
        if (expected != actual or receipt['job_id'] != expected['amendment']['job_id'] or
                not isinstance(receipt.get('source_commit'), str) or
                not re.fullmatch(r'[0-9a-f]{40}', receipt['source_commit']) or
                receipt['review'] != packet['final_review_result']['review'] or
                not validate_review(receipt['review'], draft)['approved'] or
                any(key in receipt for key in ('text_only', 'text_provenance', 'image_backfill'))):
            raise ValueError('Receipt amendment/version mismatch')
        return expected
    if ('amendment' in receipt or receipt.get('packet', {}).get('schema') == AMENDMENT_RELEASE):
        raise ValueError('Amendment receipt downgrade')
    required={'packet','draft','review','packet_sha256','draft_sha256','image_sha256'}
    if not required <= receipt.keys():
        raise ValueError('Missing v2 receipt fields')
    packet,draft,review=(receipt[k] for k in ('packet','draft','review'))
    if receipt['packet_sha256']!=digest(packet) or receipt['draft_sha256']!=digest(draft):
        raise ValueError('Receipt packet/draft mismatch')
    if not validate_review(review,draft)['approved']:
        raise ValueError('Unapproved receipt')
    # An archive picture correction re-ships an article that was released under an earlier
    # source policy, so only a new story must match the current one.
    expected=media(packet,draft,policy_gate=not _is_archive_correction(receipt))
    actual={'image_sha256':receipt['image_sha256']}
    if 'stock_image' in receipt:
        actual['stock_image']=receipt['stock_image']
    if 'data_chart' in receipt:
        actual['data_chart']=receipt['data_chart']
    if 'text_only' in receipt:actual['text_only']=receipt['text_only']
    if 'text_provenance' in receipt:
        if receipt['text_provenance']!='not-applicable':
            raise ValueError('Unexpected text provenance')
        actual['text_provenance']=receipt['text_provenance']
    if 'text_only' not in receipt and 'text_provenance' not in receipt:
        # v2 image-only receipts predate text provenance. They stay admissible only for packets
        # that claim no official publication_basis, whose media binding is exactly the image
        # hash; an official packet missing its text binding is rejected, never inferred.
        if packet.get('publication_basis') is not None:
            raise ValueError('Official receipt is missing its text binding')
        if set(expected)!={'image_sha256','text_provenance'}:
            raise ValueError('Receipt media/provenance mismatch')
        expected={'image_sha256':expected['image_sha256']}
    if expected!=actual:
        raise ValueError('Receipt media/provenance mismatch')
    return expected


def _is_archive_correction(receipt):
    """True only when the release's own article is an exact member of its bound batch."""
    records = receipt.get('image_backfill')
    if not isinstance(records, list) or digest(records) != receipt.get('image_backfill_sha256'):
        return False
    return any(isinstance(record, dict) and all(
        record.get(key) == receipt.get(key) and receipt.get(key)
        for key in ('job_id', 'packet_sha256', 'draft_sha256')) for record in records)


def _denormalize_cdn_email_obfuscation(html):
    """Undo a CDN's automatic e-mail obfuscation so reviewed text can be compared.

    Cloudflare rewrites any plain address in served HTML into
    ``<a href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="...">[email&#160;protected]</a>``,
    encoding the original with a reversible single-byte XOR (first byte = key).
    The canonical readback fetches the *live* page, so without this the verifier
    compares reviewed prose against proxy-rewritten markup and fails even though
    the published article is byte-correct — which stalled publication on every
    article whose body cites an address.

    Only this well-known, reversible transform is undone. Any other difference
    still fails the content contract.
    """
    import re as _re

    pattern = _re.compile(
        r'<a[^>]*\bdata-cfemail="([0-9a-fA-F]+)"[^>]*>.*?</a>',
        _re.DOTALL,
    )

    def restore(match):
        encoded = match.group(1)
        try:
            raw = bytes.fromhex(encoded)
        except ValueError:
            return match.group(0)
        if len(raw) < 2:
            return match.group(0)
        key = raw[0]
        try:
            return "".join(chr(byte ^ key) for byte in raw[1:])
        except ValueError:
            return match.group(0)

    return pattern.sub(restore, html)


class _RenderedStockMarkup(HTMLParser):
    """Collect visible text, image attributes and attribution anchors from a page."""

    _IGNORED = frozenset({'script', 'style', 'noscript', 'template'})
    _VOID = frozenset({'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
                       'link', 'meta', 'param', 'source', 'track', 'wbr'})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images = []
        self.anchors = []
        self.visible = []
        self.rights_visible = []
        self.outside_rights_visible = []
        self.overlays = []
        self._anchor_stack = []
        self._overlay_stack = []
        self._element_stack = []
        self._ignored = 0
        self._hidden = 0
        self._hero_depth = 0
        self._rights_depth = 0
        self.invalid = False

    def _attributes(self, attrs):
        values = {}
        duplicate = False
        for name, value in attrs:
            name = name.lower()
            duplicate = duplicate or name in values
            values[name] = value
        self.invalid = self.invalid or duplicate
        return values, duplicate

    @staticmethod
    def _is_hidden(values, classes):
        if 'hidden' in values or 'visually-hidden' in classes:
            return True
        if (values.get('aria-hidden') or '').strip().lower() == 'true':
            return True
        style = values.get('style') or ''
        for declaration in style.split(';'):
            name, separator, value = declaration.partition(':')
            if not separator:
                continue
            name = name.strip().lower()
            value = value.strip().lower()
            value = re.sub(r'\s*!important\s*$', '', value)
            if name == 'display' and value == 'none':
                return True
            if name == 'visibility' and value in ('hidden', 'collapse'):
                return True
        return False

    def _start(self, tag, attrs):
        values, duplicate = self._attributes(attrs)
        tag = tag.lower()
        if tag in ('picture', 'source'):
            self.invalid = True
        if tag == 'img':
            self.images.append({
                'src': values.get('src'),
                'srcset': values.get('srcset'),
                'alt': values.get('alt'),
                'width': values.get('width'),
                'height': values.get('height'),
                'duplicate': duplicate,
            })
        classes = set((values.get('class') or '').split())
        hidden = bool(self._hidden or self._is_hidden(values, classes))
        if 'article-hero' in classes:
            self._hero_depth += 1
        if 'image-rights' in classes:
            self._rights_depth += 1
        frame = {'tag': tag, 'classes': classes, 'hidden': hidden,
                 'ignored': tag in self._IGNORED,
                 'index': len(self._element_stack)}
        self._element_stack.append(frame)
        if hidden:
            self._hidden += 1
        if tag in self._IGNORED:
            self._ignored += 1
        if tag == 'a':
            record = {
                'href': values.get('href'),
                'text': [],
                'hero': self._hero_depth > 0,
                'rights': self._rights_depth > 0,
                'hidden': hidden or bool(self._ignored),
            }
            self.anchors.append(record)
            self._anchor_stack.append(record)
        for kind, class_name in (('label', 'portal-lead__image-label'),
                                 ('credit', 'portal-lead__credit')):
            if class_name in classes:
                record = {'kind': kind, 'text': [], 'hero': self._hero_depth > 0}
                self.overlays.append(record)
                self._overlay_stack.append((frame['index'], record))

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs)
        if tag.lower() in self._VOID:
            self._end(tag.lower())

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs)
        self._end(tag.lower())

    def _end(self, tag):
        tag = tag.lower()
        if not self._element_stack:
            self.invalid = True
            return
        frame = self._element_stack[-1]
        if frame['tag'] != tag:
            self.invalid = True
            return
        self._element_stack.pop()
        if frame['hidden'] and self._hidden:
            self._hidden -= 1
        if frame['ignored'] and self._ignored:
            self._ignored -= 1
        if tag == 'a':
            if not self._anchor_stack:
                self.invalid = True
            else:
                self._anchor_stack.pop()
        while self._overlay_stack and self._overlay_stack[-1][0] == frame['index']:
            self._overlay_stack.pop()
        if 'article-hero' in frame['classes'] and self._hero_depth:
            self._hero_depth -= 1
        if 'image-rights' in frame['classes'] and self._rights_depth:
            self._rights_depth -= 1

    def handle_endtag(self, tag):
        self._end(tag)

    def handle_data(self, data):
        if self._ignored or self._hidden:
            return
        self.visible.append(data)
        (self.rights_visible if self._rights_depth else self.outside_rights_visible).append(data)
        for record in self._anchor_stack:
            record['text'].append(data)
        for _tag, record in self._overlay_stack:
            record['text'].append(data)


def _stock_visible_text(value):
    return ' '.join(str(value).split())


def _stock_anchor_text(anchor):
    return _stock_visible_text(''.join(anchor['text']))


def _stock_has_anchor(anchors, href, text, scope):
    expected = _stock_visible_text(text)
    return any(anchor['href'] == href and not anchor['hidden'] and
               anchor.get(scope) and _stock_anchor_text(anchor) == expected
               for anchor in anchors)


def _check_rendered_stock(html, image):
    """Require the reviewed stock binding and its exact public presentation."""
    sources = _ImageSources()
    rendered = _RenderedStockMarkup()
    try:
        sources.feed(html)
        sources.close()
        rendered.feed(html)
        rendered.close()
    except Exception:
        raise ValueError('Malformed stock article markup') from None
    if (rendered.invalid or rendered._anchor_stack or rendered._overlay_stack or
            rendered._element_stack or sources.has_alternative or
            html.lower().count('<img') != len(sources.images) or
            len(sources.images) != len(rendered.images)):
        raise ValueError('Malformed stock article markup')

    editorial = [index for index, item in enumerate(sources.images)
                 if not item['chrome'] and not item['related']]
    if len(editorial) != 1:
        raise ValueError('Stock article must have exactly one editorial image')
    editorial_index = editorial[0]
    for index, item in enumerate(sources.images):
        rendered_image = rendered.images[index]
        if (item['duplicate'] or item['srcset'] is not None or item['alternative'] or
                rendered_image['duplicate'] or rendered_image['srcset'] is not None):
            raise ValueError('Stock article image has duplicate or alternate markup')
        if item['chrome']:
            if item['src'] not in BRANDING_LOGO_SRCS:
                raise ValueError('Stock article has an unapproved branding image')
        elif not item['related'] and index != editorial_index:
            raise ValueError('Stock article has an unexpected editorial image')
    if any(item['srcset'] is not None for item in sources.images):
        raise ValueError('Stock article has an alternate image source')

    rendered_image = rendered.images[editorial_index]
    provider = image['stock_provenance']['provider']
    provider_text = {
        'unsplash': 'Unsplash', 'pexels': 'Pexels', 'wikimedia': 'Wikimedia Commons',
        'google': 'Google Custom Search', 'statfi': 'Tilastokeskus', 'helsinki': 'Helsingin kaupunki',
    }.get(provider, provider.title())
    expected_src = (image['url'] if provider == 'unsplash'
                    else f'/mvp-assets/{image["sha256"]}.jpg')
    if rendered_image['src'] != expected_src:
        raise ValueError('Stock article image URL mismatch')
    # Two older retained photographs have exact, reviewed Finnish display-alt
    # corrections in the renderer. Preserve their stored provenance while
    # requiring that one canonical presentation, not either arbitrary alt.
    from .site import display_image
    displayed = display_image(image)
    if displayed is None or rendered_image['alt'] != displayed['alt']:
        raise ValueError('Stock article image alt mismatch')
    pixels = image['pixels']
    if (rendered_image['width'] != str(pixels['width']) or
            rendered_image['height'] != str(pixels['height'])):
        raise ValueError('Stock article image dimensions mismatch')

    visible = _stock_visible_text(''.join(rendered.rights_visible))
    outside_rights = _stock_visible_text(''.join(rendered.outside_rights_visible))
    expected_credit = image['credit']
    for required in (image['caption'], image['license'], image['stock_provenance']['photographer'],
                     provider_text, expected_credit):
        if _stock_visible_text(required) not in visible:
            raise ValueError('Missing visible stock attribution')
    for required in image['stock_provenance'].get('attribution', {}).values():
        if _stock_visible_text(required) not in visible:
            raise ValueError('Missing visible open-source title/change notice')
    if (rendered.overlays or _stock_visible_text(expected_credit) in outside_rights or
            visible.count(_stock_visible_text(expected_credit)) != 1):
        raise ValueError('Stock attribution must appear once inside image rights, without overlays')

    photographer = image['stock_provenance']['photographer']
    photographer_url = image['stock_provenance']['photographer_url']
    hero_anchors = [anchor for anchor in rendered.anchors if anchor['hero']]
    rights_anchors = [anchor for anchor in rendered.anchors if anchor['rights']]
    required_rights = [(image['license_url'], image['license']),
                       (image['source_url'], provider_text),
                       (image['source_url'], 'Kuvan lähde')]
    if provider != 'statfi':
        required_rights.append((photographer_url, photographer))
    if (hero_anchors or any(not _stock_has_anchor(rights_anchors, href, text, 'rights')
                for href, text in required_rights)):
        raise ValueError('Stock article attribution link mismatch')


class _RelatedThumbnailLinks(HTMLParser):
    """Associate each related thumbnail with its enclosing story link."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'img' and any(t == 'section' and 'related' in a.get('class', '').split()
                                for t, a in self.stack):
            link = next((a.get('href') for t, a in reversed(self.stack) if t == 'a'), None)
            story = any(t == 'li' and 'related-story' in a.get('class', '').split()
                        for t, a in self.stack)
            self.images.append((link if story else None, values))
        if tag not in _HTML_VOID_ELEMENTS:
            self.stack.append((tag, values))

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()


def check_related_thumbnails(html, target_pages=None):
    """Keep related images tied to their actual reviewed destination heroes.

    The local release supplies destination bytes; live article checks still enforce
    the strict one-hero contract and the structure of every reused thumbnail.
    """
    sources = _ImageSources()
    sources.feed(html)
    related = [item for item in sources.images if item['related']]
    links = _RelatedThumbnailLinks()
    links.feed(html)
    if len(related) != len(links.images) or len(related) > 3:
        raise ValueError('Unexpected related thumbnail count')
    seen = set()
    for item, (href, markup) in zip(related, links.images):
        if (not isinstance(href, str) or not re.fullmatch(r'/uutiset/[a-z0-9-]+/', href)
                or href in seen or item['duplicate'] or item['alternative']
                or not item['src'] or not item['alt'] or bool(item['width']) != bool(item['height'])):
            raise ValueError('Invalid related thumbnail identity')
        if item['srcset'] is not None:
            from . import responsive
            if markup.get('sizes') != responsive.SIZES['related-story__thumb'] or markup.get('data-image-fallback') != 'thumbnail':
                raise ValueError('Invalid related thumbnail alternatives')
            image = ({'hotlink': True, 'stock_provenance': {'provider': 'unsplash'},
                      'pixels': {'width': int(item['width'] or 0)}}
                     if item['src'].startswith('https://images.unsplash.com/') else None)
            responsive.verify_attributes(markup, image)
        seen.add(href)
        if target_pages is not None:
            target = target_pages(href)
            target_images = _ImageSources()
            target_images.feed(target)
            heroes = [image for image in target_images.images if image['hero']]
            if (len(heroes) != 1 or any(item[key] != heroes[0][key]
                                        for key in ('src', 'alt', 'width', 'height'))):
                raise ValueError('Related thumbnail differs from destination hero')


class _AmendmentMarkup(HTMLParser):
    """Strict bounded tree for the amendment renderer contract only."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = ['document', {}, []]
        self.stack = [self.root]
        self.feed(html)
        self.close()
        if len(self.stack) != 1:
            raise ValueError('Unclosed amendment markup')

    def handle_starttag(self, tag, attrs):
        if len(dict(attrs)) != len(attrs) or len(self.stack) > 100:
            raise ValueError('Duplicate attributes or excessive amendment nesting')
        node = [tag, dict(attrs), []]
        self.stack[-1][2].append(node)
        if tag not in _HTML_VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _HTML_VOID_ELEMENTS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if len(self.stack) == 1 or self.stack[-1][0] != tag:
            raise ValueError('Malformed amendment markup')
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1][2].append(data)


def _amendment_nodes(node):
    for child in node[2]:
        if isinstance(child, list):
            yield child
            yield from _amendment_nodes(child)


def _amendment_one(nodes, tag, cls=None):
    found = [n for n in nodes if n[0] == tag and
             (cls is None or cls in n[1].get('class', '').split())]
    if len(found) != 1:
        raise ValueError('Amendment requires unique '+(cls or tag))
    return found[0]


def _amendment_signature(node):
    # Protected subtrees match the real renderer, including inline-link semantics.
    # Timestamp spellings may differ only when they represent the same instant.
    from .site import timestamp
    from datetime import timezone
    attrs = dict(node[1])
    if node[0] == 'time' and 'datetime' in attrs:
        attrs['datetime'] = timestamp(attrs['datetime']).astimezone(timezone.utc).isoformat()
    return (node[0], attrs, tuple(_amendment_signature(c) if isinstance(c, list) else c
                               for c in node[2]))


def _amendment_fragment(html):
    return _AmendmentMarkup(html).root


def _check_amendment_article(html, packet, draft, canonical):
    from copy import deepcopy
    binding = media(packet, draft)
    envelope = packet['final_review_input']['source_packet']
    metadata = binding['amendment']['public_metadata']
    expected_canonical = metadata['canonical']
    if canonical is not None and canonical != expected_canonical:
        raise ValueError('Amendment canonical argument mismatch')
    sources = []
    for citation in envelope['preparation']['citations']:
        source = deepcopy(citation['capture_source'])
        source['id'] = citation['id']
        sources.append(source)
    return _check_reviewed_article(html, draft, sources, metadata,
                                   '/mvp-assets/'+binding['image_sha256']+'.jpg')


def _check_reviewed_article(html, draft, sources, metadata, image_url):
    from html import escape
    from . import site, seo
    expected_canonical = metadata['canonical']
    if len(html) > 2_000_000:
        raise ValueError('Amendment article exceeds bounded markup limit')
    tree = _amendment_fragment(html)
    all_nodes = list(_amendment_nodes(tree))
    article = _amendment_one(all_nodes, 'article', 'single-article')
    if 'story' not in article[1].get('class', '').split():
        raise ValueError('Missing amendment story class')
    # This is a bounded markup contract, not a universal CSS visibility proof.
    # The current renderer emits external CSS, never inline stylesheets. Refuse
    # unsolicited inline rules rather than attempting to interpret arbitrary CSS.
    if any(n[0] == 'style' for n in all_nodes):
        raise ValueError('Untrusted amendment inline stylesheet')
    ancestors = [n for n in all_nodes if any(c is article for c in _amendment_nodes(n))]
    if (len([n for n in ancestors if n[0] == 'body']) != 1 or
            any(n[0] == 'head' for n in ancestors)):
        raise ValueError('Amendment article must be inside body, not head')
    # Scripts/templates cannot provide the article's reviewed visible text.
    for node in _amendment_nodes(article):
        if node[0] in ('script', 'template'):
            raise ValueError('Hidden amendment article content')
    descendants = list(_amendment_nodes(article))
    direct = [n for n in article[2] if isinstance(n, list)]
    def equal(actual, expected):
        if _amendment_signature(actual) != _amendment_signature(expected):
            raise ValueError('Amendment rendered structure/content mismatch')
    def fragment_node(markup):
        return next(_amendment_nodes(_amendment_fragment(markup)))
    h1 = _amendment_one(all_nodes, 'h1')
    lead = _amendment_one(all_nodes, 'p', 'lead')
    if h1 not in direct or lead not in direct:
        raise ValueError('Relocated amendment headline/lead')
    equal(h1, fragment_node('<h1>'+site.headline_html(draft['title'])+'</h1>'))
    equal(lead, fragment_node('<p class="lead">'+escape(draft['summary'])+'</p>'))
    main = _amendment_one(descendants, 'div', 'article-reading-main')
    content = _amendment_one(all_nodes, 'div', 'content')
    if content not in main[2]:
        raise ValueError('Relocated amendment body')
    numbers = {s['id']: i+1 for i, s in enumerate(sources)}
    route = expected_canonical.removeprefix('https://uutistenlukija.fi')
    paragraphs = ''.join('<p>'+site._paragraph_text_html(route, p, sources)+' <span class="citations">'+
        ' '.join(f'<a href="#lahde-{numbers[s]}">[{numbers[s]}]</a>' for s in p['source_ids'])+
        '</span></p>' for p in draft['paragraphs'])
    equal(content, fragment_node('<div class="content">'+paragraphs+'</div>'))
    meta = _amendment_one(all_nodes, 'p', 'article-meta')
    if meta not in direct or meta[1].get('data-category') != draft['category']:
        raise ValueError('Amendment publication metadata mismatch')
    spans = [n for n in meta[2] if isinstance(n, list) and n[0] == 'span']
    if not spans:
        raise ValueError('Missing visible publication label')
    equal(spans[0], fragment_node('<span>Julkaistu&nbsp;'+site.time_html(metadata['datePublished'])+'</span>'))
    times = [n for n in _amendment_nodes(meta) if n[0] == 'time']
    equal(_amendment_one(times, 'time'), fragment_node(site.time_html(metadata['datePublished'])))
    status = _amendment_one(all_nodes, 'section', 'article-status')
    if status not in direct:
        raise ValueError('Relocated amendment status')
    equal(status, fragment_node(site.article_status_html(metadata['notice'])))
    source_section = _amendment_one(all_nodes, 'section', 'sources')
    if source_section not in descendants:
        raise ValueError('Relocated amendment sources')
    equal(_amendment_one(list(_amendment_nodes(source_section)), 'ol'),
          fragment_node('<ol>'+site.source_list_html(sources, draft)+'</ol>'))
    reuse = site.reuse_rights_html(sources, correction=metadata.get('source_correction', False))
    if reuse:
        rights = _amendment_one(all_nodes, 'section', 'source-reuse')
        if rights not in descendants:
            raise ValueError('Relocated text rights')
        equal(rights, fragment_node(reuse))
    image = draft['image']
    image_rights = []
    if image is None:
        if not metadata.get('source_correction') or 'publication_variant' not in draft or not _only_branding_images(html):
            raise ValueError('Unreviewed image omission')
    elif image.get('generated') is not True:
        _check_rendered_stock(html, stock_binding(image))
        rights = _amendment_one(all_nodes, 'section', 'image-rights')
        if rights not in descendants:
            raise ValueError('Relocated image rights')
        equal(rights, fragment_node(site.image_rights_html(site.display_image(image))))
        image_rights.append(rights)
    heroes = []
    if image:
        hero = _amendment_one(descendants, 'figure', 'article-hero')
        equal(hero, fragment_node(site.article_hero_figure(site.display_image(image), image_url)))
        heroes.append(hero)
    protected = [article, h1, lead, main, content, meta, status, source_section] + heroes + image_rights
    protected += [n for n in descendants if n[0] == 'section' and
                  'source-reuse' in n[1].get('class', '').split()]
    for node in all_nodes:
        if any(node is target or any(child is target for child in _amendment_nodes(node))
               for target in protected):
            if ('hidden' in node[1] or 'inert' in node[1] or 'style' in node[1] or
                    (node[1].get('aria-hidden') or '').strip().lower() == 'true' or
                    node[0] in ('head', 'template', 'noscript', 'script') or
                    (node[0] == 'details' and 'open' not in node[1])):
                raise ValueError('Hidden amendment article ancestor')
    grid = _amendment_one(descendants, 'div', 'article-reading-grid')
    main_children = [n for n in main[2] if isinstance(n, list)]
    if main_children != heroes + [content] or any(isinstance(n, str) and n.strip() for n in main[2]):
        raise ValueError('Amendment reading main has extra or relocated prose/image')
    evidence = _amendment_one(descendants, 'div', 'article-evidence')
    reuse_nodes = [n for n in descendants if n[0] == 'section' and
                   'source-reuse' in n[1].get('class', '').split()]
    evidence_children = [n for n in evidence[2] if isinstance(n, list)]
    if (source_section not in evidence_children or
            any(n not in evidence_children for n in reuse_nodes + image_rights) or
            (image_rights and evidence_children.index(source_section) >= evidence_children.index(image_rights[0]))):
        raise ValueError('Amendment evidence/rights structure mismatch')
    if grid not in direct or main not in grid[2] or not (
            direct.index(h1) < direct.index(meta) < direct.index(status) <
            direct.index(lead) < direct.index(grid)):
        raise ValueError('Amendment article structure is out of order')
    def children(node):
        if any(isinstance(c, str) and c.strip() for c in node[2]):
            raise ValueError('Unreviewed direct amendment prose')
        return [c for c in node[2] if isinstance(c, list)]
    def optional(node, tag, cls):
        found = [c for c in children(node) if c[0] == tag and cls in c[1].get('class', '').split()]
        if len(found) > 1:
            raise ValueError('Duplicate amendment adjunct '+cls)
        return found
    # Publication metadata has only the authentic label and optional renderer
    # reading-time badge; no free trailing strings or arbitrary extra spans.
    meta_children = children(meta)
    badge = optional(meta, 'span', 'article-reading-time')
    if badge:
        equal(badge[0], fragment_node('<span class="article-reading-time">'+
            str(site.reading_time_minutes(draft))+' min lukuaika</span>'))
    if meta_children != [spans[0]] + badge:
        raise ValueError('Unexpected amendment publication metadata')
    breadcrumb = optional(article, 'nav', 'article-breadcrumb')
    if breadcrumb:
        equal(breadcrumb[0], fragment_node('<nav class="article-breadcrumb" aria-label="Murupolku"><ol>'
            '<li><a href="/">Etusivu</a></li><li aria-current="page"><a href="'+
            escape(site.category_route(draft['category']))+'">'+escape(site.category_display(draft['category']))+
            '</a></li></ol></nav>'))
    actions = optional(grid, 'nav', 'article-actions')
    if actions:
        equal(actions[0], fragment_node(site.article_actions_html(route, draft['category'], True, draft['title'])))
    if children(article) != breadcrumb + [h1, meta, status, lead, grid]:
        raise ValueError('Unexpected amendment article prose/module')
    afterword = _amendment_one(descendants, 'div', 'article-afterword')
    context = optional(grid, 'aside', 'article-context')
    if children(grid) != [main] + actions + [afterword] + context:
        raise ValueError('Unexpected amendment reading-grid prose/module')
    related = optional(afterword, 'section', 'related')
    if children(afterword) != [evidence] + related:
        raise ValueError('Unexpected amendment afterword prose/module')
    corrections = optional(evidence, 'a', 'article-corrections')
    if corrections:
        equal(corrections[0], fragment_node(site.article_correction_html()))
    reports = optional(evidence, 'a', 'article-report')
    if reports:
        equal(reports[0], fragment_node(site.article_report_html()))
    if children(evidence) != [source_section] + reuse_nodes + image_rights + corrections + reports:
        raise ValueError('Unexpected amendment evidence prose/module')
    source_children = children(source_section)
    count = optional(source_section, 'p', 'source-count')
    if count:
        cited_count = len(site.cited_source_ids(draft))
        label = '1 uutislähde' if cited_count == 1 else str(cited_count)+' uutislähdettä'
        equal(count[0], fragment_node('<p class="source-count">'+label+'</p>'))
    heading = fragment_node('<h2>Lähteet</h2>')
    if not source_children:
        raise ValueError('Missing amendment source heading')
    equal(source_children[0], heading)
    if source_children != [source_children[0]] + count + [_amendment_one(list(_amendment_nodes(source_section)), 'ol')]:
        raise ValueError('Unexpected amendment source prose/module')
    links = [n for n in all_nodes if n[0] == 'link' and 'canonical' in n[1].get('rel', '').split()]
    if len(links) != 1 or links[0][1].get('href') != expected_canonical:
        raise ValueError('Amendment canonical link mismatch')
    json_nodes = [n for n in all_nodes if n[0] == 'script' and n[1].get('type') == 'application/ld+json']
    expected = seo.news_article_jsonld(draft['title'], seo.article_description(draft['title'], draft['summary'],
        [p['text'] for p in draft['paragraphs']]), route,
        published=site.timestamp(metadata['datePublished']).isoformat(),
        modified=site.timestamp(metadata['dateModified']).isoformat(), category=draft.get('category'),
        image_url=image_url, sources=sources)
    expected_node = fragment_node(expected)
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate amendment JSON-LD key')
            result[key] = value
        return result
    if len(json_nodes) != 1:
        raise ValueError('Amendment requires unique NewsArticle metadata')
    actual_json = json.loads(''.join(json_nodes[0][2]), object_pairs_hook=unique_keys)
    expected_json = json.loads(''.join(expected_node[2]))
    from datetime import timezone
    for key in ('datePublished', 'dateModified'):
        if (not isinstance(actual_json, dict) or key not in actual_json or
                not isinstance(actual_json[key], str)):
            raise ValueError('Missing amendment JSON-LD date')
        actual_json[key] = site.timestamp(actual_json[key]).astimezone(timezone.utc).isoformat()
        expected_json[key] = site.timestamp(expected_json[key]).astimezone(timezone.utc).isoformat()
    if actual_json != expected_json:
        raise ValueError('Amendment NewsArticle metadata mismatch')


def check_article(html,packet,draft,canonical=None,*,source_correction=False,status_projection=None):
    """Same reviewed content contract for bundle validation and canonical readback."""
    from html import escape
    esc=lambda value:escape(str(value),quote=True)
    # Live readback goes through the CDN, which obfuscates plain addresses in
    # served markup. Compare against the de-obfuscated copy so the contract
    # checks reviewed content rather than proxy rewriting.
    html=_denormalize_cdn_email_obfuscation(html)
    from . import responsive
    html = responsive.canonical_article(html, draft.get("image"))
    check_related_thumbnails(html)
    reviewed_packet = packet
    if status_projection is not None:
        # Only callers that already verified current-facts may supply this
        # observed road notice. The signed packet remains the variant binding.
        from . import listing_alerts
        projected = dict(packet, article_status=status_projection)
        if (not packet.get('story_key', '').startswith('fintraffic-traffic:')
                or not listing_alerts.resolved(projected)
                or set(status_projection) != {'kind', 'at', 'note'}):
            raise ValueError('Invalid observed road status projection')
        packet = projected
    if packet.get('schema') == AMENDMENT_RELEASE:
        return _check_amendment_article(html, packet, draft, canonical)
    if any(key in packet for key in ('preparation_json', 'capture_json', 'final_review_input',
                                      'final_review_result', 'version')):
        raise ValueError('Amendment article marker missing or unsupported')
    if 'publication_variant' in draft:
        validate_draft(draft, reviewed_packet)
        return text_only.check_html(html, packet, draft, canonical)
    required=[draft['title'],draft['summary']]+[p['text'] for p in draft['paragraphs']]
    from . import site
    if packet.get('kind') == 'explainer':
        from .explainers import SECTION_LABELS
        if (html.count('<p class="article-kicker">Selittäjä</p>') != 1 or
                html.count('data-article-kind="explainer"') != 2 or
                '"articleSection":"explainer"' not in html):
            raise ValueError('Explainer label or measurement markup is missing')
        expected = ''.join(
            ((f'<h2 class="explainer-section">{esc(p["section"])}</h2>'
              if p.get('section') else '') + '<p>' +
             site._paragraph_text_html(canonical or '', p, packet['sources']) +
             ' <span class="citations">' + ' '.join(
                 f'<a href="#lahde-{next(i for i, s in enumerate(packet["sources"], 1) if s["id"] == sid)}">[{next(i for i, s in enumerate(packet["sources"], 1) if s["id"] == sid)}]</a>'
                 for sid in p['source_ids']) + '</span></p>')
            for p in draft['paragraphs'])
        if html.count('<div class="content">'+expected+'</div>') != 1:
            raise ValueError('Explainer section structure differs from reviewed draft')
        if [p.get('section') for p in draft['paragraphs'] if p.get('section')] != list(SECTION_LABELS):
            raise ValueError('Explainer section order changed')
        if canonical is not None and '/uutiset/selittaja-' not in canonical:
            raise ValueError('Explainer canonical is not identifiable')
    if (packet.get('publication_basis') or {}).get('secondary_sha256'):
        sources = packet['sources']
        numbers = {s['id']: i for i, s in enumerate(sources, 1)}
        for paragraph in draft['paragraphs']:
            refs = ' '.join(f'<a href="#lahde-{numbers[sid]}">[{numbers[sid]}]</a>'
                            for sid in paragraph['source_ids'])
            prose = site._paragraph_text_html(canonical or '', paragraph, sources)
            if f'<p>{prose} <span class="citations">{refs}</span></p>' not in html:
                raise ValueError('Changed secondary attribution or citation link')
        if '<ol>' + site.source_list_html(sources, draft) + '</ol>' not in html:

            raise ValueError('Changed secondary evidence destination')
    from .explainers import cited_sources
    visible_sources = cited_sources(packet, draft)
    expected_reuse = site.reuse_rights_html(visible_sources, correction=source_correction)
    reuse_marker = '<section class="source-reuse">'
    if expected_reuse:
        if html.count(reuse_marker) != 1 or expected_reuse not in html:
            raise ValueError('Public article differs from reviewed reuse attribution')
    elif reuse_marker in html:
        raise ValueError('Public article has unexpected reuse attribution')
    for source in visible_sources:
        required.append(source['url'])
    image=draft.get('image')
    if image is None:
        # 'Luonnos' as a bare word is not a marker: a cited source title can legitimately
        # contain it ("Luonnos yritystukien ...", a draft-bill name in the citation JSON-LD,
        # first hit 2026-09-18). The private-preview marker that matters is the banner.
        # A text-only page may still carry the exact brand logo inside header/footer
        # chrome; every editorial or foreign image stays rejected.
        if not _only_branding_images(html) or 'Tämä uutinen julkaistaan ilman kuvaa.' not in html or 'Yksityinen esikatselu' in html:
            raise ValueError('Dishonest text-only public page')
    else:
        stock = None
        stock_candidate = (
            'stock_provenance' in image or 'stock_provenance_sha256' in image or
            image.get('hotlink') is True or image.get('license') in
            ('Unsplash License', 'Pexels License')
        )
        if stock_candidate:
            stock = stock_binding(image)
        if image.get('generated') is not True:
            required += [image['license_url']]
        if image.get('generated') is True:
            from .image_wording import validate_generated_wording, contains_retired_word
            validate_generated_wording(image)
            # The retired word is retired only as an AI-image label. Since 29 Oct it is
            # the current label of licensed stock photos, which legitimately appear as
            # thumbnails of *other* stories in the 'Lue myös' block (30 Oct: a generated
            # article was refused because a related story's stock alt started with it).
            if contains_retired_word(_without_related_stories(html)):
                raise ValueError('Public article contains retired image vocabulary')
            parsed_images = _ImageSources()
            parsed_images.feed(html)
            heroes = [item for item in parsed_images.images if not item['chrome'] and not item['related']]
            if len(heroes) != 1 or heroes[0]['alt'] != image['alt']:
                raise ValueError('Generated article must expose the exact reviewed image alt')
            # Bind the short credit to the hero, not a string elsewhere on the page.
            # Unmodified archived markup still needs its complete former licence proof.
            if '<figure class="article-hero">' in html:
                from .image_wording import generated_credit_html
                credit = generated_credit_html()
                hero = re.findall(r'<figure class="article-hero">(.*?)</figure>', html, re.S)
                if (len(hero) != 1 or not hero[0].endswith('>' + credit)
                        or html.count(credit) != 1 or image['caption'] in html
                        or html.count(image['license_url']) != 1):
                    raise ValueError('Missing or changed generated illustration credit')
            else:
                required += [image['caption'], GENERATED_READER_CREDIT, image['license_url']]
        elif stock is not None:
            _check_rendered_stock(html, stock)
        elif set(image) & {'kind', 'chart_provenance', 'chart_provenance_sha256'}:
            from .statfi_charts import validate as validate_data_chart
            validate_data_chart(image, draft, packet)
            _check_rendered_data_chart(html, image)
        else:
            required += [image['license']]
    if any(esc(value) not in html for value in required):
        raise ValueError('Public article differs from reviewed content/licence')
    if canonical is not None and ('href="'+esc(canonical)+'"') not in html:
        raise ValueError('Canonical article URL mismatch')


def deployment_media(receipt):
    # Legacy provenance is readable but cannot authorize a new image-free deployment.
    binding = receipt_media(receipt)
    if ('draft' in receipt and receipt['draft'].get('image') is None
            and text_only.REVIEW_SHA not in binding):
        raise ValueError('Text-only publication is prohibited without explicit text-only review')
    return binding


def deployment_record(receipt, deployment, commit):
    """Used by the actual Actions command and isolated tests."""
    binding = deployment_media(receipt)
    if deployment['environment'] != 'production' or deployment['latest_stage']['status'] != 'success' or deployment['deployment_trigger']['metadata']['commit_hash'] != commit:
        raise ValueError('Deployment identity mismatch')
    return {'deployment_id': deployment['id'], 'deployment_url': deployment['url'],
            **_deployment_fields(receipt, binding, commit)}


def _deployment_fields(receipt, binding, commit):
    record = {'canonical_origin':'https://uutistenlukija.fi','remote_commit':commit,
            'source_commit':receipt['source_commit'],'packet_sha256':receipt['packet_sha256'],
            'draft_sha256':receipt['draft_sha256'],'job_id':receipt['job_id'],**binding}
    from .junavahti_release import receipt_files
    from .current_facts import manifest_digest
    facts = manifest_digest(receipt.get('files') or {})
    if facts:
        record['current_facts_sha256'] = facts
    train_files = receipt_files(receipt.get('files') or {})
    if train_files:
        record['junavahti_files'] = train_files
    if receipt.get('release_kind') == 'site_refresh':
        record.update(release_kind='site_refresh', anchor_job_id=receipt['anchor_job_id'],
                      style_sha256=receipt['style_sha256'])
        if receipt.get('refresh_request'):
            if not re.fullmatch(SHA, receipt['refresh_request']):
                raise ValueError('Invalid refresh request identity')
            record['refresh_request'] = receipt['refresh_request']
    if receipt.get('image_backfill'):
        if digest(receipt['image_backfill']) != receipt.get('image_backfill_sha256'):
            raise ValueError('Archive correction deployment binding mismatch')
        record['image_backfill_sha256'] = receipt['image_backfill_sha256']
    return record

# --- Deliberate legacy redirect inventory and pure validation -----------------
#
# Item 2 recovery is data-driven: `news_mvp/legacy_redirects.json` records the reviewed
# legacy demand inventory, and only explicitly reviewed equivalence mappings may ever be
# emitted as redirects. Nothing in this block reads live directories, the production
# database, or the network: the eligible canonical article paths are trusted caller input
# supplied by the release path that knows which articles the bundle actually renders.

LEGACY_REDIRECTS = Path(__file__).with_name('legacy_redirects.json')
REDIRECT_STATUS = 301
# Cloudflare Pages limits: 2000 static redirect rules and 1000 characters per rule line.
REDIRECT_MAX_LINES = 2000
REDIRECT_MAX_LINE_CHARS = 1000

_LEGACY_DOCUMENT_KEYS = {'schema_version', 'reviewed_at', 'review', 'window', 'bound',
                         'totals', 'inventory', 'mappings'}
_LEGACY_REVIEW_KEYS = {'rationale', 'evidence', 'report', 'deployed_catalog_size'}
_LEGACY_WINDOW_KEYS = {'source', 'start', 'end', 'timezone', 'final', 'lag_days'}
_LEGACY_BOUND_KEYS = {'source_row_cap', 'cap_reached', 'exhaustive', 'selection', 'note'}
_LEGACY_TOTALS_KEYS = {'rows', 'clicks', 'impressions'}
_LEGACY_ROW_KEYS = {'source', 'clicks', 'impressions', 'http_status', 'equivalence'}
_MAPPING_KEYS = {'source', 'target', 'reviewed', 'review'}
_MAPPING_REVIEW_KEYS = {'rationale', 'evidence'}
# ASCII same-origin paths only. The set deliberately excludes '%' (encoding bypass),
# '*', '<', '>', '{', '}' (wildcards/placeholders), '?', '#' (query/fragment), ':'
# (scheme/host confusion), backslash, whitespace and every control character.
_PATH_CHARS = re.compile(r'[A-Za-z0-9._~/-]+\Z')


def _redirect_path(value, label, article=False):
    """Exact, safe, same-origin absolute path with a trailing slash; fail closed."""
    if not isinstance(value, str) or value.startswith('//') or not value.startswith('/'):
        raise ValueError(f'Unsafe {label}: not an exact same-origin path')
    if len(value) < 2 or not value.endswith('/') or not _PATH_CHARS.match(value):
        raise ValueError(f'Unsafe {label}: forbidden characters or shape')
    segments = value.split('/')[1:-1]
    if any(segment in ('', '.', '..') for segment in segments):
        raise ValueError(f'Unsafe {label}: empty or traversal path segment')
    if article and len(segments) < 2:
        raise ValueError(f'Unsafe {label}: not a canonical article path')
    return value


def _redirect_review(review):
    """Reviewed equivalence needs a stated rationale and cited evidence, not a flag."""
    if not isinstance(review, dict) or set(review) != _MAPPING_REVIEW_KEYS:
        raise ValueError('Malformed legacy mapping review')
    rationale = review['rationale']
    evidence = review['evidence']
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError('Legacy mapping review lacks a rationale')
    if isinstance(evidence, str):
        evidence = [evidence]
    if (not isinstance(evidence, (list, tuple)) or not evidence or
            any(not isinstance(item, str) or not item.strip() for item in evidence)):
        raise ValueError('Legacy mapping review lacks evidence')
    return {'rationale': rationale.strip(), 'evidence': [item.strip() for item in evidence]}


def _eligible_prefixes(eligible):
    """Ancestor path prefixes of eligible canonicals; used to detect source shadowing."""
    prefixes = set()
    for canonical in eligible:
        segments = canonical.split('/')[1:-1]
        for index in range(1, len(segments) + 1):
            prefixes.add('/' + '/'.join(segments[:index]) + '/')
    return prefixes


def _legacy_count(value, label, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'Malformed legacy {label}')
    return value


def _legacy_document(document):
    """Fail-closed structural validation of the reviewed inventory data file."""
    if not isinstance(document, dict) or set(document) != _LEGACY_DOCUMENT_KEYS:
        raise ValueError('Malformed legacy redirect document')
    if type(document['schema_version']) is not int or document['schema_version'] != 1:
        raise ValueError('Unknown legacy redirect schema version')
    if not isinstance(document['reviewed_at'], str) or not document['reviewed_at'].strip():
        raise ValueError('Legacy redirect document lacks its review date')
    review = document['review']
    if not isinstance(review, dict) or set(review) - _LEGACY_REVIEW_KEYS:
        raise ValueError('Malformed legacy redirect review')
    _redirect_review({'rationale': review.get('rationale'), 'evidence': review.get('evidence')})
    if 'report' in review and (not isinstance(review['report'], str) or not review['report'].strip()):
        raise ValueError('Malformed legacy redirect review report')
    if 'deployed_catalog_size' in review:
        _legacy_count(review['deployed_catalog_size'], 'review catalog size', minimum=1)
    window = document['window']
    if not isinstance(window, dict) or set(window) - _LEGACY_WINDOW_KEYS:
        raise ValueError('Malformed legacy evidence window')
    from datetime import date
    if not isinstance(window.get('source'), str) or not window['source'].strip():
        raise ValueError('Legacy evidence window lacks its source')
    for key in ('start', 'end'):
        value = window.get(key)
        if not isinstance(value, str):
            raise ValueError('Malformed legacy evidence window date')
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError('Malformed legacy evidence window date') from None
    if window.get('final') is not True:
        raise ValueError('Legacy evidence window is not final data')
    if 'lag_days' in window:
        _legacy_count(window['lag_days'], 'evidence window lag')
    if 'timezone' in window and (not isinstance(window['timezone'], str) or not window['timezone'].strip()):
        raise ValueError('Malformed legacy evidence window timezone')
    bound = document['bound']
    if not isinstance(bound, dict) or set(bound) - _LEGACY_BOUND_KEYS:
        raise ValueError('Malformed legacy evidence bound')
    _legacy_count(bound.get('source_row_cap'), 'source row cap', minimum=1)
    for key in ('cap_reached', 'exhaustive'):
        if type(bound.get(key)) is not bool:
            raise ValueError(f'Malformed legacy evidence bound {key}')
    for key in ('selection', 'note'):
        if key in bound and (not isinstance(bound[key], str) or not bound[key].strip()):
            raise ValueError(f'Malformed legacy evidence bound {key}')
    totals = document['totals']
    if not isinstance(totals, dict) or set(totals) != _LEGACY_TOTALS_KEYS:
        raise ValueError('Malformed legacy inventory totals')
    inventory = document['inventory']
    if not isinstance(inventory, list) or not inventory:
        raise ValueError('Malformed legacy inventory rows')
    seen = set()
    clicks = impressions = 0
    for row in inventory:
        if not isinstance(row, dict) or set(row) != _LEGACY_ROW_KEYS:
            raise ValueError('Malformed legacy inventory row')
        source = _redirect_path(row['source'], 'inventory source')
        if source in seen:
            raise ValueError('Duplicate legacy inventory source')
        seen.add(source)
        if row['http_status'] != 404:
            raise ValueError('Legacy inventory row is not a missing page')
        if not isinstance(row['equivalence'], str) or not row['equivalence'].strip():
            raise ValueError('Legacy inventory row lacks its equivalence review')
        clicks += _legacy_count(row['clicks'], 'inventory clicks')
        impressions += _legacy_count(row['impressions'], 'inventory impressions')
    if (totals['rows'], totals['clicks'], totals['impressions']) != (len(inventory), clicks, impressions):
        raise ValueError('Legacy inventory totals do not match the rows')
    # Mapping entries are validated structurally here (shape, path safety, review evidence,
    # duplicates, chains); eligibility against rendered canonicals needs caller input and is
    # enforced by validate_legacy_mappings on the release path.
    _legacy_mapping_records(document['mappings'])
    return document


def load_legacy_redirects(path=None):
    """Read and fully validate the reviewed inventory; malformed data fails closed."""
    source = Path(path) if path is not None else LEGACY_REDIRECTS
    try:
        document = json.loads(source.read_text())
    except (OSError, ValueError) as error:
        raise ValueError('Legacy redirect inventory is unreadable or malformed') from error
    return _legacy_document(document)


def legacy_inventory(document):
    """Reviewed inventory summary: exact counts, measured totals and the source paths."""
    rows = document['inventory']
    return {'rows': len(rows), 'clicks': document['totals']['clicks'],
            'impressions': document['totals']['impressions'],
            'paths': [row['source'] for row in rows],
            'mapped': [mapping['source'] for mapping in document['mappings']]}


def _legacy_mapping_records(mappings):
    """Per-record structural gate: shape, exact safe paths, review evidence, duplicates, chains."""
    if not isinstance(mappings, (list, tuple)):
        raise ValueError('Malformed legacy mapping list')
    normalized = []
    for index, mapping in enumerate(mappings):
        if not isinstance(mapping, dict) or set(mapping) != _MAPPING_KEYS:
            raise ValueError(f'Malformed legacy mapping at index {index}')
        source = _redirect_path(mapping['source'], 'mapping source')
        target = _redirect_path(mapping['target'], 'mapping target', article=True)
        if mapping['reviewed'] is not True:
            raise ValueError('Legacy mapping is not reviewed')
        if source == target:
            raise ValueError('Legacy mapping redirects a page to itself')
        normalized.append({'source': source, 'target': target, 'reviewed': True,
                           'review': _redirect_review(mapping['review'])})
    sources = [mapping['source'] for mapping in normalized]
    if len(sources) != len(set(sources)):
        raise ValueError('Duplicate legacy mapping source')
    if {mapping['target'] for mapping in normalized} & set(sources):
        raise ValueError('Legacy mapping chain or loop')
    return normalized


def validate_legacy_mappings(mappings, eligible_targets):
    """Pure review gate for explicit mappings against caller-provided eligible canonicals.

    `eligible_targets` is trusted explicit caller input: the exact canonical article paths
    the bundle renders. Every mapping must be reviewed with a rationale and evidence, must
    point at an eligible canonical, and must not shadow a live canonical, duplicate a
    source, chain or loop.
    """
    normalized = _legacy_mapping_records(mappings)
    eligible = {_redirect_path(path, 'eligible target', article=True) for path in eligible_targets}
    shadowed = _eligible_prefixes(eligible)
    for mapping in normalized:
        if mapping['target'] not in eligible:
            raise ValueError('Legacy mapping target is not an eligible canonical article')
        if mapping['source'] in shadowed:
            raise ValueError('Legacy mapping source shadows an eligible canonical article')
    return normalized


def legacy_redirect_lines(mappings, eligible_targets, extra_rules=()):
    """Deterministic `source target 301` lines for reviewed mappings plus generated aliases.

    `extra_rules` are (source, target) pairs generated by the release path (the existing
    hash-to-slug same-article aliases). They carry no equivalence claim, so they skip the
    editorial review requirement, but they pass every safety, eligibility, duplicate,
    shadowing, chain and loop check, and the union must fit the Cloudflare limits.
    """
    if not isinstance(extra_rules, (list, tuple)):
        raise ValueError('Malformed generated alias list')
    eligible = {_redirect_path(path, 'eligible target', article=True) for path in eligible_targets}
    shadowed = _eligible_prefixes(eligible)
    rules = {mapping['source']: mapping['target']
             for mapping in validate_legacy_mappings(mappings, eligible)}
    for rule in extra_rules:
        if not isinstance(rule, (list, tuple)) or len(rule) != 2:
            raise ValueError('Malformed generated alias rule')
        source, target = rule
        alias_source = _redirect_path(source, 'generated alias source')
        alias_target = _redirect_path(target, 'generated alias target', article=True)
        if alias_target not in eligible:
            raise ValueError('Generated alias target is not an eligible canonical article')
        if alias_source == alias_target:
            raise ValueError('Generated alias redirects a page to itself')
        if alias_source in shadowed:
            raise ValueError('Generated alias source shadows an eligible canonical article')
        if alias_source in rules:
            raise ValueError('Duplicate legacy redirect source')
        rules[alias_source] = alias_target
    if set(rules.values()) & set(rules):
        raise ValueError('Legacy redirect chain or loop')
    lines = [f'{source} {target} {REDIRECT_STATUS}' for source, target in sorted(rules.items())]
    if len(lines) > REDIRECT_MAX_LINES:
        raise ValueError('Too many static redirect lines')
    if any(len(line) > REDIRECT_MAX_LINE_CHARS for line in lines):
        raise ValueError('Static redirect line exceeds the character limit')
    return lines


def _check_rendered_data_chart(html, image):
    from . import site
    sources = _ImageSources(); sources.feed(html); sources.close()
    heroes = [i for i in sources.images if not i['chrome'] and not i['related']]
    url = f'/mvp-assets/{image["sha256"]}.jpg'
    if (len(heroes) != 1 or heroes[0]['src'] != url or heroes[0]['alt'] != image['alt']
            or heroes[0]['srcset'] is not None or heroes[0]['alternative'] or heroes[0]['duplicate']
            or sources.has_alternative):
        raise ValueError('Data-chart hero or strict text alternative changed')
    if not any(site.article_hero_figure(image,url,prioritize=priority) in html for priority in (True,False)):
        raise ValueError('Data-chart hero markup changed')
    if html.count(site.image_rights_html(image)) != 1:
        raise ValueError('Data-chart source/designer attribution changed')
