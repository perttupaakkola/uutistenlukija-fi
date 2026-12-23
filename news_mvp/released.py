"""Git identity for archive releases, independent of the editable checkout."""
import hashlib
import json
from pathlib import Path


def public_source_paths(paths):
    """Keep local operational preimages/evidence out of generated source uploads."""
    return [name for name in paths if not name.startswith(('ops/cutover/', 'ops/evidence/'))]


def git_answer(root, args):
    marker = Path(root) / '.release.json'
    if not marker.is_file():
        return None
    manifest = json.loads(marker.read_text())
    if args == ('git', 'rev-parse', 'HEAD'):
        return manifest['source_commit']
    if args == ('git', 'ls-files'):
        return '\n'.join(manifest['tracked_files'])
    if args == ('git', 'status', '--porcelain', '--untracked-files=no'):
        # No .git in an archive. Fail closed if anyone changes released bytes.
        for name, expected in manifest['files'].items():
            path = Path(root) / name
            if (path.is_symlink() or not path.is_file() or
                    hashlib.sha256(path.read_bytes()).hexdigest() != expected):
                raise ValueError('Released source changed: ' + name)
        return ''
    return None
