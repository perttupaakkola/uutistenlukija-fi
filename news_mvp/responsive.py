"""Bounded public renditions of the same reviewed image bytes.

The article, social metadata, full-size fallback and historical image identity
all keep the same original. Only the renderer needs Pillow. The release checker
can verify both content addresses and the story link with the standard library.
"""
from news_mvp import bundle_io
import hashlib
import html
import io
import json
import re
import sqlite3
import time

from .image_wording import AI_TERMS_URL, generated_credit_html


DIRECTORY = "mvp-assets/responsive"
SHA = r"[0-9a-f]{64}"
FILENAME = re.compile(rf"({SHA})-(160|320|640|800|1280)-({SHA})\.jpg")
LEAD_WIDTHS = (640, 800, 1280)
THUMB_WIDTHS = (160, 320)
# The lead spans the padded container below 901px. On desktop allow for
# object-fit:cover over the full 510px-tall lead, including narrow columns.
SIZES = {
    "lead": "(max-width: 430px) calc(100vw - 24px), (max-width: 900px) calc(100vw - 32px), 780px",
    "portal-teaser__thumb": "(max-width: 430px) 86px, (max-width: 900px) 92px, 136px",
    "hero": "(max-width: 760px) calc(100vw - 24px), 760px",
    "portal-feed-item__thumb": "(max-width: 600px) 78px, 112px",
    "portal-row-card__thumb": "(max-width: 430px) 86px, (max-width: 900px) 92px, 112px",
    "section-feature": "(max-width: 430px) calc(100vw - 24px), (max-width: 900px) calc(100vw - 32px), 580px",
    "related-story__thumb": "(max-width: 600px) 88px, 112px",
}


def _eligible(image, url):
    # This is an extra restriction after validate_draft, media, validate_review
    # and resolved_image_url, never an authorization path for another image.
    if not image or image.get("generated") is not True:
        return False
    sha = image.get("sha256")
    pixels = image.get("pixels")
    review = image.get("pixel_review")
    return (isinstance(sha, str) and re.fullmatch(SHA, sha)
            and image.get("local_path") == f"media/{sha}.jpg"
            and url == f"/mvp-assets/{sha}.jpg"
            and image.get("url") == f"https://uutistenlukija.fi/media/{sha}.jpg"
            and image.get("source_url") == image.get("license_url") == AI_TERMS_URL
            and image.get("license") in ("AI-generated image", "AI-generated illustration")
            and not {"stock_provenance", "stock_provenance_sha256", "hotlink"} & image.keys()
            and isinstance(review, dict) and review.get("approved") is True
            and review.get("image_sha256") == sha and review.get("no_people") is True
            and isinstance(pixels, dict) and all(type(pixels.get(key)) is int
                                                 and 0 < pixels[key] <= 4096
                                                 for key in ("width", "height")))


def _renditions(raw, size, widths):
    """Downsample the entire reviewed RGB JPEG, without cropping or enlarging."""
    try:
        from PIL import Image
        from PIL.Image import Resampling
    except ImportError:
        import warnings
        warnings.warn("Responsive image fallback: Pillow is unavailable", RuntimeWarning)
        return {}
    result = {}
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG",)) as original:
            if (original.size != size or original.mode != "RGB" or
                    original.getexif().get(274, 1) != 1 or original.info.get("icc_profile")):
                return {}
            if not any(width < original.width for width in widths):
                return {}
            original.load()
            for width in widths:
                if width >= original.width:
                    continue
                height = round(original.height * width / original.width)
                encoded = io.BytesIO()
                # Pillow's integer pre-reduction avoids a full-resolution
                # Lanczos convolution for tiny thumbs. It preserves the entire
                # reviewed frame, ratio and quality; the new bytes are freshly
                # content-addressed and validated like every other rendition.
                with original.resize((width, height), Resampling.LANCZOS, reducing_gap=3.0) as scaled:
                    scaled.save(encoded, format="JPEG", quality=84, optimize=True)
                if encoded.tell() < len(raw):
                    result[width] = encoded.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        # Never substitute a different image if an old file cannot be resized.
        return {}
    return result


