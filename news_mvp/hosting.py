"""Offline Pages capacity guard and cache-safe derived asset retention.

Limits verified 2026-12-23 against Cloudflare's Pages platform/limits,
configuration/redirects and configuration/headers documentation. Pages has no
documented aggregate byte limit; total bytes are reported without inventing one.
"""
from news_mvp import bundle_io
import json
import math
from pathlib import Path
import re
import shutil
import time
import warnings


LIMITS = {'redirects': 2000, 'dynamic_redirects': 100, 'files': 20000,
          'largest_file': 25 * 1024 * 1024, 'header_rules': 100,
          'redirect_line_chars': 1000, 'header_line_chars': 2000,
          'total_size': None}
RETENTION_SECONDS = 14 * 86400
RETENTION_FILE = 'mvp-assets/asset-retention.json'
ASSET = re.compile(r'mvp-assets/(?:versioned/[a-f0-9]{12}/[a-zA-Z0-9_./-]+|'
                   r'responsive/[a-f0-9]{64}-(?:160|320|640|800|1280)-[a-f0-9]{64}\.jpg)')


def _asset_name(name):
    return ASSET.fullmatch(name) and not {'.', '..'} & set(name.split('/'))


def check_hosting(root, *, refuse=True):
    """Report the FINAL bundle; warn at 80%, refuse at 95% of any limit.

    Also callable as ``python -B -m news_mvp.hosting SITE [--report-only]``.
    The exception includes all measured values, so failure is actionable before
    any upload. Comments and blank lines consume no redirect/header rules.
    """
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Hosting check requires a real bundle directory')
    files = []
    for path in root.rglob('*'):
        # Match the consumer's file inventory. Linked directories are never
        # traversed by rglob; a linked file consumes an upload slot too. The
        # existing byte/containment check decides whether it may be released.
        if path.is_file():
            files.append((path.stat().st_size, path.relative_to(root).as_posix()))
    def lines(name):
        path = root / name
        return [line for line in bundle_io.read_text(path).splitlines()
                if line.strip() and not line.lstrip().startswith('#')] if path.exists() else []
    redirects, headers = lines('_redirects'), lines('_headers')
    dynamic = sum('*' in line.split()[0] or ':' in line.split()[0] for line in redirects)
    largest, name = max(files, default=(0, None))
    values = {'redirects': len(redirects), 'dynamic_redirects': dynamic,
              'files': len(files), 'largest_file': largest,
              'header_rules': sum(not line[0].isspace() for line in headers),
              'redirect_line_chars': max(map(len, redirects), default=0),
              'header_line_chars': max(map(len, headers), default=0),
              'total_size': sum(size for size, _ in files)}
    report = {'usage': values, 'limits': dict(LIMITS), 'largest_file_path': name,
              'warn_at': 0.80, 'refuse_at': 0.95, 'warnings': [], 'errors': []}
    for key, value in values.items():
        limit = LIMITS[key]
        if limit is None:
            continue
        message = f'{key}: {value}/{limit} (build ceiling {math.ceil(limit * .95)})'
        if value >= limit * .95:
            report['errors'].append(message)
        elif value >= limit * .80:
            report['warnings'].append(message)
    for message in report['warnings']:
        warnings.warn('Pages capacity warning: ' + message, RuntimeWarning)
    if refuse and report['errors']:
        raise ValueError('Pages capacity refused before upload: ' + '; '.join(report['errors']) +
                         '\n' + json.dumps(report, sort_keys=True))
    return report


