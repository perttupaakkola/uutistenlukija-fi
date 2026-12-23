"""Consolidate only equivalent, freshly rendered archive pages before hashing."""
from news_mvp import bundle_io
import json
import re
from xml.etree import ElementTree

from .index_policy import ARTICLE, ORIGIN, PageSignals, page_file
from .release_contract import REDIRECT_MAX_LINES, REDIRECT_MAX_LINE_CHARS
from .site import (LATEST_PATH, PAGE_SIZE, RSS_MAIN_LIMIT,
                   atomic_write, listing_page_path, paginated_listing_path)


class Listing(PageSignals):
    """Check the visible story order, thumbnails and structured inventory together."""

    def __init__(self):
        super().__init__()
        self.stories = []
        self.card_links = None
        self.card_count = 0
        self.lists = []
        self.pager = {}
        self.heading = False
        self.json_script = False
        self.ambiguous = False

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        values = dict(attrs)
        if tag == "article":
            if self.card_links is not None:
                self.ambiguous = True
            self.card_links = []
        if tag in ("h2", "h3"):
            self.heading = True
        if tag == "script" and values.get("type") == "application/ld+json":
            self.json_script = True
        if tag == "a":
            href = values.get("href") or ""
            if len(values) != len(attrs):
                self.ambiguous = True
            if self.heading or "/uutiset/" in href or "portal-thumb__story" in (values.get("class") or "").split():
                if self.card_links is None:
                    self.ambiguous = True
                else:
                    self.card_links.append(href)
                if self.heading:
                    self.stories.append(href)
            if values.get("rel") in ("next", "prev"):
                self.pager.setdefault(values["rel"], []).append(href)

    def handle_endtag(self, tag):
        if tag in ("h2", "h3"):
            self.heading = False
        if tag == "article":
            self.card_count += 1
            if (not self.card_links or len(self.stories) != self.card_count
                    or set(self.card_links) != {self.stories[-1]}):
                self.ambiguous = True
            self.card_links = None
        if tag == "script":
            self.json_script = False

    def handle_data(self, data):
        if self.json_script:
            payload = json.loads(data)
            if isinstance(payload, dict) and payload.get("@type") == "ItemList":
                self.lists.append(payload.get("itemListElement"))

    def inventory(self, number):
        if (self.ambiguous or len(self.lists) != 1 or not isinstance(self.lists[0], list)
                or len(self.lists[0]) != len(self.stories)
                or not 0 < len(self.stories) <= PAGE_SIZE or len(set(self.stories)) != len(self.stories)
                or self.card_links is not None or self.card_count != len(self.stories)):
            return None
        for offset, (path, item) in enumerate(zip(self.stories, self.lists[0]), 1):
            if (not ARTICLE.fullmatch(path) or not isinstance(item, dict)
                    or item.get("@type") != "ListItem" or item.get("url") != ORIGIN + path
                    or item.get("position") != (number - 1) * PAGE_SIZE + offset):
                return None
        return self.lists[0]


def listing(root, path):
    file = page_file(root, path)
    if not file:
        raise ValueError("Missing or linked listing: " + path)
    parsed = Listing()
    parsed.feed(bundle_io.read_text(file, encoding="utf-8"))
    parsed.close()
    if parsed.canonicals != [ORIGIN + path] or parsed.excluded:
        raise ValueError("Listing must be self-canonical and indexable: " + path)
    return parsed


def compare(root, numbers):
    """Read every pair before changing anything. Keep even a reordered inventory."""
    redirects = {}
    distinct = {}
    for number in sorted(numbers):
        source = listing_page_path(number)
        target = paginated_listing_path(LATEST_PATH, number)
        left = listing(root, source)
        right = listing(root, target)
        inventory = left.inventory(number)
        if inventory and inventory == right.inventory(number):
            if any(not page_file(root, story) for story in left.stories):
                raise ValueError("Archive links to a missing or linked story")
            redirects[source] = target
        else:
            distinct[source] = target
    return redirects, distinct


def redirect_lines(lines, redirects):
    """Combine exact archive pairs with the already validated legacy and hash rules."""
    combined = list(lines)
    for source, target in redirects.items():
        match = re.fullmatch(r"/sivu/([1-9][0-9]*)/", source)
        if not match or int(match[1]) < 2 or target != "/tuoreimmat" + source:
            raise ValueError("Invalid archive redirect")
        combined.append(f"{source} {target} 301")
    sources = set()
    targets = set()
    for line in combined:
        source, target, _ = line.split()
        if source in sources or len(line) > REDIRECT_MAX_LINE_CHARS:
            raise ValueError("Duplicate or overlong redirect")
        sources.add(source)
        targets.add(target)
    if sources & targets or len(combined) > REDIRECT_MAX_LINES:
        raise ValueError("Redirect chain, loop or rule limit exceeded")
    return sorted(combined)


def consolidate(root, redirects, distinct):
    """Keep distinct archives reachable even between two consolidated neighbours."""
    for source, target in distinct.items():
        file = page_file(root, source)
        body = bundle_io.read_text(file, encoding="utf-8")
        for old, new in redirects.items():
            body = body.replace(f'href="{old}"', f'href="{new}"')
        atomic_write(file, body)
        latest = page_file(root, target)
        body = bundle_io.read_text(latest, encoding="utf-8")
        if body.count("</main>") != 1:
            raise ValueError("Cannot link to distinct archive")
        link = f'<p class="empty-recovery"><a href="{source}">Etusivun arkisto</a></p>'
        atomic_write(latest, body.replace("</main>", link + "</main>"))
    for source in redirects:
        file = page_file(root, source)
        if not file or list(file.parent.iterdir()) != [file]:
            raise ValueError("Archive redirect would shadow other content")
        file.unlink()
        file.parent.rmdir()


def verify_access(root, distinct, articles):
    """Follow the Tuoreimmat pager and verify the RSS feed is its exact newest prefix."""
    feed = ElementTree.parse(root / "rss.xml")
    expected = [(node.text or "").removeprefix(ORIGIN)
                for node in feed.findall("./channel/item/link")]
    seen = []
    numbers = sorted(int(path.parent.name) for path in (root / 'tuoreimmat/sivu').glob('*/index.html')
                     if path.parent.name.isdigit())
    if numbers and numbers != list(range(2, max(numbers) + 1)):
        raise ValueError('Nonconsecutive closed archive batches')
    order = [1] + list(reversed(numbers))
    for position, number in enumerate(order):
        path = paginated_listing_path(LATEST_PATH, number)
        current = listing(root, path)
        expected_prev = [LATEST_PATH] if position else None
        if current.pager.get("prev") != expected_prev:
            raise ValueError("Broken latest archive or pager: " + path)
        next_links = current.pager.get("next")
        expected_next = [paginated_listing_path(LATEST_PATH, order[position + 1])] if position + 1 < len(order) else None
        if (next_links != expected_next or (number > 1 and len(current.stories) != PAGE_SIZE)
                or ((expected or seen) and not current.inventory(number))):
            raise ValueError("Broken latest archive or pager: " + path)
        seen.extend(current.stories)
    if (seen[:len(expected)] != expected
            or (len(expected) < RSS_MAIN_LIMIT and seen != expected)
            or len(set(seen)) != len(seen)
            or not articles.issuperset(seen)):
        raise ValueError("Latest archive differs from the published story feed")
    for source, target in distinct.items():
        if f'href="{source}"' not in bundle_io.read_text(page_file(root, target), encoding="utf-8"):
            raise ValueError("Unlinked distinct archive")