def home_candidates(items, output_dir, write, *, lead_link=None):
    """Bound the work and derived file set to the current front page only."""
    directory = output_dir / DIRECTORY
    if directory.parent.is_symlink() or directory.is_symlink():
        raise ValueError("Unexpected linked responsive image directory")
    active = set()
    candidates = {}
    for position, (_, _, link, _, _, image, url) in enumerate(items):
        if not _eligible(image, url):
            continue
        sha = image["sha256"]
        raw = bundle_io.read_bytes(output_dir / url.lstrip("/"))
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Responsive original differs from reviewed image")
        pixels = image["pixels"]
        lead = link == lead_link if lead_link is not None else position == 0
        widths = (800, 1280) if lead else (320,)
        parts = _renditions(raw, (pixels["width"], pixels["height"]), widths)
        if not parts:
            continue
        sources = []
        for width, data in parts.items():
            name = f"{sha}-{width}-{hashlib.sha256(data).hexdigest()}.jpg"
            path = directory / name
            if path.is_symlink() or path.with_name(name + ".tmp").is_symlink():
                raise ValueError("Unexpected linked responsive image")
            if name not in active:
                write(path, data)
                active.add(name)
            sources.append(f"/{DIRECTORY}/{name} {width}w")
        if lead or max(parts) < max(widths):
            sources.append(f'{url} {pixels["width"]}w')
        candidates[link] = sources

    # Render directories may be reused. Only this renderer's exact filenames
    # are disposable. Neither reviewed originals nor state/media live here.
    if directory.exists():
        for path in directory.iterdir():
            if path.is_symlink() or not path.is_file() or not FILENAME.fullmatch(path.name):
                raise ValueError("Unexpected responsive image file")
            if path.name not in active:
                path.unlink()
    return candidates


def guide_candidates(items, output, write, renditions):
    """The two fixed directory cards cannot wait behind the news archive queue.

    Reuse existing candidates and the exact same content-addressed encoder.
    This tiny separate slot is bounded to two 320px files (512 KiB each), after
    article rendering, so it never changes the article queue or article bytes.
    """
    if len(items) > 2:
        raise ValueError('Guide directory thumbnail bound exceeded')
    result = {}
    for _job, _draft, link, _day, _fixture, image, url in items:
        parts = renditions.candidates(image, url, 'portal-feed-item__thumb')
        if parts or not image or not image.get('local_path'):
            result[link] = parts
            continue
        sha = image.get('sha256', '')
        if (not re.fullmatch(SHA, sha) or url != f'/mvp-assets/{sha}.jpg'
                or (image.get('generated') is True and not _eligible(image, url))):
            continue
        from .site import image_dimensions
        size = image_dimensions(image)
        if not size or max(size) > 4096:
            continue
        raw = bundle_io.read_bytes(output / url[1:])
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError('Guide thumbnail original differs from reviewed image')
        for width, data in _renditions(raw, size, (320,)).items():
            if len(data) > 512 * 1024:
                raise ValueError('Guide thumbnail byte bound exceeded')
            name = f'{sha}-{width}-{hashlib.sha256(data).hexdigest()}.jpg'
            target = output / DIRECTORY / name
            if target.is_symlink() or target.with_name(name + '.tmp').is_symlink():
                raise ValueError('Linked guide thumbnail')
            if not target.exists():
                if sum(1 for _ in (output / DIRECTORY).glob('*.jpg')) >= MAX_RENDITION_FILES:
                    continue
                write(target, data)
            elif bundle_io.read_bytes(target) != data:
                raise ValueError('Changed content-addressed guide thumbnail')
            result[link] = [f'/{DIRECTORY}/{name} {width}w']
    return result


def attributes(candidates, slot, dimensions):
    if not candidates:
        return ""
    srcset = html.escape(", ".join(candidates), quote=True)
    attrs = f' srcset="{srcset}" sizes="{SIZES[slot]}"'
    if slot == "lead":
        # Lock the reviewed ratio even where resized JPEG height rounds by a
        # fraction of a CSS pixel. Desktop already sets both box dimensions.
        width, height = dimensions
        attrs += f' style="aspect-ratio:{width}/{height}"'
    return attrs