def project_files(root, *, days=365, stories_per_day=5):
    """Conservative one-picture/story model with cache-safe archive retirement.

    Each new story adds one page, its original and up to three renditions. Three
    archive pages per 30 stories overestimates latest/category/archive growth.
    Reserve another 500 files for 14 days of asset versions and product growth.
    The hard rendition inventory ceiling also covers eventual backfill.
    """
    from .responsive import DIRECTORY, FILENAME, MAX_RENDITION_FILES, PICTURE_WIDTHS
    root = Path(root)
    names = [p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()]
    derived = [n for n in names if n.startswith(DIRECTORY + '/') and FILENAME.fullmatch(Path(n).name)]
    originals = [n for n in names if re.fullmatch(r'mvp-assets/[a-f0-9]{64}\.jpg', n)]
    have = {}
    for name in derived:
        match = FILENAME.fullmatch(Path(name).name)
        have.setdefault(match[1], set()).add(int(match[2]))
    pending_thumbnails = sum(320 not in have.get(Path(n).stem, set()) for n in originals)
    stories = days * stories_per_day
    archive_growth = math.ceil(stories / 30) * 3
    reserve = 500
    base = len(names) - len(derived)
    forecast = len(names) + pending_thumbnails + stories * (2 + len(PICTURE_WIDTHS)) + archive_growth + reserve
    ceiling = base + stories * 2 + MAX_RENDITION_FILES + archive_growth + reserve
    old_policy = (len(names) + max(0, len(originals) * 5 - len(derived)) +
                  stories * 7 + archive_growth + reserve)
    return {'days': days, 'stories_per_day': stories_per_day, 'new_stories': stories,
            'current_files': len(names), 'current_renditions': len(derived),
            'local_originals': len(originals), 'pending_archive_thumbnails': pending_thumbnails,
            'new_renditions_per_picture': len(PICTURE_WIDTHS),
            'rendition_inventory_ceiling': MAX_RENDITION_FILES,
            'archive_growth': archive_growth, 'asset_and_product_reserve': reserve,
            'uncapped_forecast_files': forecast,
            'archive_extras_to_retire': max(0, len(derived) + pending_thumbnails + stories * len(PICTURE_WIDTHS) - MAX_RENDITION_FILES),
            'existing_160_640_files': sum(int(FILENAME.fullmatch(Path(name).name)[2]) in (160, 640) for name in derived),
            'retirement_headroom_files': 320,
            'forecast_files': min(forecast, ceiling), 'upper_bound_files': ceiling,
            'previous_five_rendition_policy_files': old_policy,
            'target_files': 15000, 'fits_one_year': ceiling < 15000}


def asset_references(root, *, strict=True, missing=None):
    """Find immutable dependencies in pages, JSON and nested CSS/JS imports."""
    root = Path(root)
    found = set()
    for path in root.rglob('*'):
        if path.is_symlink():
            # The renderer skips/prunes linked archive candidates. They cannot
            # declare dependencies for retention or cause us to traverse them.
            continue
        if (path.is_file() and path.suffix in ('.html', '.css', '.js', '.json', '.xml')
                and 'versioned' not in path.relative_to(root).parts
                and path != root / RETENTION_FILE):
            found.update(ASSET.findall(bundle_io.read_text(path)))
    pending = list(found)
    while pending:
        name = pending.pop()
        if not _asset_name(name):
            raise ValueError('Invalid immutable asset path: ' + name)
        path = root / name
        if not path.is_file() or path.is_symlink():
            if strict:
                raise ValueError('Missing immutable asset referenced by page: ' + name)
            if missing is not None:
                missing.append(name)
            continue
        if path.suffix not in ('.css', '.js'):
            continue
        # Current theme files are concatenated; also preserve explicit absolute
        # dependencies and relative CSS imports if a future bundle uses them.
        text = bundle_io.read_text(path)
        dependencies = set(ASSET.findall(text))
        for relative in re.findall(r'(?:url\(\s*|@import\s+)[\'"]?([^\s\)\'";]+)', text):
            if relative.startswith(('data:', 'http:', 'https:', '/')):
                continue
            child = (path.parent / relative.split('?')[0]).resolve()
            if child.is_relative_to(root.resolve()):
                candidate = child.relative_to(root.resolve()).as_posix()
                if ASSET.fullmatch(candidate):
                    dependencies.add(candidate)
        for dependency in dependencies - found:
            found.add(dependency)
            pending.append(dependency)
    return {name for name in found if (root / name).is_file() and not (root / name).is_symlink()}


def capture_assets(root):
    """Call before rendering; preserve the previous release even after 14 days."""
    root = Path(root)
    if not root.exists():
        return {'previous': [], 'last_seen': {}, 'missing': []}
    missing = []
    refs = asset_references(root, strict=False, missing=missing)
    path = root / RETENTION_FILE
    ledger = json.loads(bundle_io.read_text(path)) if path.exists() else {'last_seen': {}}
    seen = ledger['last_seen']
    if not isinstance(seen, dict) or any(not _asset_name(name) or
            not isinstance(stamp, (int, float)) or not math.isfinite(stamp)
            for name, stamp in seen.items()):
        raise ValueError('Invalid asset retention ledger')
    return {'previous': sorted(refs), 'last_seen': seen, 'missing': sorted(missing)}


