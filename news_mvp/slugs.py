"""Readable article URLs derived from the reviewed headline.

Measured problem: every article lived at `/uutiset/<64-char sha256>/`. The hash carries
no keywords, is unreadable in a share, and gives a search engine nothing to match on —
part of why 8,443 impressions converted at only 1.75% CTR.

The initial slug is derived from the reviewed title and job id. Published routes
come from the frozen historical inventory or the write-once SQLite address table:

  - headline corrections keep the first published address,
  - the job id stays the stable identity and remains the suffix, keeping every slug
    unique even when two articles share a headline,
  - reviewed historic hash URLs keep their frozen redirects; new articles need only
    their readable address and consume no static redirect rule.

Finnish characters are transliterated (ä->a, ö->o, å->a) because non-ASCII in a path is
percent-encoded in the SERP, which reads worse than the plain ASCII form.
"""
from news_mvp import bundle_io

import re
from functools import lru_cache
import unicodedata
import hashlib
import json
from pathlib import Path

MAX_SLUG_WORDS = 8
MAX_SLUG_CHARS = 60
ID_SUFFIX = 12
FROZEN_ALIASES_SHA256 = '19c911ece348f6bff5d3f8821a78eb882a134799bcaa58274206dd96cae6a4ad'

# Finnish and common Nordic letters map to plain ASCII rather than being dropped.
_TRANSLITERATE = str.maketrans({
    "ä": "a", "ö": "o", "å": "a", "Ä": "A", "Ö": "O", "Å": "A",
    "š": "s", "ž": "z", "ü": "u", "é": "e", "è": "e", "á": "a",
})

# Words that carry no search value in a URL and only consume slug width.
_STOPWORDS = {
    "ja", "tai", "on", "ei", "se", "että", "kun", "myös", "sekä", "mutta",
    "eli", "joka", "joka", "tämä", "näin", "varten", "kanssa", "mukaan",
}


def slugify(text, max_words=MAX_SLUG_WORDS, max_chars=MAX_SLUG_CHARS):
    """ASCII, lowercase, hyphenated slug from a headline."""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).translate(_TRANSLITERATE)
    # Decompose any remaining accents, then strip what is left.
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    if not value:
        return ""
    words = [w for w in value.split("-") if w]
    # Drop stopwords only if enough substance remains; never empty the slug.
    trimmed = [w for w in words if w not in _STOPWORDS]
    if len(trimmed) >= 2:
        words = trimmed
    words = words[:max_words]
    slug = "-".join(words)
    if len(slug) > max_chars:
        slug = slug[:max_chars].rsplit("-", 1)[0]
    return slug.strip("-")


def article_slug(job_id, title):
    """`<readable-slug>-<id-prefix>`, or a bare id prefix when no slug is possible.

    The id suffix guarantees uniqueness and stays stable even if the title is later
    edited, so a slug is never silently reassigned to a different article.
    """
    identifier = str(job_id)
    suffix = identifier[:ID_SUFFIX]
    base = slugify(title)
    return f"{base}-{suffix}" if base else suffix


def is_legacy_hash_path(path):
    """True when `path` is a bare 64-char hex article id (the pre-slug form)."""
    return bool(re.fullmatch(r"[0-9a-f]{64}", str(path).strip("/")))


def redirect_line(old_path, new_path, status=301):
    """One Cloudflare Pages `_redirects` entry. 301 keeps accumulated ranking signal."""
    return f"/{str(old_path).strip('/')}/ /{str(new_path).strip('/')}/ {status}"


@lru_cache(maxsize=1)
def load_frozen_aliases():
    """Reviewed same-article addresses; never infer aliases from new jobs."""
    document = json.loads(bundle_io.read_text(Path(__file__).with_name('frozen_hash_aliases.json')))
    rows = document['aliases']
    lines = [' '.join(row) for row in rows]
    if (document.get('schema_version') != 1 or len(rows) != 1409 or
            hashlib.sha256(('\n'.join(lines) + '\n').encode()).hexdigest() !=
            FROZEN_ALIASES_SHA256):
        raise ValueError('Frozen hash alias inventory changed; explicit review required')
    result = {}
    for source, target, status in rows:
        match = re.fullmatch(r'/uutiset/([0-9a-f]{64})/', source)
        if (not match or status != '301' or source in result or
                not re.fullmatch(r'/uutiset/[a-z0-9-]*' + match[1][:12] + r'/', target)):
            raise ValueError('Invalid frozen same-article alias')
        result[source] = target
    return result


def frozen_aliases(written):
    """Select only present articles, refusing any change to an old destination."""
    inventory = load_frozen_aliases()
    result = []
    for identifier, path in written.items():
        if not is_legacy_hash_path(identifier):
            continue
        source = '/uutiset/' + identifier + '/'
        if source not in inventory:
            continue
        if inventory[source] != '/' + path:
            raise ValueError('Frozen hash alias destination changed: ' + source)
        result.append((source, inventory[source]))
    return result


def check_frozen_aliases(root):
    """The final file may neither invent hash aliases nor lose a present old one."""
    from .index_policy import page_file, read_signals
    root = Path(root)
    inventory = load_frozen_aliases()
    path = root / '_redirects'
    actual = {}
    for line in bundle_io.read_text(path).splitlines() if path.exists() else ():
        parts = line.split()
        if not parts or not re.fullmatch(r'/uutiset/[a-f0-9]{64}/', parts[0]):
            continue
        if (len(parts) != 3 or parts[2] != '301' or parts[0] in actual or
                inventory.get(parts[0]) != parts[1]):
            raise ValueError('Unreviewed or changed frozen hash alias: ' + line)
        actual[parts[0]] = parts[1]
    for source, target in inventory.items():
        page = page_file(root, target)
        if page is not None:
            if source not in actual:
                # Ineligible/mis-canonical fixtures must not acquire an alias.
                if read_signals(page).canonicals == ['https://uutistenlukija.fi' + target]:
                    raise ValueError('Missing frozen hash alias: ' + source)
            elif read_signals(page).canonicals != ['https://uutistenlukija.fi' + target]:
                raise ValueError('Frozen hash alias lost its exact canonical: ' + source)
        elif source in actual:
            raise ValueError('Frozen hash alias destination is absent: ' + source)


def omitted_aliases(written):
    """Explain individual retired/ineligible targets without stopping other news."""
    return [{'source': source, 'target': target, 'reason': 'target absent or not eligible in this release'}
            for source, target in load_frozen_aliases().items()
            if written.get(source.split('/')[2]) != target.lstrip('/')]


def receipt_article_file(receipt):
    """Bind a release route to its story identity, independently of its current title."""
    from .addresses import validate
    path = (receipt['anchor_article_file'] if receipt.get('release_kind') == 'site_refresh'
            else (receipt.get('new_article_files') or [None])[0])
    if not isinstance(path, str) or not path.endswith('/index.html'):
        raise ValueError('Missing canonical article file')
    validate(receipt['job_id'], path.removesuffix('index.html'))
    frozen = load_frozen_aliases().get('/uutiset/' + receipt['job_id'] + '/')
    if frozen and path != frozen.lstrip('/') + 'index.html':
        raise ValueError('Changed frozen article address')
    return path