def _check_candidates(attrs, slot, files, used):
    src = attrs.get("src") or ""
    match = re.fullmatch(rf"/mvp-assets/({SHA})\.jpg", src)
    if not match or files.get(src[1:]) != match[1] or attrs.get("sizes") != SIZES[slot]:
        raise ValueError("Unbound responsive image source or sizes")
    sha = match[1]
    width = int(attrs.get("width") or 0)
    height = int(attrs.get("height") or 0)
    if not 0 < width <= 4096 or not 0 < height <= 4096:
        raise ValueError("Invalid responsive image dimensions")
    lead = slot == "lead"
    if lead and attrs.get("style") != f"aspect-ratio:{width}/{height}":
        raise ValueError("Changed responsive lead proportions")
    allowed = LEAD_WIDTHS if lead else THUMB_WIDTHS
    parts = (attrs.get("srcset") or "").split(", ")
    original = f"{src} {width}w"
    full = parts[-1] == original
    if full:
        parts.pop()
    previous = 0
    for part in parts:
        url, _, descriptor = part.partition(" ")
        name = url.removeprefix(f"/{DIRECTORY}/")
        found = FILENAME.fullmatch(name)
        if (not found or url != f"/{DIRECTORY}/{name}" or found[1] != sha
                or files.get(url[1:]) != found[3] or descriptor != found[2] + "w"
                or int(found[2]) not in allowed or not previous < int(found[2]) < width):
            raise ValueError("Unverified responsive image candidate")
        previous = int(found[2])
        used.add(url[1:])
    if not parts or full != (lead or previous < max(allowed)):
        raise ValueError("Invalid responsive image fallback")


def check_home(markup, files, target_page, reviewed):
    """Bind all alternatives to the same linked, credited hero and release bytes."""
    from .release_contract import _ImageSources, _amendment_fragment, _amendment_nodes
    inventory = {name for name in files if name.startswith(DIRECTORY + "/")}
    if not inventory and not re.search(r"srcset|<(?:picture|source)\b", markup, re.I):
        return
    root = _amendment_fragment(markup)
    nodes = list(_amendment_nodes(root))
    if any(tag in ("picture", "source") or "imagesrcset" in attrs for tag, attrs, _ in nodes):
        raise ValueError("Unexpected alternative image markup on homepage")
    pending = {id(attrs) for _, attrs, _ in nodes if "srcset" in attrs}
    used = set()
    for card in (node for node in nodes if node[0] == "article"):
        children = list(_amendment_nodes(card))
        images = [attrs for tag, attrs, _ in children if tag == "img"]
        if not any("srcset" in attrs for attrs in images):
            continue
        links = {a.get("href") for tag, a, _ in children if tag == "a"}
        if len(images) != 1 or len(links) != 1 or id(images[0]) not in pending:
            raise ValueError("Ambiguous responsive story or image")
        href = links.pop()
        if not re.fullmatch(r"/uutiset/[a-z0-9-]+/", href or ""):
            raise ValueError("Invalid responsive story destination")
        attrs = images[0]
        slots = {name for tag, a, _ in children if tag == "div"
                 for name in a.get("class", "").split()
                 if name in ("portal-lead__image", "portal-teaser__thumb", "portal-row-card__thumb")}
        if len(slots) != 1:
            raise ValueError("Invalid responsive story slot")
        slot = slots.pop()
        role = "lead" if slot == "portal-lead__image" else "thumbnail"
        if attrs.get("data-image-fallback") != role:
            raise ValueError("Responsive image role changed")
        _check_candidates(attrs, "lead" if role == "lead" else slot, files, used)
        # A receipt carries the actual draft only for its anchor and any
        # explicit correction records. Check those records again when present.
        path = href.lstrip("/") + "index.html"
        if path in reviewed and not _eligible(reviewed[path], attrs["src"]):
            raise ValueError("Responsive image not eligible under reviewed draft")
        target = target_page(href)
        parser = _ImageSources()
        parser.feed(target)
        parser.close()
        heroes = [item for item in parser.images if item["hero"]]
        if (len(heroes) != 1 or heroes[0]["duplicate"] or heroes[0]["srcset"] is not None
                or parser.has_alternative or generated_credit_html() + "</figure>" not in target
                or any(heroes[0][key] != attrs.get(key) for key in ("src", "alt", "width", "height"))):
            raise ValueError("Responsive image differs from the credited story hero")
        pending.remove(id(attrs))
    if pending or used != inventory:
        raise ValueError("Unexpected responsive image or unused rendition")