def seed_assets(root, previous, source, write, *, now=None):
    """Seed a fresh correction before rendering so its queue sees the full cap."""
    root, source = Path(root), Path(source)
    now = int((time.time() if now is None else now) // 86400) * 86400
    names = set(previous['previous']) | {name for name, stamp in previous['last_seen'].items()
                                         if stamp >= now - RETENTION_SECONDS}
    for name in names:
        path = root / name
        if not path.exists():
            original = source / name
            if original.is_symlink() or not original.is_file():
                previous.setdefault('missing', []).append(name)
                continue
            write(path, bundle_io.read_bytes(original))


def retain_assets(root, previous, write, *, now=None, previous_root=None):
    """Prune only owned derived assets outside current/previous/14-day usage.

    For a correction rendered into a fresh directory, copy retained dependencies
    from the previous release. Never delete originals or anything in state/media.
    """
    root = Path(root)
    now = int((time.time() if now is None else now) // 86400) * 86400
    day = int(now // 86400) * 86400
    seen = {name: int(stamp // 86400) * 86400 for name, stamp in previous['last_seen'].items()}
    protected = set(previous['previous'])
    for name in protected:
        seen[name] = day
    if previous_root is not None and Path(previous_root) != root:
        seed_assets(root, previous, previous_root, write, now=now)
    missing = []
    asset_references(root, strict=False, missing=missing)
    for name in missing:
        from .responsive import FILENAME, _renditions
        match = FILENAME.fullmatch(Path(name).name)
        if match and name.startswith('mvp-assets/responsive/'):
            original = root / ('mvp-assets/' + match[1] + '.jpg')
            if original.is_file() and not original.is_symlink():
                import hashlib
                import io
                from PIL import Image
                raw = bundle_io.read_bytes(original)
                if hashlib.sha256(raw).hexdigest() != match[1]:
                    continue
                with Image.open(io.BytesIO(raw)) as image:
                    size = image.size
                data = _renditions(raw, size, (int(match[2]),)).get(int(match[2]))
                if data and hashlib.sha256(data).hexdigest() == match[3]:
                    write(root / name, data)
    current = asset_references(root)
    protected.update(current)
    for name in current:
        seen[name] = day
    removed = []
    versions = root / 'mvp-assets/versioned'
    if versions.exists():
        for folder in versions.iterdir():
            if folder.is_symlink() or not folder.is_dir() or not re.fullmatch('[a-f0-9]{12}', folder.name):
                raise ValueError('Unexpected versioned asset directory')
            children = [p for p in folder.rglob('*') if p.is_file()]
            if any(p.is_symlink() for p in folder.rglob('*')):
                raise ValueError('Linked versioned asset')
            names = [p.relative_to(root).as_posix() for p in children]
            if not any(n in protected or seen.get(n, p.stat().st_mtime) >= now - RETENTION_SECONDS
                       for n, p in zip(names, children)):
                removed.extend(names)
                shutil.rmtree(folder)
    responsive = root / 'mvp-assets/responsive'
    if responsive.exists():
        from .responsive import FILENAME
        for path in responsive.iterdir():
            if path.is_symlink() or not path.is_file() or not FILENAME.fullmatch(path.name):
                raise ValueError('Unexpected responsive asset')
            name = path.relative_to(root).as_posix()
            if name not in protected and seen.get(name, path.stat().st_mtime) < now - RETENTION_SECONDS:
                path.unlink()
                removed.append(name)
    seen = {name: stamp for name, stamp in seen.items() if (root / name).is_file()}
    write(root / RETENTION_FILE, json.dumps({'schema_version': 1, 'last_seen': seen}, sort_keys=True) + '\n')
    return {'removed': sorted(removed), 'current': len(current), 'previous': len(previous['previous'])}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site')
    parser.add_argument('--report-only', action='store_true')
    parser.add_argument('--project', action='store_true', help='include the one-year file projection')
    args = parser.parse_args()
    result = check_hosting(args.site, refuse=False)
    if args.project:
        result['projection'] = project_files(args.site)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if args.report_only or not result['errors'] else 1)
