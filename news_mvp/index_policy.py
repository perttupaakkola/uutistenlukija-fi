"""Reviewed news exclusions and offline checks on the actual candidate pages."""
from news_mvp import bundle_io
import hashlib
from copy import deepcopy
from functools import lru_cache
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from xml.etree import ElementTree

_FILE = Path(__file__).with_name("search_noindex.json")
# Deliberate editorial changes require review of the diff AND a new inventory pin.
# Whitespace and row order have no bearing on the decision.
REVIEWED_COUNT = 962
REVIEWED_SHA256 = "66fc8fdd45c963d81ce4be0ad2b626124a8b5f86bec05896df79ea53d8567f40"
ORIGIN = "https://uutistenlukija.fi"
ARTICLE = re.compile(r"/uutiset/(?:[a-z0-9]+-)*[0-9a-f]{12}/")
ROUTE = re.compile(r"/(?:[a-z0-9-]+/)*")


def _load():
    try:
        if _FILE.is_symlink():
            raise ValueError("Unexpected linked policy")
        rows = json.loads(bundle_io.read_text(_FILE, encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError("Unreadable search_noindex.json") from error
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty news exclusion list")
    if any(not isinstance(path, str) or not ARTICLE.fullmatch(path) for path in rows):
        raise ValueError("Expected normalized canonical article paths")
    if len(set(rows)) != len(rows):
        raise ValueError("Duplicate news exclusion")
    sha = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()
    if len(rows) != REVIEWED_COUNT or sha != REVIEWED_SHA256:
        raise ValueError("Unreviewed search exclusion inventory change")
    return frozenset(rows)


NOINDEX_PATHS = _load()
_EXCLUDED_IDS = {path[-13:-1] for path in NOINDEX_PATHS}


def verify_policy():
    """Re-read on every build, even inside a long-lived worker."""
    if _load() != NOINDEX_PATHS:
        raise ValueError("Exclusion inventory changed since worker start")


def indexable(path, draft=None):
    """Keep the exclusion even on a fresh render with a changed headline."""
    canonical = "/" + str(path).strip("/") + "/"
    return canonical not in NOINDEX_PATHS and canonical[-13:-1] not in _EXCLUDED_IDS


def verify_deployed_paths(paths):
    """A stable, already published route may not silently change its slug."""
    for path in paths:
        canonical = "/" + path.strip("/") + "/"
        if not indexable(canonical) and canonical not in NOINDEX_PATHS:
            raise ValueError("Excluded article changed slug, review the canonical path")


def sitemap_paths(root):
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    doc = ElementTree.parse(root / "sitemap.xml").getroot()
    paths = set()
    if doc.tag != ns + "urlset" or not len(doc):
        raise ValueError("Empty or invalid sitemap")
    for item in doc:
        locs = item.findall(ns + "loc")
        if item.tag != ns + "url" or len(locs) != 1:
            raise ValueError("Ambiguous sitemap URL")
        url = locs[0].text or ""
        path = url.removeprefix(ORIGIN)
        if url != ORIGIN + path or not ROUTE.fullmatch(path) or path in paths:
            raise ValueError("Invalid or duplicate sitemap URL: " + url)
        paths.add(path)
    return paths


def page_file(root, path):
    """Return a real local page only. Never traverse a symlink."""
    if not ROUTE.fullmatch(path) or root.is_symlink():
        return None
    node = root
    for part in (*Path(path[1:]).parts, "index.html"):
        node = node / part
        if node.is_symlink():
            return None
    return node if node.is_file() else None


class PageSignals(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonicals = []
        self.robots = []
        self.googlebot = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "link" and any(k == "rel" and "canonical" in (v or "").lower().split()
                                  for k, v in attrs):
            self.canonicals.append(values.get("href") if len(values) == len(attrs) else None)
        if tag == "meta":
            for key, name in attrs:
                name = (name or "").strip().lower()
                if key == "name" and name in ("robots", "googlebot"):
                    if len(values) != len(attrs) or not values.get("content"):
                        raise ValueError("Ambiguous robots metadata")
                    getattr(self, name).append(values["content"].lower())

    @property
    def directives(self):
        return set(re.split(r"[,\s]+", " ".join(self.robots + self.googlebot)))

    @property
    def excluded(self):
        return bool(self.directives.intersection({"noindex", "none"}))


def read_signals(file):
    # Re-read the current file; only the exact-byte parse is shared. Every
    # caller gets its own parser and all policy/path decisions remain live.
    return deepcopy(_parsed_signals(bundle_io.read_text(file, encoding="utf-8"), PageSignals))


@lru_cache(maxsize=128)
def _parsed_signals(markup, parser_type):
    parser = parser_type()
    parser.feed(markup)
    parser.close()
    return parser


# Individually observed in live HTML and in the receipt on 14 December.
# These digests are for separate noindex proposals ONLY. This code cannot
# create a held page, enrol a job or turn a failed dispatch into a release.
# An operator must resolve the record or stage the reviewed hold explicitly.
HOLD_PROPOSALS = {
    "uutiset/vilkun-matkustajamaarat-kasvoivat-kuopion-14d59935c7b1/index.html":
        "4a96c68b2975452e141bbb6d3e84cde8a13718b38846ee710c31c63825887c02",
    "uutiset/helsinki-laajentaa-kirjausapurin-testausta-uusiin-yksikoihin-37747f264119/index.html":
        "1997255e48fbe7b08a653634cae0bfc0dff00a2b6fe5550feaa954e032f0ef47",
    "uutiset/oulun-poliisi-luopui-alaikaisen-kuljettajan-takaa-ajosta-6b0662dc1041/index.html":
        "b223137aa2ddef7633cd13120aa2415c494f48de513feb1446bb14799d156fd7",
}


def quarantine_old_renders(root, inactive):
    """Keep aborted drafts for investigation outside the next static bundle.

    Only exact renderer paths of known, inactive jobs qualify. A previously
    observed public URL needs individual reconciliation even if its database
    record was never marked deployed. Never follow links or remove a directory.
    """
    public_without_receipt = {Path(f).parent.name[-12:] for f in HOLD_PROPOSALS}
    for identifier, path in inactive:
        if (identifier[:12] in public_without_receipt or not ARTICLE.fullmatch(path)
                or not path.endswith("-" + identifier[:12] + "/")):
            continue
        page = page_file(root, path)
        if page is None:
            continue
        storage = root.parent / "unreleased-articles"
        if storage.is_symlink():
            raise ValueError("Invalid archive of unreleased renders")
        storage.mkdir(mode=0o700, exist_ok=True)
        sha = hashlib.sha256(bundle_io.read_bytes(page)).hexdigest()
        dest = storage / (identifier[:12] + "-" + sha + ".html")
        if dest.is_symlink() or (dest.exists() and bundle_io.read_bytes(dest) != bundle_io.read_bytes(page)):
            raise ValueError("Unreleased article evidence conflict")
        page.replace(dest)


def preserve_reviewed_holds(previous, staging, prior_files, articles):
    """Carry through only holds already reconciled in the remote predecessor.

    A source amendment renders into an empty directory. Never use a fresh
    correction to install a proposed hold or to drop an unlisted public URL.
    """
    from .site import atomic_write
    if not isinstance(prior_files, dict):
        raise ValueError("Missing prior article inventory")
    for name, approved in HOLD_PROPOSALS.items():
        path = "/" + name.removesuffix("index.html")
        if name not in prior_files or path in articles:
            continue
        page = page_file(previous, path)
        if prior_files[name] != approved or page is None:
            raise ValueError("Reconcile unlisted article before correction: " + name)
        data = bundle_io.read_bytes(page)
        if hashlib.sha256(data).hexdigest() != approved:
            raise ValueError("Local hold differs from prior release")
        # A held page may have unique local images absent from the job set.
        for sha in set(re.findall(r"/mvp-assets/([0-9a-f]{64})[.]jpg", data.decode())):
            asset = "mvp-assets/" + sha + ".jpg"
            original = previous / asset
            if (prior_files.get(asset) != sha or original.parent.is_symlink() or
                    original.is_symlink() or not original.is_file()):
                raise ValueError("Held article image is missing or unverified")
            pixels = bundle_io.read_bytes(original)
            if hashlib.sha256(pixels).hexdigest() != sha:
                raise ValueError("Held article image changed")
            atomic_write(staging / asset, pixels)
        atomic_write(staging / name, data)


def check_article_files(root, articles, aliases):
    """A previous failed render must never add a story to a later receipt.

    The build directory is reused. Keep only the rendered article inventory
    and same-job hash aliases. Late/unowned files must be reconciled, never
    silently promoted via the recursive receipt hash.
    """
    news = root / "uutiset"
    if news.is_symlink() or not news.is_dir():
        raise ValueError("Invalid article directory")
    allowed = {path.strip("/") + "/index.html" for path in articles}
    for source, target in aliases:
        if target not in articles or not re.fullmatch(r"/uutiset/[a-f0-9]{64}/", source):
            raise ValueError("Invalid article alias inventory")
        allowed.add(source.strip("/") + "/index.html")
    for name, sha in HOLD_PROPOSALS.items():
        path = "/" + name.removesuffix("index.html")
        page = page_file(root, path)
        if name in allowed or page is None or hashlib.sha256(bundle_io.read_bytes(page)).hexdigest() != sha:
            continue
        signals = read_signals(page)
        if (signals.canonicals != [ORIGIN + path] or not signals.excluded or
                "follow" not in signals.directives or path in sitemap_paths(root)):
            raise ValueError("Invalid held article")
        allowed.add(name)
    extras = sorted(str(f.relative_to(root)) for f in news.rglob("*")
                    if f.is_file() and str(f.relative_to(root)) not in allowed)
    if extras:
        raise ValueError(f"{len(extras)} files outside current article inventory: {extras[:3]}")


def check_bundle(root, articles, redirects, technology_populated):
    """Check the final sitemap, including non-news entries, against rendered robots."""
    verify_policy()
    paths = sitemap_paths(root)
    if paths & (NOINDEX_PATHS | set(redirects)):
        raise ValueError("Excluded or redirected page in sitemap")
    expected = {path for path in articles if indexable(path)}
    if {path for path in paths if path.startswith("/uutiset/")} != expected:
        raise ValueError("Sitemap differs from the eligible news inventory")
    if ("/categories/teknologia/" in paths) != technology_populated:
        raise ValueError("Technology sitemap entry differs from its inventory")
    for path in sorted(paths | articles):
        file = page_file(root, path)
        if not file:
            raise ValueError("Missing or linked index candidate: " + path)
        signals = read_signals(file)
        if path in paths and signals.excluded:
            raise ValueError("Rendered noindex page in sitemap: " + path)
        if path in articles:
            decision = "index" if indexable(path) else "noindex"
            required = {decision, "follow"}
            forbidden = {"none", "nofollow", "noindex" if decision == "index" else "index"}
            if (len(signals.robots) != 1 or not required.issubset(re.split(r"[,\s]+", signals.robots[0]))
                    or signals.directives & forbidden):
                raise ValueError("Rendered article robots differ from policy: " + path)