# At four upload workers this adds at most 96 blobs / 4 MiB to one release,
# rather than thousands of archive files. Reused content addresses cost no uploads.
MAX_NEW_FILES = 96
MAX_NEW_BYTES = 4 * 1024 * 1024
MAX_CHANGED_ARTICLES = 64
ALL_WIDTHS = (160, 320, 640, 800, 1280)
# Three derived files: 320px thumbnails and 800/1280px heroes. Offer existing
# 160/640px files until retired, without generating new ones. Originals cover
# larger displays without upscaling or changing reviewed pixels.
PICTURE_WIDTHS = (320, 800, 1280)
# Leaves room for a year of article originals, pages, archives and retained
# script/style versions below 15,000 total files, including retiring renditions.
# Begin retiring archive extras 320 slots early: over 14 days of five stories/day
# (210 files), plus a complete 96-file batch, while cached pages keep working.
MAX_RENDITION_FILES = 7300
_tick_budget = None


def tick_budget(token):
    """Share the file/byte allowance across rebuilds of one scheduled tick."""
    global _tick_budget
    _tick_budget = ({"files": 0, "bytes": 0, "articles": set()}
                    if token is not None else None)


def release_token(store):
    """Advance staged backfill only after a recorded successful deployment.

    A failed/preparing release must not accumulate another 96 files on every
    retry and eventually turn one article into a thousand-blob upload.
    """
    db = getattr(store, "db", None)
    if not isinstance(db, sqlite3.Connection):
        return None
    heads = {}
    for table in ("publications", "site_refreshes", "source_corrections"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            if not {"remote_commit", "status"} <= columns:
                continue
            row = db.execute(f"SELECT remote_commit FROM {table} WHERE status='deployed' ORDER BY rowid DESC LIMIT 1").fetchone()
            if row and re.fullmatch(r"[0-9a-f]{40}", row[0] or ""):
                heads[table] = row[0]
    return hashlib.sha256(json.dumps(heads, sort_keys=True).encode()).hexdigest() if heads else None


def hotlink_candidates(image, url, slot):
    """Use Unsplash's existing image CDN without fetching or caching their photos.

    Keep the photo, attribution/tracking parameters, format, quality and fit;
    change only the requested width. The original remains the authoritative src.
    """
    from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
    if not image or not image.get("hotlink") or not image.get("stock_provenance"):
        return []
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "images.unsplash.com":
        return []
    pixels = image.get("pixels") or {}
    width = pixels.get("width", 0)
    if type(width) is not int:
        return []
    widths = LEAD_WIDTHS if slot in ("lead", "hero", "section-feature") else THUMB_WIDTHS
    query = parse_qsl(parts.query, keep_blank_values=True)
    result = []
    for size in widths:
        if size < width:
            resized = [(key, str(size) if key == "w" else value) for key, value in query]
            if not any(key == "w" for key, _ in query):
                resized.append(("w", str(size)))
            result.append(urlunsplit(parts._replace(query=urlencode(resized))) + f" {size}w")
    if result and (slot in ("lead", "hero", "section-feature") or widths[-1] >= width):
        result.append(f"{url} {width}w")
    return result


class Renditions:
    """One render's bounded queue. No state/media writes and no network calls.

    The deployment atomically serves HTML and its complete manifest. A candidate
    is used only after its file is present in that bundle; until then src stays
    the original. Existing addresses survive subsequent ticks and are reused.
    """
    def __init__(self, output, write, base_token=None):
        self.output, self.write = output, write
        self.progress_path = output / "mvp-assets/responsive-progress.json"
        self.progress = {"base": base_token, "files": 0, "bytes": 0, "articles": []}
        if self.progress_path.parent.is_symlink() or self.progress_path.is_symlink():
            raise ValueError("Linked responsive progress file")
        if base_token is not None and self.progress_path.exists():
            saved = json.loads(bundle_io.read_text(self.progress_path))
            if not isinstance(saved, dict):
                raise ValueError("Invalid responsive progress record")
            if saved.get("base") == base_token:
                if (set(saved) != set(self.progress) or
                        type(saved.get("files")) is not int or not 0 <= saved["files"] <= MAX_NEW_FILES or
                        type(saved.get("bytes")) is not int or not 0 <= saved["bytes"] <= MAX_NEW_BYTES or
                        not isinstance(saved.get("articles"), list) or
                        len(saved["articles"]) > MAX_CHANGED_ARTICLES or
                        any(not isinstance(link, str) or not re.fullmatch(r"/uutiset/[a-z0-9-]+/", link)
                            for link in saved["articles"])):
                    raise ValueError("Invalid responsive progress budget")
                self.progress = saved
        self.budget = (_tick_budget if _tick_budget is not None else
                       {"files": 0, "bytes": 0, "articles": set()})
        self.files, self.bytes = 0, 0
        self.changed_articles = self.budget["articles"]
        self.retired_path = output / 'mvp-assets/responsive-retired.json'
        if self.retired_path.is_symlink():
            raise ValueError('Linked responsive retirement record')
        self.retired = json.loads(bundle_io.read_text(self.retired_path)) if self.retired_path.exists() else {}
        if not isinstance(self.retired, dict) or any(not FILENAME.fullmatch(name) or type(stamp) is not int
                                                   for name, stamp in self.retired.items()):
            raise ValueError('Invalid responsive retirement record')
        self.available = {}
        self.inventory_count = 0
        directory = output / DIRECTORY
        if directory.is_symlink() or directory.parent.is_symlink():
            raise ValueError("Unexpected linked responsive image directory")
        if directory.exists():
            for path in directory.iterdir():
                match = FILENAME.fullmatch(path.name)
                if path.is_symlink() or not path.is_file() or not match:
                    raise ValueError("Unexpected responsive image file")
                if hashlib.sha256(bundle_io.read_bytes(path)).hexdigest() != match[3]:
                    raise ValueError("Responsive bytes differ from content address")
                self.available.setdefault(match[1], {})[int(match[2])] = path
                self.inventory_count += 1

    def prepare(self, items):
        # New stories, then front page / first category slices (caller order),
        # then the archive. Thumbnails get the first pass, before larger heroes.
        unique = {}
        for item in items:
            unique.setdefault(item[2], item)
        ordered = list(unique.values())
        urgent = [item for index, item in enumerate(ordered)
                  if index == 0 or item[0].get("_responsive_new") or item[0].get("_responsive_feature") or item[0].get("status") == "approved"]
        urgent_shas = {item[5].get('sha256') for item in urgent if item[5]}
        # Extras with no current/previous/cached dependency can be reclaimed oldest
        # first. Referenced bytes survive the cache window; never delete originals.
        from . import hosting
        retained = hosting.capture_assets(self.output)
        now = int(time.time() // 86400) * 86400
        protected = set(retained['previous']) | {name for name, stamp in retained['last_seen'].items()
                                                if stamp >= now - hosting.RETENTION_SECONDS}
        from .editorial import timestamp
        ages = {item[5].get('sha256'): timestamp(item[0]['created_at']).timestamp()
                for item in ordered if item[5] and item[0].get('created_at')}
        extras = sorted((ages.get(sha, path.stat().st_mtime), sha, width, path)
                        for sha, sizes in self.available.items() if sha not in urgent_shas
                        for width, path in sizes.items()
                        if (width == 160 and 320 in sizes) or (width == 640 and 800 in sizes))
        needed = sum(sum(w not in self.available.get(item[5].get('sha256'), {})
                         for w in PICTURE_WIDTHS) for item in urgent if item[5])
        retirement_target = max(0, self.inventory_count + needed - max(0, MAX_RENDITION_FILES - 320))
        for _, sha, width, path in extras:
            if len(self.retired) >= retirement_target:
                break
            self.retired.setdefault(path.name, int(now // 86400) * 86400)
        # A newly featured old picture can reuse its existing larger resources.
        for sha in urgent_shas:
            for path in self.available.get(sha, {}).values():
                self.retired.pop(path.name, None)
        disposable = sorted((ages.get(sha, path.stat().st_mtime), sha, width, path)
                            for sha, sizes in self.available.items() if sha not in urgent_shas
                            for width, path in sizes.items() if ((width == 160 and 320 in sizes) or (width == 640 and 800 in sizes))
                            and path.relative_to(self.output).as_posix() not in protected)
        def room():
            while self.inventory_count >= MAX_RENDITION_FILES and disposable:
                _, sha, width, path = disposable.pop(0)
                path.unlink()
                del self.available[sha][width]
                self.retired.pop(path.name, None)
                self.inventory_count -= 1
            return self.inventory_count < MAX_RENDITION_FILES
        self.retired = {name: stamp for name, stamp in self.retired.items()
                        if (self.output / DIRECTORY / name).is_file()}
        if self.retired or self.retired_path.exists():
            self.write(self.retired_path, json.dumps(self.retired, sort_keys=True) + '\n')
        batches = [(PICTURE_WIDTHS, urgent), ((320,), ordered)]
        for widths, batch in batches:
            for job, draft, link, date, fixture, image, url in batch:
                if (not image or not image.get("local_path") or not image.get("sha256")
                        or not re.fullmatch(rf"/mvp-assets/{SHA}\.jpg", url or "")):
                    continue
                if image.get("generated") is True and not _eligible(image, url):
                    continue
                sha = image["sha256"]
                if url != f"/mvp-assets/{sha}.jpg":
                    raise ValueError("Unbound rendition original")
                have = self.available.setdefault(sha, {})
                missing = [w for w in widths if w not in have]
                if not missing:
                    continue
                if (self.budget["files"] >= MAX_NEW_FILES or self.budget["bytes"] >= MAX_NEW_BYTES or
                        self.progress["files"] >= MAX_NEW_FILES or self.progress["bytes"] >= MAX_NEW_BYTES or
                        (link not in self.changed_articles and
                         len(self.changed_articles) >= MAX_CHANGED_ARTICLES) or
                        (link not in self.progress["articles"] and
                         len(self.progress["articles"]) >= MAX_CHANGED_ARTICLES)):
                    continue
                raw = bundle_io.read_bytes(self.output / url[1:])
                if hashlib.sha256(raw).hexdigest() != sha:
                    raise ValueError("Responsive original differs from reviewed image")
                from .site import image_dimensions
                size = image_dimensions(image)
                if not size or max(size) > 4096:
                    continue
                for width, data in _renditions(raw, size, missing).items():
                    if (not room() or
                            self.budget["files"] >= MAX_NEW_FILES or self.budget["bytes"] + len(data) > MAX_NEW_BYTES or
                            self.progress["files"] >= MAX_NEW_FILES or self.progress["bytes"] + len(data) > MAX_NEW_BYTES):
                        break
                    path = self.output / DIRECTORY / f"{sha}-{width}-{hashlib.sha256(data).hexdigest()}.jpg"
                    # Reserve before writing so even an interrupted build cannot
                    # lose its allowance and accumulate another batch on retry.
                    self.progress["files"] += 1
                    self.progress["bytes"] += len(data)
                    if link not in self.progress["articles"]:
                        self.progress["articles"].append(link)
                    if self.progress["base"] is not None:
                        self.write(self.progress_path, json.dumps(self.progress, sort_keys=True) + "\n")
                    self.write(path, data)
                    have[width] = path
                    self.files += 1
                    self.inventory_count += 1
                    self.bytes += len(data)
                    self.budget["files"] += 1
                    self.budget["bytes"] += len(data)
                    self.changed_articles.add(link)

    def candidates(self, image, url, slot):
        hotlink = hotlink_candidates(image, url, slot)
        if hotlink:
            return hotlink
        if not image:
            return []
        from .site import image_dimensions
        size = image_dimensions(image)
        if not size or max(size) > 4096:
            # Some legacy stock originals exceed the rendition contract's
            # dimension bound. Preserve their original fallback and approval.
            return []
        widths = LEAD_WIDTHS if slot in ("lead", "hero", "section-feature") else THUMB_WIDTHS
        have = self.available.get(image.get("sha256"), {})
        have = {width: path for width, path in have.items() if path.name not in self.retired}
        parts = [f"/{have[w].relative_to(self.output).as_posix()} {w}w" for w in widths if w in have]
        if parts:
            from .site import image_dimensions
            if slot in ("lead", "hero", "section-feature") or max(w for w in widths if w in have) < max(widths):
                parts.append(f"{url} {image_dimensions(image)[0]}w")
        return parts


def verify_attributes(attrs, image=None, files=None):
    """Validate the allowed transform URLs, retaining the exact reviewed src."""
    from urllib.parse import urlsplit
    src = attrs.get("src", "")
    slot = ("hero" if attrs.get("data-image-fallback") == "hero" else
            "lead" if attrs.get("data-image-fallback") == "lead" else None)
    sizes = attrs.get("sizes")
    if slot is None:
        slot = next((name for name, value in SIZES.items() if value == sizes), None)
    if slot is None or sizes != SIZES[slot]:
        raise ValueError("Invalid responsive image sizes")
    if image and image.get("hotlink"):
        expected = hotlink_candidates(image, src, slot)
        if attrs.get("srcset") != ", ".join(expected) or not expected:
            raise ValueError("Unverified responsive hotlink")
        return
    match = re.fullmatch(rf"/mvp-assets/({SHA})\.jpg", src)
    if not match:
        raise ValueError("Unbound responsive original")
    width, height = int(attrs.get("width") or 0), int(attrs.get("height") or 0)
    if not 0 < width <= 4096 or not 0 < height <= 4096:
        raise ValueError("Missing responsive dimensions")
    if slot == "lead" and attrs.get("style") != f"aspect-ratio:{width}/{height}":
        raise ValueError("Changed responsive lead proportions")
    if files is not None and files.get(src[1:]) != match[1]:
        raise ValueError("Missing responsive original")
    allowed = LEAD_WIDTHS if slot in ("lead", "hero", "section-feature") else THUMB_WIDTHS
    parts = attrs.get("srcset", "").split(", ")
    if parts[-1:] == [f"{src} {width}w"]:
        parts.pop()
    if not parts:
        raise ValueError("Missing responsive candidates")
    previous = 0
    for part in parts:
        url, _, descriptor = part.partition(" ")
        found = FILENAME.fullmatch(url.removeprefix(f"/{DIRECTORY}/"))
        if (not found or url != f"/{DIRECTORY}/{found[0]}" or found[1] != match[1]
                or int(found[2]) not in allowed or descriptor != found[2] + "w"
                or not previous < int(found[2]) < width
                or (files is not None and files.get(url[1:]) != found[3])):
            raise ValueError("Unverified responsive candidate")
        previous = int(found[2])


def canonical_article(markup, image, files=None):
    """Check alternatives before the established exact-content/rights gate."""
    if not re.search(r"\bsrcset\b|<(?:picture|source)\b", markup, re.I):
        return markup
    from .release_contract import _amendment_fragment, _amendment_nodes
    nodes = list(_amendment_nodes(_amendment_fragment(markup)))
    from .release_contract import check_related_thumbnails
    check_related_thumbnails(markup)
    related = {id(attrs) for node in nodes if node[0] == "li" and "related-story" in node[1].get("class", "").split()
               for tag, attrs, _ in _amendment_nodes(node) if tag == "img"}
    if any(tag in ("picture", "source") or "imagesrcset" in attrs for tag, attrs, _ in nodes):
        raise ValueError("Unexpected article alternative image")
    for tag, attrs, _ in nodes:
        if tag != "img" or "srcset" not in attrs:
            continue
        if id(attrs) in related:
            if attrs.get("data-image-fallback") != "thumbnail" or attrs.get("sizes") != SIZES["related-story__thumb"]:
                raise ValueError("Unexpected related responsive role")
            source = attrs.get("src", "")
            related_image = ({"hotlink": True, "stock_provenance": {"provider": "unsplash"},
                              "pixels": {"width": int(attrs.get("width") or 0)}}
                             if source.startswith("https://images.unsplash.com/") else None)
            verify_attributes(attrs, related_image, files)
            continue
        if attrs.get("data-image-fallback") != "hero":
            raise ValueError("Unexpected article responsive image")
        original = (image.get("url") if image and image.get("hotlink") else
                    f'/mvp-assets/{image.get("sha256")}.jpg' if image else None)
        if attrs.get("src") != original:
            raise ValueError("Responsive hero differs from reviewed original")
        verify_attributes(attrs, image, files)
    # Only checked img attributes are removed. Original src, alt, sizes and all
    # rights/content remain available to the existing strict article validator.
    return re.sub(r'<img\b[^>]*>', lambda m: re.sub(r' (?:srcset|sizes)="[^"]*"', "", m[0]), markup)


def keep_existing_candidates(markup, previous, retired=()):
    """Ordinary news must not rewrite older pages just to advance media backfill.

    Keep the old alternatives only when every other byte is identical. The
    normal article and bundle validators still check their original identities,
    transforms and files. A refresh can adopt the newly prepared alternatives.
    """
    def original(value):
        return re.sub(r'<img\b[^>]*>', lambda m: re.sub(r' (?:srcset|sizes)="[^"]*"', '', m[0]), value)
    if any(name in previous for name in retired):
        return markup
    return previous if previous and original(markup) == original(previous) else markup


def check_bundle(root, files, reviewed=None):
    """Bind every rendered alternative to a release file or the same CDN photo."""
    from .release_contract import _amendment_fragment, _amendment_nodes
    for name in files:
        if not name.endswith(".html"):
            continue
        markup = bundle_io.read_text(root / name)
        if not re.search(r"\bsrcset\b|<(?:picture|source)\b", markup, re.I):
            continue
        nodes = list(_amendment_nodes(_amendment_fragment(markup)))
        if any(tag in ("picture", "source") for tag, _, _ in nodes):
            raise ValueError("Unexpected alternative image markup")
        for card in (node for node in nodes if node[0] == "article" and "single-article" not in node[1].get("class", "")):
            children = list(_amendment_nodes(card))
            images = [attrs for tag, attrs, _ in children if tag == "img" and "srcset" in attrs]
            if not images:
                continue
            links = {attrs.get("href") for tag, attrs, _ in children if tag == "a"
                     and re.fullmatch(r"/uutiset/[a-z0-9-]+/", attrs.get("href", ""))}
            if len(images) != 1 or len(links) != 1:
                raise ValueError("Ambiguous responsive story or image")
            name = links.pop()[1:] + "index.html"
            if name not in files:
                raise ValueError("Missing responsive destination")
            from .release_contract import _ImageSources
            parser = _ImageSources()
            parser.feed(bundle_io.read_text(root / name))
            heroes = [item for item in parser.images if item["hero"]]
            attrs = images[0]
            slots = {name for tag, a, _ in children if tag == "div"
                     for name in a.get("class", "").split()
                     if name in ("portal-lead__image", "portal-teaser__thumb",
                                 "portal-row-card__thumb", "portal-feed-item__thumb")}
            if len(slots) != 1:
                raise ValueError("Invalid responsive story slot")
            slot = slots.pop()
            if "portal-section-feature" in card[1].get("class", "").split():
                slot = "section-feature"
            lead = slot == "portal-lead__image"
            if (attrs.get("data-image-fallback") != ("lead" if lead else "thumbnail") or
                    attrs.get("sizes") != SIZES["lead" if lead else slot]):
                raise ValueError("Changed responsive story role or sizes")
            if len(heroes) != 1 or any(heroes[0][key] != attrs.get(key) for key in ("src", "alt", "width", "height")):
                raise ValueError("Responsive image differs from destination hero")
            image = (reviewed or {}).get(name)
            if image and image.get("generated") and not _eligible(image, attrs["src"]):
                raise ValueError("Responsive image not eligible under reviewed draft")
        for tag, attrs, _ in nodes:
            if tag != "img" or "srcset" not in attrs:
                continue
            src = attrs.get("src", "")
            if src.startswith("https://images.unsplash.com/"):
                image = {"hotlink": True, "stock_provenance": {"provider": "unsplash"},
                         "pixels": {"width": int(attrs.get("width") or 0)}}
            else:
                image = None
            verify_attributes(attrs, image, files)
