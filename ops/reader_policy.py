"""Component identities and differential release/nightly decisions.

Samples, text, town identifiers and CSS query selectors are evidence, not keys.
Counts are compared as affected elements per component opportunity: adding five
cards must not turn a pre-existing card defect into a new code regression.
"""
from collections import defaultdict
import re

ALWAYS = frozenset({
    'missing-main', 'unreadable-page', 'sideways-overflow', 'script-error',
    'broken-image', 'image-not-ready', 'nonwhite-light-surface',
    'wrong-date', 'expired-promise', 'expired-promotion', 'expired-road', 'expired-road-promotion',
    'unsupported-warning-promise', 'inaccessible-table', 'table-input',
    'print-hidden-table','print-hidden-row','print-hidden-cell','print-hidden-text','print-clipped-table',
    'route-unavailable', 'missing-page-type', 'page-failed', 'checker-failed',
    'baseline-unavailable', 'release-timeout', 'invalid-design',
})


# The page was not measured: never evidence that readers already live with the fault.
UNMEASURED = frozenset({'page-failed', 'checker-failed', 'baseline-unavailable', 'release-timeout',
                        'invalid-design', 'missing-page-type', 'route-unavailable'})


def unconditional(f):
    return f['rule'] in ALWAYS or f['rule'].startswith('control-')


def component(f):
    """Legacy receipts have no DOM components: sanitize only as a fallback."""
    if f.get('component'):
        return f['component']
    selector = re.sub(r':nth-(?:of-type|child)\([^)]*\)', '', f.get('selector', 'page'))
    selector = re.sub(r'#[\w\\-]+', '', selector)
    return ' '.join(selector.strip(' >').split()) or 'page'


def identity(f):
    return (f['rule'], f.get('type', 'page'), component(f), f.get('width'),
            f.get('theme'), f.get('media', 'screen'), f.get('state', 'default'))


def rate(f):
    # Several text nodes can belong to one element. Normalize their count in JS.
    return min(1., f.get('count', 1) / max(1, f.get('opportunities', f.get('count', 1))))


def worse(f, baselines):
    if unconditional(f):
        # Severe faults need the exact page to be excused: the same fault on a sibling page is no cover.
        live = [b for b in baselines if identity(b) == identity(f) and b.get('page') == f.get('page')]
        return None if live and f['rule'] not in UNMEASURED and rate(f) <= max(rate(b) for b in live) + 1e-9 else 'severe'
    peers = [b for b in baselines if identity(b) == identity(f)]
    if not peers:
        return 'new-component-fault'
    # Use the same route when present; different article slugs use their type.
    same_page = [b for b in peers if b.get('page') == f.get('page')]
    peers = same_page or peers
    if f['rule']=='small-target':
        old_layouts={s['layout'] for b in peers for s in b.get('samples',[]) if s.get('layout')}
        new_layouts={s['layout'] for s in f.get('samples',[]) if s.get('layout')}
        if old_layouts and new_layouts:
            # Short headlines fit one line; long headlines wrap to 44 px.
            # More short titles expose the same deficient CSS contract. The
            # nightly still reports every undersized target; changing its
            # actual layout contract is a release regression.
            if new_layouts<=old_layouts:return None
            def limiting(samples):
                return min((min(s['width'],s['height']) for s in samples if 'width' in s and 'height' in s),default=44)
            old_size=limiting([s for b in peers for s in b.get('samples',[])])
            if limiting(f.get('samples',[]))<old_size-.5:return 'smaller-target'
    before = max(rate(b) for b in peers)
    after = rate(f)
    # A rise of >=10 percentage points or >=25% is clearly more damage.
    # One additional broken component instance must also be detected.
    if after > before + 1e-9 and (after-before >= .1-1e-9 or after >= before*1.25):
        return 'increased-component-fault'
    if f['rule'] == 'contrast':
        old = min((s.get('contrast', 4.5) for b in peers for s in b.get('samples', [])), default=4.5)
        new = min((s.get('contrast', 4.5) for s in f.get('samples', [])), default=4.5)
        if new < old - .1:
            return 'worse-contrast'
    return None


def release_decision(candidate, live):
    refused, remaining = [], []
    for finding in candidate:
        finding = dict(finding, component=component(finding))
        reason = worse(finding, live)
        if reason:
            refused.append(dict(finding, refusal=reason))
        else:
            remaining.append(dict(finding, already_live=True) if unconditional(finding) else finding)
    return refused, remaining


def nightly_summary(findings, previous=()):
    """Sort by affected pages (reader reach proxy, never fabricated traffic)."""
    groups = defaultdict(list)
    for finding in findings:
        groups[(finding['rule'], component(finding))].append(finding)
    rows = []
    for (rule, name), values in groups.items():
        pages = sorted({f.get('page', '?') for f in values})
        rows.append({'rule': rule, 'component': name, 'affected_pages': len(pages),
                     'page_types': sorted({f.get('type', 'page') for f in values}),
                     'pages': pages, 'variants': len(values),
                     'sample': {k: values[0].get(k) for k in ('page','screenshot','message')}})
    rows.sort(key=lambda r: (-r['affected_pages'], r['rule'], r['component']))
    old = {identity(f) for f in previous}
    alerts = [dict(f, alert='always-refuse' if unconditional(f) else 'new-since-previous-night')
              for f in findings if unconditional(f) or identity(f) not in old]
    return rows, alerts
