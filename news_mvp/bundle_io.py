"""Share one read of each HTML file version during a render and bundle check.

The cache lives only for that operation. Stat identity/mtime/size invalidate an
entry after a write, replacement or removal; nothing survives a resumed release.
"""
from contextvars import ContextVar
from functools import wraps
from pathlib import Path

_active = ContextVar('bundle_html_reads', default=None)


def cached_reads(function):
    @wraps(function)
    def run(*args, **kwargs):
        if _active.get() is not None:
            return function(*args, **kwargs)
        token = _active.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _active.reset(token)
    return run


def read_bytes(path):
    path = Path(path)
    cache = _active.get()
    if cache is None or path.suffix != '.html':
        return path.read_bytes()
    stat = path.stat()
    signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    key = path.absolute()
    saved = cache.get(key)
    if saved is None or saved[0] != signature:
        saved = (signature, path.read_bytes())
        cache[key] = saved
    return saved[1]


def read_text(path, encoding='utf-8', errors=None):
    return read_bytes(path).decode(encoding, errors or 'strict')
