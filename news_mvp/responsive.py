"""Small public home renditions of reviewed, site-generated illustrations only.

The article, social metadata, full-size fallback and historical image identity
all keep the same original. Only the renderer needs Pillow. The release checker
can verify both content addresses and the story link with the standard library.
"""
import hashlib
import html
import io
import re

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
    "portal-row-card__thumb": "(max-width: 430px) 86px, (max-width: 900px) 92px, 112px",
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
        return {}
    result = {}
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG",)) as original:
            if (original.size != size or original.mode != "RGB" or
                    original.getexif().get(274, 1) != 1 or original.info.get("icc_profile")):
                return {}
            original.load()
            for width in widths:
                if width >= original.width:
                    continue
                height = round(original.height * width / original.width)
                encoded = io.BytesIO()
                with original.resize((width, height), Resampling.LANCZOS) as scaled:
                    scaled.save(encoded, format="JPEG", quality=84, optimize=True)
                if encoded.tell() < len(raw):
                    result[width] = encoded.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        # Never substitute a different image if an old file cannot be resized.
        return {}
    return result


def home_candidates(items, output_dir, write):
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
        raw = (output_dir / url.lstrip("/")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Responsive original differs from reviewed image")
        pixels = image["pixels"]
        widths = LEAD_WIDTHS if position == 0 else THUMB_WIDTHS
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
        if position == 0 or max(parts) < max(widths):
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
