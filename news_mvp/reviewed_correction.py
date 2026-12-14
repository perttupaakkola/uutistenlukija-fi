"""Private, content-addressed editorial decisions for the December source review.

The independent reviews are evidence, not release authority. The operator must
select one exact bound view under the existing controller before any release.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import subprocess

from . import official, related, source_policy, source_review, text_only
from .amendment_preparation import _object
from .editorial import digest, timestamp, validate_review
from .release_contract import media
from . import source_amendment as am

PINS = Path(__file__).resolve().parents[1] / 'reviews/source-policy/decisions.json'
SCHEMA = 'reviewed-source-correction-v1'


def pin(identifier):
    return _object(PINS.read_bytes()).get(identifier)


def inputs(directory, identifier):
    am.case_for(identifier)
    expected = pin(identifier)
    names = {'assessment.json': 256 * 1024}
    if expected['media'] == 'hotlink':
        names['pixels.jpg'] = am.MAX_RAW
    if identifier == am.OODI:
        names.update({'B.html': am.MAX_RAW, 'C.html': am.MAX_RAW})
    return am._read(directory, names, private=True)


def _check_newsroom(source, data):
    source_policy.check_page(data)
    actual = related.extract_article_text(data)
    historical = source['text']
    if source['id'] == 'C' and actual != historical:
        # The exact IS capture has a rotating news ticker before its main
        # element. Never make this an approximate match or a general exception.
        marker = ' Wide ContentPlaceholder Main ContentPlaceholder Kotimaa '
        if (am.sha(data) != '4e1d6fc7694ebd7892d6b075ea2d76a0a019bac9b010d45b36db8de27478a949'
                or source['url'] != 'https://www.is.fi/kotimaa/art-2000012471830.html'
                or actual.count(marker) != 1 or historical.count(marker) != 1):
            raise ValueError('Unverified IS document')
        actual, historical = (v.split(marker, 1)[1] for v in (actual, historical))
    if actual != historical or related.extract_published(data) != source['published_at']:
        raise ValueError('Retained newsroom fact changed')


def _assessment(identifier, raw, expected, original):
    bundle = _object(raw['assessment.json'])
    candidate, decision = bundle['candidate'], bundle['text_review']
    visual = bundle['media_review'] or decision
    case = dict(original, proposal=candidate['proposal'], public_note=candidate['public_note'])
    if (digest(bundle) != expected['assessment'] or candidate['job_id'] != identifier
            or expected['original'] != digest(original) or digest(case) != candidate['case_sha256']
            or candidate['previous_case_sha256'] != digest(original)
            or candidate['media'] != expected['media'] or candidate['route'] != expected['route']
            or decision['reviewer'] != expected['reviewer'] or decision['text_verdict'] != 'accept'
            or visual['image_verdict'] != 'accept' or visual['image_sha256'] != expected['image']
            or (not bundle['media_review'] and decision['candidate_sha256'] != digest(candidate))
            or visual['candidate_sha256'] != digest(candidate)
            or decision['reviewed_at'] != expected['assessed_at']
            or visual['reviewed_at'] != expected['image_reviewed_at']):
        raise ValueError('Changed or incomplete independent assessment')
    for vote in (decision, visual):
        if (vote['job_id'] != identifier or vote['proposal_sha256'] != digest(case['proposal'])
                or vote['case_sha256'] != digest(case) or not vote['reviewer']
                or timestamp(vote['reviewed_at']) > datetime.now(timezone.utc)):
            raise ValueError('Wrong case or future assessment')
    return case, candidate


def checked_view(job, publication, state, raw):
    """Pure comparison of one predecessor, one private review and original bytes."""
    from .site import article_path
    identifier = job['id']
    expected = pin(identifier)
    case, candidate = _assessment(identifier, raw, expected, am.case_for(identifier))
    before = {**job, **publication, 'status': job['status'], 'publication_status': publication['status']}
    plan = source_review.preflight(before, {identifier: case})
    packet, old, previous = (_object(job[k]) for k in ('packet', 'draft', 'review'))
    if (publication['job_id'] != identifier or type(publication['run_id']) is not int
            or publication['run_id'] <= 0 or not re.fullmatch('[a-f0-9]{40}', publication['remote_commit'] or '')
            or media(packet, old, policy_gate=False)['image_sha256'] != publication['image_sha']
            or 'article_status' in packet or 'schema' in packet
            or '/' + article_path(job) != expected['route']
            or expected['reviewer'] in (previous.get('reviewer'), previous.get('reviewer_id'))):
        raise ValueError('Wrong predecessor or reviewer')
    primary, hashes = am._captures(packet, expected['intake'], state)
    sources = [primary] + [s for s in packet['sources'][1:] if s['id'] in plan['retained']]
    if [s['id'] for s in sources] != (['A','B','C'] if identifier == am.OODI else ['A']):
        raise ValueError('Unexpected retained source')
    for source in sources[1:]:
        _check_newsroom(source, raw[source['id']+'.html'])
    basis = dict(packet['publication_basis'], policy_sha256=digest(official.policy()),
                 source_fields_sha256=digest(primary), related_sources=len(sources)-1)
    if len(sources) > 1:
        basis.update(secondary_sha256=digest(sources[1:]), source_policy_sha256=source_policy.decision_digest())
    # Historical selection and provenance stay intact. The new assessment
    # covers these exact pixels in the replacement story. Never re-date or
    # transplant the old classifier evidence onto the new manuscript.
    image = None
    if expected['media'] != 'omit':
        image = dict(old['image'])
        for key in ('alt', 'caption'):
            if candidate.get(key):
                image[key] = candidate[key]
        if expected['media'] == 'retain':
            name = am._sha(image['sha256']) + '.jpg'
            # The operator mounts the media directory on a separate volume.
            # Resolve that trusted root once. Still refuse every symlink leaf.
            root = (Path(state) / 'media').resolve(strict=True)
            data = am._read(root, {name: am.MAX_RAW})[name]
            if image['sha256'] != expected['image']:
                raise ValueError('Different retained file')
        elif expected['media'] == 'hotlink' and image.get('hotlink'):
            data = raw['pixels.jpg']
        else:
            raise ValueError('Unrecognised photo decision')
        if am.sha(data) != expected['image']:
            raise ValueError('Changed reviewed pixels')
    final = dict(packet, sources=sources, publication_basis=basis, image=image)
    draft = dict(plan['manuscript'], image=image)
    if image is None:
        draft['publication_variant'] = text_only.variant(final)
    view = {'job_id': identifier, 'route': expected['route'], 'published': job['created_at'],
            'packet': final, 'draft': draft, 'note': case['public_note'],
            'evidence': {'assessment': expected['assessment'], 'original': hashes,
                         'job_sha256': digest(job), 'publication_sha256': digest(publication),
                         'case_sha256': digest(case), 'pixels': expected['image'],
                         'inputs': {k: am.sha(v) for k,v in raw.items()}}}
    validate_material(view)
    return view


def validate_material(view):
    """Enforce ordinary current text rules and the separately reviewed retained file."""
    from .release_contract import stock_binding
    from .image_wording import validate_generated_wording
    packet, draft = view['packet'], view['draft']
    image = draft['image']
    if image != packet['image']:
        raise ValueError('Correction image does not match packet')
    if image is None:
        text_only.validate_variant(packet, draft)
    elif image.get('generated') is True:
        validate_generated_wording(image)
    else:
        stock_binding(image)
    # Scope the prose check to the new text. The parent image evidence is
    # bound to the predecessor. Its full record and new review are both
    # pinned by the approved view digest and rechecked during reconstruction.
    return media(dict(packet, image=None), dict(draft, image=None), policy_gate=True)


def prepare(store, identifier, state, raw):
    row = store.db.execute('SELECT * FROM publications WHERE job_id=?', (identifier,)).fetchone()
    job = store.get(identifier)
    if not job or not row:
        raise ValueError('Missing correction predecessor')
    view = checked_view(job, dict(row), state, raw)
    require_pin(view)
    return {'view': view, 'view_sha256': digest(view), 'draft_sha256': digest(view['draft']),
            'before': {'draft': _object(job['draft']), 'packet': _object(job['packet'])},
            'disposition': pin(identifier)['status']}


def require_pin(view):
    key = view['job_id']
    expected = pin(key)
    if (not expected or expected.get('view') != digest(view) or expected['route'] != view['route']
            or view['job_id'] != digest(view['packet']['story_key'])
            or expected['assessment'] != view['evidence']['assessment']
            or expected['image'] != view['evidence']['pixels']):
        raise ValueError('The exact reviewed source correction changed')
    return expected


def inspect(database, identifier, directory):
    """Read-only private review. Use the SQLite CLI even when called on an archive."""
    am.case_for(identifier)
    def row(table, field):
        statement = f"SELECT * FROM {table} WHERE {field}='{identifier}'"
        rows = json.loads(subprocess.check_output(
            ['sqlite3','-readonly','-json',str(database),statement], text=True) or '[]')
        if len(rows) != 1:
            raise ValueError('Expected one deployed predecessor')
        return rows[0]
    return checked_view(row('jobs','id'), row('publications','job_id'), database.parent,
                        inputs(directory, identifier))


def decision(view, choice):
    """Bind the operator's single selected view to its prior independent review."""
    expected = require_pin(view)
    if expected['status'] != 'reviewed':
        raise ValueError('Unresolved article-specific permission')
    if set(choice) != {'accepted_view', 'at'} or choice['accepted_view'] != expected['view']:
        raise ValueError('Select the exact independent review for this story')
    when = timestamp(choice['at'])
    if (when <= timestamp(view['published']) or when > datetime.now(timezone.utc)
            or when < max(timestamp(expected[k]) for k in ('assessed_at', 'image_reviewed_at'))):
        raise ValueError('Invalid correction time')
    review = {'schema': SCHEMA, 'reviewer': expected['reviewer'],
              'independent_review_sha256': expected['assessment'],
              'assessed_at': expected['assessed_at'], 'reviewed_at': choice['at'],
              'approved': True, 'reasons': [view['note']], 'draft_sha256': digest(view['draft']),
              'view_sha256': choice['accepted_view']}
    if view['draft']['image'] is None:
        review['publication_variant'] = text_only.VARIANT
    return review


def verify(record):
    """The hosted consumer can check the pinned decision without private evidence."""
    view, vote = record['view'], record['review']
    choice = {'accepted_view': vote['view_sha256'], 'at': vote['reviewed_at']}
    if set(record) != {'view', 'review'} or digest(vote) != digest(decision(view, choice)):
        raise ValueError('Correction release differs from independent review')
    validate_review(vote, view['draft'])
    validate_material(view)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Inspect a single correction, read only.', allow_abbrev=False)
    parser.add_argument('--job', action='append', required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if len(args.job) != 1:
        parser.error('Select one full job ID')
    view = inspect(args.database, args.job[0], args.evidence)
    expected = require_pin(view)
    print(json.dumps({'view_sha256': digest(view), 'disposition': expected['status'],
                      'media': expected['media'], 'reviewer': expected['reviewer'],
                      'assessment_sha256': expected['assessment'], 'view': view},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
