"""Read-only hosting proof: capacity, one-year projection and five new URLs.

Usage: python -B ops/hosting_audit.py /path/to/offline/site
Does not open a database, render, publish, fetch URLs or write any state.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from news_mvp import bundle_io, hosting, responsive, slugs
from news_mvp.index_policy import page_file, read_signals


@bundle_io.cached_reads
def audit(root):
    root = Path(root)
    result = hosting.check_hosting(root)
    result['projection'] = hosting.project_files(root)
    inventory = slugs.load_frozen_aliases()
    lines = bundle_io.read_text(root / '_redirects').splitlines()
    actual = {parts[0]: parts[1] for line in lines if (parts := line.split()) and parts[0] in inventory}
    slugs.check_frozen_aliases(root)
    # Check every destination's own canonical and id suffix, including excluded
    # and held pages. A successful response for some other page is insufficient.
    for source, target in actual.items():
        page = page_file(root, target)
        identifier = source.split('/')[2]
        if (page is None or read_signals(page).canonicals != ['https://uutistenlukija.fi' + target]
                or not target.endswith(identifier[:12] + '/')):
            raise ValueError('Alias lost its own article: ' + source)
    written = {source.split('/')[2]: target[1:] for source, target in actual.items()}
    other = [line for line in lines if line.split() and line.split()[0] not in inventory]
    replay = []
    baseline = dict(slugs.frozen_aliases(written))
    for index in range(5):
        identifier = hashlib.sha256(f'hosting-audit-new-story-{index}'.encode()).hexdigest()
        written[identifier] = 'uutiset/' + slugs.article_slug(identifier, f'Uusi uutinen {index}') + '/'
        aliases = dict(slugs.frozen_aliases(written))
        if aliases != baseline:
            raise ValueError('New article changed the historical redirect set')
        replay.append(len(aliases) + len(other))
    result['alias_proof'] = {'frozen_inventory': len(inventory),
                             'omitted_aliases': slugs.omitted_aliases(written),
                             'exact_destinations_checked': len(actual),
                             'new_article_replay_counts': replay}
    files = [p for p in root.rglob('*') if p.is_file()]
    used = Counter()
    referenced = set()
    for path in files:
        if path.suffix not in ('.html', '.json') or path == root / hosting.RETENTION_FILE:
            continue
        for match in re.finditer(r'mvp-assets/responsive/([a-f0-9]{64}-(160|320|640|800|1280)-[a-f0-9]{64}\.jpg)', bundle_io.read_text(path)):
            referenced.add(match[1])
            used[match[2]] += 1
    available = Counter()
    for path in (root / 'mvp-assets/responsive').glob('*.jpg'):
        available[path.name.split('-')[1]] += 1
    refs = hosting.asset_references(root)
    versions = {Path(name).parts[2] for name in refs if name.startswith('mvp-assets/versioned/')}
    result['renditions'] = {'files_by_width': dict(available), 'references_by_width': dict(used),
                             'referenced_files': len(referenced),
                             'new_local_widths': list(responsive.PICTURE_WIDTHS),
                             'high_dpi': '1280px rendition or unchanged reviewed original'}
    result['versioned_assets'] = {'folders': len(list((root / 'mvp-assets/versioned').iterdir())),
                                   'referenced_folders': len(versions)}
    return result


if __name__ == '__main__':
    print(json.dumps(audit(sys.argv[1]), indent=2, sort_keys=True))
