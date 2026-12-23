"""Escaped static HTML from reviewed SQLite records. Private preview only."""
from news_mvp import bundle_io
import html
import hashlib
import json
import re
from copy import deepcopy
from datetime import date as CalendarDate, timezone, timedelta
from difflib import SequenceMatcher
from email.utils import format_datetime
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import consequence, continuations, editions, frontpage, index_policy, indexing, seo, services, slugs
from . import holiday_reference, junavahti, kunnallisvero, llms_exports, oma_kunta, seuraa, tanaan, utility_guides
from . import listing_alerts, responsive, story_recommendations, text_only

from .editorial import ROOT, digest, timestamp, validate_draft, validate_review


SITE_NAME = "Uutistenlukija"
SITE_URL = "https://uutistenlukija.fi/"
HOME_DESCRIPTION = "Uutiset, niiden tausta ja alkuperäiset lähteet samassa paikassa."
GENERATED_IMAGE_FALLBACK = (1536, 1024)
# Hard cap on stories per listing. Page 1 promotes one lead, and
# that lead counts as one of the 30; later pages need no promoted lead.
PAGE_SIZE = 30
# The imported portal theme has room for a denser headline column than the old four-row slice.
# Lower topic cards are separately capped by the fixed taxonomy below.
HOMEPAGE_CENTER_ROWS = 4
HOMEPAGE_TOPIC_LIMIT = 7
HELSINKI = ZoneInfo("Europe/Helsinki")
ABOUT_PATH = "/tietoja/"
CORRECTIONS_PATH = "/korjaukset/"
PRIVACY_PATH = "/tietosuoja/"
EARNINGS_METHOD_PATH = "/talous/menetelma/"
# These are the established populated desks. Empty routes remain available in the
# grouped full directory and are promoted here only after an explicit content review.
PRIMARY_CATEGORY_SLUGS = ("kotimaa", "ulkomaat", "talous", "kulttuuri", "tiede")
# Exact licence URLs whose short name is CC BY 4.0; trailing slashes are normalised.
CC_BY_40_URLS = frozenset({
    "https://creativecommons.org/licenses/by/4.0",
    "https://creativecommons.org/licenses/by/4.0/deed.fi",
})
# Visually audited 2026-09-24: a South African waste truck does not illustrate
# the Nordic municipal-governance meeting. Retain the source record for audit.
EXCLUDED_IMAGES = {'e30285f7354046d1034767b63a4ef9089678b245442ac406c133694a311c4958'}
IMAGE_ALT_CORRECTIONS = {
    '264c57353d9b25dc92b699b12ef724269a820b833bb5b8778d85e8ae5d2e7aec': 'Arkistokuva: matkustajakoneen siipi pilvien yllä.',
    'c4411f82b0001b9f6099f01b680fa02e29becf51c18a88a785ce489ec5111e0e': 'Arkistokuva: tuulivoimaloita ilta-auringossa.',
}
_PROGRAMME_LINK_ARTICLE = "/uutiset/kuopion-vanhustenviikko-tuo-kulttuuria-kohtaamisia-5cd5fcd61b42/"
_PROGRAMME_LINK_SOURCE = (
    "https://www.kuopio.fi/2026/10/05/"
    "kuopion-vanhustenviikolla-kohtaamisia-kulttuuria-ja-yhteisia-elamyksia/"
)
_PROGRAMME_LINK_LABEL = "www.kuopio.fi/vanhustenviikko2026"
_PROGRAMME_LINK_DESTINATION = "https://www.kuopio.fi/vanhustenviikko2026"
_PROGRAMME_LINK_PARAGRAPH = (
    "Vanhustyön keskusliiton avoimia verkkoluentoja voi kaupungin mukaan seurata myös "
    "yhteisissä etäkatsomoissa: maanantaina Nilsiässä, keskiviikkona Juankoskella ja "
    "perjantaina Maaningalla. Katsomoissa on lisäksi kevyttä tuolijumppaa. Koko "
    "tapahtumaohjelma on osoitteessa www.kuopio.fi/vanhustenviikko2026."
)


def display_image(image):
    if not image or image.get('sha256') in EXCLUDED_IMAGES:
        return None
    alt = IMAGE_ALT_CORRECTIONS.get(image.get('sha256'))
    return {**image, 'alt': alt} if alt else image


def short_license_label(license_url):
    """Standard short name for a licence URL, or "" when the URL is not that licence.

    This never invents terms: the stored licence text stays the label unless the
    record points at the exact known CC BY 4.0 document.
    """
    normalized = str(license_url or "").strip().rstrip("/")
    return "CC BY 4.0" if normalized in CC_BY_40_URLS else ""


def esc(value):
    return html.escape(str(value), quote=True)


_FINNISH_VOWELS = frozenset("aeiouyåäö")
_FINNISH_DIPHTHONGS = frozenset((
    "ai", "ei", "oi", "ui", "yi", "äi", "öi",
    "au", "eu", "iu", "ou", "ey", "äy", "öy",
    "ie", "uo", "yö",
))
_HEADLINE_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
# Loan stems whose opening consonants stay together inside a compound:
# tulovero|prosentti, never tulovep-rosentti.
_LOAN_ONSET = re.compile(r"(?:prosent|prosess|projekt|president|professor|strateg|struktuur|"
                         r"kriis|kriter|kredit|klinik|trakt|traum|plan|grafi)")


def _finnish_syllable_breaks(word):
    """Return conservative syllable boundaries for one Finnish headline word.

    Chrome for Linux has no Finnish hyphenation dictionary.  The normal Finnish
    V-CV rule gives us deterministic break opportunities without altering the
    reviewed title: in a consonant run between vowels, the last consonant starts
    the next syllable.  Adjacent vowels split only when they are neither a long
    vowel nor a Finnish diphthong.
    """
    lowered = word.casefold()
    breaks = set()
    index = 1
    while index < len(word):
        previous, current = lowered[index - 1], lowered[index]
        if previous in _FINNISH_VOWELS and current in _FINNISH_VOWELS:
            if previous != current and previous + current not in _FINNISH_DIPHTHONGS:
                breaks.add(index)
            index += 1
            continue
        if previous in _FINNISH_VOWELS and current not in _FINNISH_VOWELS:
            end = index
            while end < len(word) and lowered[end] not in _FINNISH_VOWELS:
                end += 1
            if end < len(word):
                breaks.add(end - 1)
            index = max(index + 1, end)
            continue
        index += 1
    for stem in _LOAN_ONSET.finditer(lowered):
        if stem.start() < 2:
            continue
        first_vowel = next(i for i in range(stem.start(), stem.end()) if lowered[i] in _FINNISH_VOWELS)
        breaks.difference_update(range(stem.start(), first_vowel + 1))
        breaks.add(stem.start())
    return breaks


def headline_html(value):
    """Escape a visible headline and add soft-hyphen entities to long words only.

    Callers use this solely in visible headings. The stored title, metadata,
    feeds, URLs and accessible labels continue to use the original clean string.
    """
    title = str(value)
    parts = []
    cursor = 0
    for match in _HEADLINE_WORD.finditer(title):
        parts.append(esc(title[cursor:match.start()]))
        word = match.group(0)
        if len(word) < 16:
            parts.append(esc(word))
        else:
            boundaries = _finnish_syllable_breaks(word)
            parts.append("".join(
                ("&shy;" if index in boundaries else "") + esc(letter)
                for index, letter in enumerate(word)
            ))
        cursor = match.end()
    parts.append(esc(title[cursor:]))
    return "".join(parts)


def _paragraph_text_html(article_route, paragraph, sources):
    """Escape prose, adding only explicitly reviewed, article-bound programme links."""
    text = paragraph["text"]
    plain = esc(text)
    reviewed_links = (
        (_PROGRAMME_LINK_ARTICLE, _PROGRAMME_LINK_PARAGRAPH,
         _PROGRAMME_LINK_SOURCE, _PROGRAMME_LINK_LABEL, _PROGRAMME_LINK_DESTINATION),
        ('/uutiset/vantaan-syyslomassa-taidepajoja-kartanon-kekri-f1f023667c0f/',
         'Kaupunki ohjaa tarkistamaan syysloman koko ohjelman ja tapahtumien yksityiskohdat osoitteesta tapahtumat.vantaa.fi/syysloma. Kirjastojen tapahtumien tarkemmat tiedot löytyvät niiden omilta Helmet-sivuilta.',
         'https://www.vantaa.fi/fi/ajankohtaista/uutinen/syyslomalla-vantaalla-taiteillaan-temppuillaan-ja-nautitaan-kulttuurista',
         'tapahtumat.vantaa.fi/syysloma', 'https://tapahtumat.vantaa.fi/syysloma'),
        ('/uutiset/helsingin-rokotukset-alkoivat-75-vuotta-tayttaneille-a733ecffde70/', 'Alle 65-vuotiaiden ajanvaraus avautuu 7. lokakuuta, ja heidän rokotuksensa alkavat terveysasemilla 19. lokakuuta. Kaupunki ohjeistaa tarkistamaan ennen ajan varaamista, kuuluuko rokotusten kohderyhmään. Kohderyhmät ja ajanvarausohjeet löytyvät osoitteesta hel.fi/rokotukset.', 'https://www.hel.fi/fi/uutiset/75-vuotta-tayttaneiden-influenssa-ja-koronarokotukset-alkavat', 'hel.fi/rokotukset', 'https://www.hel.fi/fi/sosiaali-ja-terveyspalvelut/terveydenhoito/terveysasemat/rokotukset'),
    )
    for route, reviewed_text, source_url, label, destination in reviewed_links:
        if article_route != route or text != reviewed_text:
            continue
        if not any(source["id"] in paragraph["source_ids"] and source["url"] == source_url
                   for source in sources):
            continue
        if text.count(label) != 1:
            continue
        before, after = text.split(label)
        return (esc(before)
                + f'<a href="{esc(destination)}">{esc(label)}</a>'
                + esc(after))
    # Weekly economy packets cite Uutistenlukija's own results coverage.  Turn
    # only an exact, cited internal source URL into a link; arbitrary model-
    # supplied URLs remain escaped plain text.
    internal = [source["url"] for source in sources
                if source.get("id") in paragraph.get("source_ids", []) and
                source.get("publisher") == "Uutistenlukija" and
                str(source.get("url", "")).startswith("https://uutistenlukija.fi/uutiset/") and
                str(source["url"]) in text]
    if len(internal) == 1 and text.count(internal[0]) == 1:
        before, after = text.split(internal[0])
        return (esc(before) + f'<a href="{esc(internal[0])}">{esc(internal[0])}</a>' +
                esc(after))
    return plain


def semantic_datetime(value):
    """Return one UTC machine value and one Europe/Helsinki reader value.

    Stored timestamps stay authoritative. The UTC value belongs in ``datetime``;
    only the visible rendering is localized, including daylight-saving transitions.
    """
    utc = timestamp(value).astimezone(timezone.utc)
    local = utc.astimezone(HELSINKI)
    machine = utc.isoformat(timespec="seconds").replace("+00:00", "Z")
    visible = f"{local.day}.{local.month}.{local.year} klo {local.hour:02d}.{local.minute:02d}"
    return machine, visible


def time_html(value, css_class=""):
    machine, visible = semantic_datetime(value)
    class_attr = f' class="{esc(css_class)}"' if css_class else ""
    return f'<time{class_attr} datetime="{esc(machine)}">{esc(visible)}</time>'


def front_time_html(value, css_class=""):
    """Compact, consistent timestamp for the space-constrained homepage cards."""
    machine, visible = semantic_datetime(value)
    date, clock = visible.split(" klo ", 1)
    day, month, _year = date.split(".")
    class_attr = f' class="{esc(css_class)}"' if css_class else ""
    return f'<time{class_attr} datetime="{esc(machine)}">{day}.{month}. klo {clock}</time>'


def story_title_key(draft):
    """Conservative normalized key used only to compare already reviewed records."""
    title = str((draft or {}).get("title") or "").casefold()
    return " ".join(re.findall(r"[0-9a-zåäö]+", title))


def _primary_source(packet):
    sources = packet.get("sources") if isinstance(packet, dict) else None
    return sources[0] if isinstance(sources, list) and sources else {}


def same_story_record(left_packet, left_draft, right_packet, right_draft):
    """Recognize the audited duplicate without merging ordinary same-topic news.

    Production admission already makes exact source URLs unique. The confirmed pair
    has the same normalized title, publisher and source time, plus near-identical but
    not equal URL paths (a one-character spelling variation). Synthetic pagination
    fixtures intentionally reuse one exact URL, so equal URLs are not collapsed here.
    """
    if not story_title_key(left_draft) or story_title_key(left_draft) != story_title_key(right_draft):
        return False
    left, right = _primary_source(left_packet), _primary_source(right_packet)
    left_url, right_url = str(left.get("url") or ""), str(right.get("url") or "")
    if not left_url or not right_url or left_url == right_url:
        return False
    if (str(left.get("publisher") or "").casefold() != str(right.get("publisher") or "").casefold()
            or str(left.get("published_at") or "") != str(right.get("published_at") or "")):
        return False
    left_path = urlsplit(left_url).path.rstrip("/").casefold()
    right_path = urlsplit(right_url).path.rstrip("/").casefold()
    return bool(left_path and right_path and SequenceMatcher(None, left_path, right_path).ratio() >= 0.96)


def duplicate_story_ids(articles):
    """Later IDs in conservative duplicate groups; records/pages remain untouched."""
    kept = []
    duplicates = set()
    for job, packet, draft, review in articles:
        if any(same_story_record(packet, draft, old_packet, old_draft)
               for _old_job, old_packet, old_draft, _old_review in kept):
            duplicates.add(job["id"])
        else:
            kept.append((job, packet, draft, review))
    return duplicates


"""Individually reviewed directed-edge removals, retained in the new selector."""
# Review of complete articles: scooter use does not continue in floodworks or
# diplomacy. Municipal appeal rights do not continue in education/archipelago law.
# The sports-partnership origin also has three independently reviewed non-sports
# selections. The publication-anchored selector excludes these destinations before
# choosing its new list. Retain the final filter as a defensive check too.
_REVIEWED_RELATED_EXCLUSIONS = frozenset({
    ('81f29c83f79538d5fd9b01f974a798f551b47e58a0dff7cbce29db5efbb8bc7c', 'c8d9df28ef8ce7fe87450dd4498c914257cb037e3bc627f0e9cbad83925278bd'),
    ('81f29c83f79538d5fd9b01f974a798f551b47e58a0dff7cbce29db5efbb8bc7c', '61f60677da98a8254ef83ba6702da6b22a68af50845c8a32a1d95fce0e852a30'),
    ('81f29c83f79538d5fd9b01f974a798f551b47e58a0dff7cbce29db5efbb8bc7c', 'c1124443e5729a96eed55f2422fec75a1aeaf45a6040452b8a2103551b937c30'),
    ('fe92f910b26aac13d8b676d93310d1f190e2382d7084b1dd2f7afeaa6e319148', 'b2545a6894798b253700c72456987a124b4060a0820afeda4eec13e48028fd9d'),
    ('fe92f910b26aac13d8b676d93310d1f190e2382d7084b1dd2f7afeaa6e319148', '2a902aa7df9e34ae63e77bb635eadbc1dd101069705453301a65c5650c023598'),
    ('ecf85fae35c2030e53ecf87a2489e7876027137199936bebe0c85989dce60440', 'f9615094ff1726f6b3f50457d7dbc12c15dd70b8d6982689b5c08a756fef9517'),
    ('ecf85fae35c2030e53ecf87a2489e7876027137199936bebe0c85989dce60440', '45d3e3c1610bb940a2ba807ea2824966867423a0821f5e1ef237c5d992abc56a'),
    ('ecf85fae35c2030e53ecf87a2489e7876027137199936bebe0c85989dce60440', 'ccde11681bc6ee07fc9d97ebb6d6c5747a3d3adb2ca13105cfeec63613733648'),
})

# SHA-256 of title, summary and every paragraph joined by a literal newline.
# These pins bind the round-1 exclusions to the exact complete texts reviewed by
# Hermes; a changed stored text must be reviewed again rather than inheriting them.
_ROUND1_RELATED_TEXT_SHA256 = {
    'ecf85fae35c2030e53ecf87a2489e7876027137199936bebe0c85989dce60440': '15847e11aba83ea49e8c361bafb401f1b72eb563d7dba89ba370cee15d463f33',
    'f9615094ff1726f6b3f50457d7dbc12c15dd70b8d6982689b5c08a756fef9517': 'c53b05480f1a4b99a81133f6848e42611d0eaa8fca0e5fd6a5de780135768012',
    '45d3e3c1610bb940a2ba807ea2824966867423a0821f5e1ef237c5d992abc56a': '53e006443dc404c4544b4934c03d1604e0465918cc2b0dfe37baf643033157b9',
    'ccde11681bc6ee07fc9d97ebb6d6c5747a3d3adb2ca13105cfeec63613733648': '6820a5d4a9744cde5d8f49a1edc2b526c0b32e562c777c44b7cde476b1c8a0eb',
}


def _reviewed_text_sha256(draft):
    values = [draft.get('title', ''), draft.get('summary', '')]
    values.extend(paragraph.get('text', '') for paragraph in draft.get('paragraphs', []))
    return hashlib.sha256('\n'.join(values).encode()).hexdigest()


def validate_round1_related_text_pins(articles):
    """Fail closed if any present round-1 reviewed article text has changed."""
    for job, _packet, draft, _review in articles:
        expected = _ROUND1_RELATED_TEXT_SHA256.get(job['id'])
        if expected and _reviewed_text_sha256(draft) != expected:
            raise ValueError(f"Round-1 related text pin changed: {job['id']}")


def reviewed_related_picks(job, picks):
    """Remove only reviewed directed edges, retaining order and never refilling."""
    return [(candidate_job, candidate_draft)
            for candidate_job, candidate_draft in picks
            if (job['id'], candidate_job['id']) not in _REVIEWED_RELATED_EXCLUSIONS]


def related_story_score(packet, draft, candidate_packet, candidate_draft):
    """Expose the same eligibility rule used for the precomputed render tags."""
    return continuations.score(continuations.subject(packet, draft),
                               continuations.subject(candidate_packet, candidate_draft))


def paginated_listing_path(base_path, page_number):
    """Stable first page plus /sivu/N/ descendants for one real archive."""
    if (not isinstance(base_path, str) or not base_path.startswith("/")
            or not base_path.endswith("/") or "//" in base_path):
        raise ValueError("Invalid listing base path")
    if isinstance(page_number, bool) or not isinstance(page_number, int) or page_number < 1:
        raise ValueError("Invalid listing page number")
    if base_path == "/":
        return listing_page_path(page_number)
    return base_path if page_number == 1 else f"{base_path}sivu/{page_number}/"


def _positive_int(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def image_dimensions(image):
    """Intrinsic (width, height) for an <img>, or None when the record has none.

    Generated illustrations predate recorded pixel metadata in legacy records, so
    they fall back to the generator's known output size. Source photographs without
    recorded dimensions must not claim a size they never had.
    """
    pixels = image.get("pixels")
    if isinstance(pixels, dict):
        width, height = _positive_int(pixels.get("width")), _positive_int(pixels.get("height"))
        if width and height:
            return width, height
    width, height = _positive_int(image.get("width")), _positive_int(image.get("height"))
    if width and height:
        return width, height
    if image.get("generated") is True:
        return GENERATED_IMAGE_FALLBACK
    return None


def rendered_image_dimensions(image, image_url, output_dir):
    """Fill legacy HTML dimensions from the verified local JPEG, never the record."""
    if (image_dimensions(image) or not re.fullmatch(r"/(?:mvp-assets|assets)/[0-9a-f]{64}\.jpg", image_url or "")):
        return image
    try:
        from PIL import Image
    except ImportError:
        return image
    try:
        with Image.open(Path(output_dir) / image_url.lstrip("/"), formats=("JPEG",)) as original:
            width, height = original.size
            if 0 < width <= 4096 and 0 < height <= 4096:
                return {**image, "width": width, "height": height}
    except (OSError, ValueError, Image.DecompressionBombError):
        pass
    return image


def image_credit_html(image):
    """Escaped reader-facing credit, with reviewed stock links where applicable."""
    if image.get('kind') == 'statfi-data-chart-v1':
        return (f'Lähde: <a href="{esc(image["source_url"])}">Tilastokeskus</a>'
                ' · Kuvio: Uutistenlukija')
    if image.get("stock_provenance"):
        provenance = image["stock_provenance"]
        photographer = esc(provenance["photographer"])
        photo_url = esc(provenance["photo_url"])
        provider = provenance["provider"]
        if provider == 'statfi':
            return f'Lähde: <a href="{photo_url}">Tilastokeskus</a>'
        if provider == 'helsinki':
            return (f'Kuva: <a href="{photo_url}">Helsingin kaupunki</a> / '
                    f'<a href="{esc(provenance["photographer_url"])}">{photographer}</a>')
        if provider == "unsplash":
            return (f'Photo by <a href="{esc(provenance["photographer_url"])}">{photographer}</a> '
                    f'on <a href="{photo_url}">Unsplash</a>')
        provider_label = {
            "pexels": "Pexels",
            "wikimedia": "Wikimedia Commons",
            "google": "Google Custom Search",
        }.get(provider, provider.title())
        return (f'Photo by <a href="{esc(provenance["photographer_url"])}">{photographer}</a> '
                f'on <a href="{photo_url}">{provider_label}</a>')
    return esc(image.get("credit", ""))


def image_size_attributes(image):
    """`width`/`height` (when known) and `decoding` attributes for an <img>."""
    dimensions = image_dimensions(image)
    size = f' width="{dimensions[0]}" height="{dimensions[1]}"' if dimensions else ""
    return size + ' decoding="async"'


def homepage_image_figure(image, image_url, lazy, candidates=(), story_url=None):
    """Keep the original asset as fallback and reserve its exact display ratio."""
    loading = ' loading="lazy"' if lazy else ' fetchpriority="high"'
    alternatives = responsive.attributes(candidates, "lead", image_dimensions(image))
    opening = (f'<a class="article-image-link" href="{esc(story_url)}" aria-label="Lue juttu">' if story_url else '')
    closing = '</a>' if story_url else ''
    return (f'<div class="portal-lead__image">{opening}'
            f'<img src="{esc(image_url)}" alt="{esc(image["alt"])}" '
            f'{image_size_attributes(image)}{loading}{alternatives} data-image-fallback="lead" '
            f'referrerpolicy="no-referrer">{closing}</div>')


def listing_image_slot(image, image_url, slot, story_url, story_title, lazy=True, candidates=(), responsive_slot=None):
    """Link a reviewed thumbnail to its story; rights remain in the article."""
    loading = ' loading="lazy"' if lazy else ""
    alternatives = responsive.attributes(candidates, responsive_slot or slot, image_dimensions(image))
    chart_class = ' data-chart-thumb' if image.get('kind') == 'statfi-data-chart-v1' else ''
    return (f'<div class="{slot}{chart_class}">'
            f'<a class="portal-thumb__story" href="{esc(story_url)}" '
            f'aria-label="Lue juttu: {esc(story_title)}">'
            f'<img src="{esc(image_url)}" alt="{esc(image["alt"])}" '
            f'{image_size_attributes(image)}{loading}{alternatives} data-image-fallback="thumbnail" '
            f'referrerpolicy="no-referrer"></a></div>')


def jsonld_script(payload):
    """JSON-LD script tag; `<` is escaped so record text cannot close the tag."""
    data = json.dumps(payload, ensure_ascii=False)
    for char, replacement in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        data = data.replace(char, replacement)
    return f'<script type="application/ld+json">{data}</script>'


def website_jsonld():
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": SITE_NAME,
        "url": SITE_URL,
        "description": HOME_DESCRIPTION,
        "inLanguage": "fi",
    }


def news_media_organization_jsonld():
    """Site-level publisher identity, sharing the article publisher fields."""
    return {
        "@context": "https://schema.org",
        **seo.news_media_organization(),
    }


def listing_page_path(page_number):
    """Public path of one listing page: page 1 is the homepage, page N is /sivu/N/."""
    return "/" if page_number == 1 else f"/sivu/{page_number}/"


def pagination_nav(page_number, page_count, base_path="/"):
    """Walk toward older batches; closed pages always offer the newest root.

    A closed batch never links to a not-yet-created newer batch. Its markup stays
    identical even when the next publication opens a new archive batch.
    """
    if page_count <= 1:
        return ""
    links = []
    if page_number > 1:
        previous = paginated_listing_path(base_path, 1)
        links.append(f'<a class="page-prev" rel="prev" href="{esc(previous)}" '
                     'aria-label="Uusimmat uutiset">'
                     '<span aria-hidden="true">←</span> Uusimmat uutiset</a>')
    # The oldest batch has a stable exit independent of the global page count.
    links.append(f'<a class="page-last" href="{esc(base_path)}viimeinen/">Vanhimmat</a>')
    # Batches are numbered from the oldest end, so numbers beside the unnumbered
    # newest page ("1, 31, 30") would only confuse; closed pages keep theirs.
    numbers = () if page_number == 1 else range(page_number, max(2, page_number - 2) - 1, -1)
    for number in numbers:
        if number == page_number:
            links.append(f'<span class="page-current" aria-current="page" aria-label="Sivu {number}">{number}</span>')
        else:
            links.append(f'<a class="page-number" aria-label="Sivu {number}" href="{esc(paginated_listing_path(base_path, number))}">{number}</a>')
    if page_number != 2:
        older = page_count if page_number == 1 else page_number - 1
        following = paginated_listing_path(base_path, older)
        links.append(f'<a class="page-next" rel="next" href="{esc(following)}" '
                     f'aria-label="Vanhemmat uutiset: sivu {older}">'
                     f'Vanhemmat uutiset <span aria-hidden="true">→</span></a>')
    return f'<nav class="pager" aria-label="Sivujen selaus">{"".join(links)}</nav>'


def archive_pages(items):
    """Keep closed 30-story batches at stable URLs when a newer story arrives.

    The unnumbered first page holds the open newest batch (1–30 rows). Numbered
    batches are assigned from the oldest end, with newer batches getting a new
    number. The pager walks first → newest closed batch → ... → oldest batch;
    its first/last aliases and neighboring links never embed a global total.
    """
    closed = max(0, (len(items) - 1) // PAGE_SIZE)
    head = len(items) - closed * PAGE_SIZE
    return [items[:head]] + [items[len(items) - index * PAGE_SIZE:len(items) - (index - 1) * PAGE_SIZE]
                            for index in range(1, closed + 1)]


def home_item_list_jsonld(articles, start_position=1):
    """ItemList naming exactly the stories on one listing page, in rendered order.

    Callers pass one page's slice of listing items, never the whole archive, so
    positions stay honest for that page. `start_position` continues the count across
    pages (page 2 starts at 31), so no position claims a rank the story does not hold
    in the listing. Each item is (job, draft, link, ...); the link is the same URL the
    page itself rendered.
    """
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "url": SITE_URL.rstrip("/") + item[2],
                "name": item[1]["title"],
            }
            for position, item in enumerate(articles, start_position)
        ],
    }


def homepage_head_meta(articles, path="/", page_title="Uusimmat uutiset", start_position=1,
                       description=HOME_DESCRIPTION):
    """Description/OG/Twitter/JSON-LD block for one public listing page.

    `path` is that page's own URL and `articles` is exactly the slice rendered on it,
    so the OG URL and the ItemList describe this page rather than the whole archive.
    The WebSite JSON-LD stays site-level and keeps naming the site root.
    """
    title = f"{page_title} · {SITE_NAME}"
    url = SITE_URL.rstrip("/") + path
    lead_image = articles[0][6] if articles and len(articles[0]) > 6 else None
    if articles and not lead_image and isinstance(articles[0][0], dict):
        primary_packet = articles[0][0].get('packet')
        if isinstance(primary_packet, str):
            primary_packet = json.loads(primary_packet)
        if isinstance(primary_packet, dict) and text_only.forced(primary_packet):
            lead_image = seo.DEFAULT_PREVIEW_IMAGE
    image_meta = ""
    if lead_image:
        absolute_image = (lead_image if str(lead_image).startswith("http")
                          else SITE_URL.rstrip("/") + str(lead_image))
        image_meta = (f'<meta property="og:image" content="{esc(absolute_image)}">'
                      f'<meta name="twitter:image" content="{esc(absolute_image)}">')
    twitter_card = "summary_large_image" if lead_image else "summary"
    metas = (
        f'<meta name="description" content="{esc(description)}">'
        f'<meta property="og:site_name" content="{esc(SITE_NAME)}">'
        f'<meta property="og:type" content="website">'
        f'<meta property="og:title" content="{esc(title)}">'
        f'<meta property="og:url" content="{esc(url)}">'
        f'<meta property="og:description" content="{esc(description)}">'
        f'<meta name="twitter:card" content="{twitter_card}">'
        f'<meta name="twitter:title" content="{esc(title)}">'
        f'<meta name="twitter:description" content="{esc(description)}">'
    ) + image_meta
    organization = jsonld_script(news_media_organization_jsonld()) if path == "/" else ""
    listing = home_item_list_jsonld(articles, start_position)
    if path == OPPAAT_PATH:
        listing["numberOfItems"] = len(articles)
    return metas + jsonld_script(website_jsonld()) + organization + jsonld_script(listing)


def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    if isinstance(value, bytes):
        temporary.write_bytes(value)
    else:
        temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def write_page(path, markup, preserve_candidates=False, retired=()):
    path = Path(path)
    if preserve_candidates and path.is_file() and not path.is_symlink():
        markup = responsive.keep_existing_candidates(markup, bundle_io.read_text(path), retired)
    atomic_write(path, markup)


def prune_stale_listing_pages(output_dir, page_count):
    """Delete generated /sivu/N/index.html pages this render did not produce.

    Page 1 is the homepage and later pages run 2..page_count, so any other numeric
    archive directory is a leftover from a longer earlier render (or from a renderer
    that also wrote a /sivu/1/ duplicate) and must not survive. Only exact numeric
    names are touched, and only real directories inside `output_dir`: a symlinked
    `sivu` root or numeric child is skipped before it is traversed, so a link can
    never take the prune outside the output tree. A numeric regular file is skipped
    entirely, and only a directory our own removal left empty is cleaned up.
    """
    prune_stale_paginated_children(Path(output_dir) / "sivu", page_count)


def prune_stale_paginated_children(sivu_dir, page_count):
    """Remove only stale generated numeric child pages under one archive root."""
    sivu_dir = Path(sivu_dir)
    if sivu_dir.is_symlink() or not sivu_dir.is_dir():
        return
    for child in sivu_dir.iterdir():
        if not re.fullmatch(r"[1-9][0-9]*", child.name):
            continue
        if 2 <= int(child.name) <= page_count:
            continue
        # Skip links and plain files: following a numeric symlink would delete a
        # generated-looking page outside the output tree, and rmdir on a regular
        # file is not something a stale-page cleanup should attempt at all.
        if child.is_symlink() or not child.is_dir():
            continue
        page_file = child / "index.html"
        if page_file.is_file() and not page_file.is_symlink():
            page_file.unlink()
        try:
            child.rmdir()
        except OSError:
            # Keep any directory that still holds something we did not generate.
            pass


def reading_time_minutes(draft):
    """Whole minutes to read a draft, from its own paragraph text (min 1)."""
    words = sum(len(str(paragraph.get("text") or "").split())
                for paragraph in draft.get("paragraphs") or [])
    return max(1, (words + 199) // 200)


def category_slug(category):
    """CSS-safe category modifier for theme markup (Finnish letters kept)."""
    slug = "".join(char if char.isalnum() else "-" for char in str(category or "").strip().lower())
    slug = "-".join(part for part in slug.split("-") if part)
    return slug or "muu"


# Fixed reader-facing category routes. The stored taxonomy (editorial.CATEGORIES)
# still calls the world desk "Maailma"; readers see "Ulkomaat" for those records and
# the route stays /categories/ulkomaat/. Nothing here rewrites stored drafts.
CATEGORY_PAGES = (
    ("kotimaa", "Kotimaa"),
    ("ulkomaat", "Ulkomaat"),
    ("talous", "Talous"),
    ("teknologia", "Teknologia"),
    ("urheilu", "Urheilu"),
    ("kulttuuri", "Kulttuuri"),
    ("tiede", "Tiede"),
)
CATEGORY_ALIASES = {"maailma": "ulkomaat"}
LATEST_PATH = "/tuoreimmat/"
OPPAAT_PATH = "/oppaat/"
SOURCES_PATH = "/lahteet/"
OMA_KUNTA_PATH = oma_kunta.PATH
SEURAA_PATH = seuraa.PATH
TANAAN_PATH = tanaan.PATH
RSS_MAIN_LIMIT = 100
RSS_CATEGORY_LIMIT = 50
GUIDES_DESCRIPTION = (
    "Syysloman 2026 menovinkit ja linkit kaupunkien ohjelmiin sekä "
    "viranomaisohjeita syksyn arkeen."
)
GUIDES_JOB_IDS = frozenset({
    "9c818b9e83818ccf047a7fce9a4c2657f551f5abe743370f60b812af3bd5ed56",
    "f1f023667c0fcb8fd1fc1a0b600cb91c32c7d5717e765892463169e1c4aedcfa",
})
GUIDES_SINGLE_DESCRIPTIONS = {
    "9c818b9e83818ccf047a7fce9a4c2657f551f5abe743370f60b812af3bd5ed56":
        "Syysloman 2026 tapahtumajuttu Helsingistä.",
    "f1f023667c0fcb8fd1fc1a0b600cb91c32c7d5717e765892463169e1c4aedcfa":
        "Syysloman 2026 tapahtumajuttu Vantaalta.",
}


def category_page_slug(category):
    """Fixed route slug for a stored category, or None when it has no page."""
    key = str(category or "").strip().lower()
    key = CATEGORY_ALIASES.get(key, key)
    for slug, display in CATEGORY_PAGES:
        if key in (slug, display.lower()):
            return slug
    return None


def category_route(category):
    """Public route for an article's category badge; the latest listing as fallback."""
    slug = category_page_slug(category)
    return f"/categories/{slug}/" if slug else LATEST_PATH


def category_display(category):
    """Reader-facing name for a stored category ("Maailma" is shown as "Ulkomaat")."""
    slug = category_page_slug(category)
    for page_slug, display in CATEGORY_PAGES:
        if page_slug == slug:
            return display
    return str(category or "").strip()


def guides_listing_items(listing_items):
    """Select only the reviewed guide stories, preserving archive order and data."""
    return [item for item in listing_items if item[0].get("id") in GUIDES_JOB_IDS]


def guides_description(items):
    """Describe the selected listing and, for the full set, supplementary references."""
    ids = {item[0].get("id") for item in items}
    if ids == GUIDES_JOB_IDS:
        return GUIDES_DESCRIPTION
    if len(ids) == 1:
        return GUIDES_SINGLE_DESCRIPTIONS[next(iter(ids))]
    return "Toimitukselliset oppaat ja taustat."


def article_hero_figure(image, image_url, *, prioritize=False, candidates=()):
    """Article hero with intrinsic dimensions and honest, quiet image disclosure."""
    from .image_wording import generated_credit_html
    caption = generated_credit_html() if image.get("generated") is True else ""
    priority = ' fetchpriority="high"' if prioritize else ""
    alternatives = responsive.attributes(candidates, "hero", image_dimensions(image))
    return (f'<figure class="article-hero"><img src="{esc(image_url)}" alt="{esc(image["alt"])}" '
            f'{image_size_attributes(image)}{priority}{alternatives} data-image-fallback="hero" referrerpolicy="no-referrer">'
            f'{caption}</figure>')


def resolved_image_url(image, state_dir, output_dir, assets):
    """Reuse the article's reviewed image bytes and public URL in every placement."""
    image_url = image['url']
    if image.get('local_path'):
        sha = image.get('sha256', '')
        if state_dir is None or not re.fullmatch(r'[0-9a-f]{64}', sha) or image['local_path'] != f'media/{sha}.jpg':
            raise ValueError('Invalid local image identity')
        data = bundle_io.read_bytes(Path(state_dir) / image['local_path'])
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError('Local image does not match reviewed rights record')
        image_url = f'/{assets}/{sha}.jpg'
        atomic_write(Path(output_dir) / image_url.lstrip('/'), data)
    return image_url


def related_story_html(job, draft, state_dir, output_dir, assets, renditions=None, resolved_image=None):
    """One quiet image-backed story link; its article contains the image rights."""
    href = '/' + article_path(job)
    badge = alert_label(job)
    label = (f'<span class="related-story__body"><span class="related-story__title">'
             + (f'<span class="portal-alert-label">{badge}</span> ' if badge else '')
             + f'{esc(draft["title"])}</span>'
             + f'<span class="related-story__date">{time_html(job["created_at"])}</span></span>')
    image = None if badge else display_image(draft.get('image'))
    if not image:
        return f'<li class="related-story related-story--text"><a href="{href}">{label}</a></li>'
    if resolved_image is None:
        image_url = resolved_image_url(image, state_dir, output_dir, assets)
        image = rendered_image_dimensions(image, image_url, output_dir)
    else:
        # render_site validated/materialized every article's original before
        # placing cards. Reuse that local result only for this render; a later
        # render reads and checks the source bytes again.
        image, image_url = resolved_image
    alternatives = responsive.attributes(renditions.candidates(image, image_url, "related-story__thumb"),
                                        "related-story__thumb", image_dimensions(image)) if renditions else ""
    chart = ' data-chart-thumb' if image.get('kind') == 'statfi-data-chart-v1' else ''
    thumbnail = (f'<span class="related-story__thumb{chart}"><img src="{esc(image_url)}" '
                 f'alt="{esc(image["alt"])}" {image_size_attributes(image)} '
                 f'loading="lazy"{alternatives} data-image-fallback="thumbnail" referrerpolicy="no-referrer"></span>')
    return (f'<li class="related-story"><a class="related-story__link" href="{href}">'
            f'{thumbnail}{label}</a></li>')


def latest_stories_html(assets):
    return (f'<div class="article-latest" data-latest-url="/{assets}/{story_recommendations.LATEST_FILE}">'
            '<h2>Tuoreimmat uutiset</h2><div class="article-latest__slot">'
            f'<p class="article-latest__fallback"><a href="{LATEST_PATH}">Kaikki tuoreimmat uutiset</a></p>'
            '<ul class="article-latest__list" hidden></ul></div></div>')


def article_context_html(job, draft, articles, *, service=None, now=None, primary=None, municipalities=()):
    """Stable archive routes and at most one matching service, even on a lone story."""
    blocks = []
    if job.get("id") in GUIDES_JOB_IDS:
        archived = holiday_reference.archived(now or ClockDateTime.now(timezone.utc))
        label = ("Syysloma 2026: maksuttoman tekemisen arkisto" if archived
                 else "Syysloma 2026: vertaile 12 maksutonta tekemistä")
        blocks.append(
            '<section class="article-context__block">'
            '<div class="article-context__head"><h2>Syysloman opas</h2></div>'
            f'<ul><li><a href="{holiday_reference.PATH}"><span class="article-context__title">{label}</span>'
            '<span class="article-context__meta">Helsinki, Espoo, Vantaa, Tampere, Turku, Kuopio ja Oulu · ajat, ikärajat ja ilmoittautuminen</span>'
            '</a></li></ul></section>')
    elif service and service.current:
        name, summary = service.name, service.summary
        if service.path == junavahti.PATH:
            # The archive points to the service, never to a moving observation.
            name = "Junavahti"
            summary = "Junien täsmällisyys, myöhästymiset ja peruutukset lähtöpäivittäin."
        blocks.append(
            '<section class="article-context__block article-context__block--guides">'
            '<div class="article-context__head"><h2>Aiheeseen liittyvä palvelu</h2></div>'
            f'<ul><li><a href="{esc(service.path)}"><span class="article-context__title">{esc(name)}</span>'
            f'<span class="article-context__meta">{esc(summary)}</span></a></li></ul></section>')
    step = consequence.milestone(primary, draft) if primary else None
    if step:
        # A dated statement by the source, also in reviewed prose. There is
        # no claim that the newsroom has rechecked it or will do so.
        label = primary["publisher"]
        if (step.kind == "deadline" and "Vastaa kyselyyn" in primary.get("text", "")
                and any("kysely" in p["text"].casefold() and primary["id"] in p["source_ids"]
                        for p in draft.get("paragraphs", ()))):
            label += " · Sivulla kohta ”Vastaa kyselyyn”"
        blocks.append(
            '<section class="article-context__block">'
            f'<div class="article-context__head"><h2>{step.label}</h2></div>'
            f'<ul><li><a href="{esc(primary["url"])}" rel="noopener noreferrer">'
            f'<span class="article-context__title">{calendar_day_html(step.day.isoformat())}</span>'
            f'<span class="article-context__meta">{esc(label)}</span></a></li></ul></section>')
    if municipalities:
        muni_rows = "".join(
            f'<li><a href="{OMA_KUNTA_PATH}#{esc(slug)}">'
            f'{esc(name)}: kunnallisvero 2027, paikalliset uutiset, oppaat ja junat</a></li>'
            for name, slug in list(municipalities)[:3]
        )
        blocks.append(
            '<section class="article-context__block article-context__block--municipality">'
            '<div class="article-context__head"><h2>Oma kunta</h2></div>'
            f'<ul>{muni_rows}</ul></section>')
    if not blocks:
        return ""
    return '<aside class="article-context" aria-label="Jatka lukemista">' + "".join(blocks) + '</aside>'


def image_rights_html(image):
    """The generated credit belongs under the image. Keep the actual photo attribution."""
    if not image or image.get("generated") is True:
        return ""
    body = (f'{esc(image.get("caption", ""))} {image_credit_html(image)} · '
            f'<a href="{esc(image["license_url"])}">{esc(image["license"])}</a> · '
            f'<a href="{esc(image["source_url"])}">Kuvan lähde</a>')
    attribution = image.get('stock_provenance', {}).get('attribution')
    if attribution:
        body += f' · {esc(attribution["title"])}. {esc(attribution["changes"])}'
        if attribution.get('source_credit'):
            body += f' {esc(attribution["source_credit"])}.'
    return f'<section class="image-rights"><h2>Kuvan käyttöoikeudet</h2><p>{body}</p></section>'


def article_status_html(status):
    """Optional genuine update/correction/withdrawal state; absent means no claim."""
    if status is None:
        return ""
    if not isinstance(status, dict) or set(status) - {"kind", "at", "note"}:
        raise ValueError("Invalid article status")
    kind = status.get("kind")
    labels = {
        "updated": ("Päivitetty", "Juttua on päivitetty"),
        "corrected": ("Korjattu", "Juttua on korjattu"),
        "withdrawn": ("Poistettu", "Juttu on poistettu"),
    }
    if kind not in labels:
        raise ValueError("Invalid article status kind")
    note = str(status.get("note") or "").strip()
    if not note or len(note) > 600:
        raise ValueError("Article status needs a bounded explanation")
    machine, visible = semantic_datetime(status.get("at"))
    short, heading = labels[kind]
    return (f'<section class="article-status article-status--{kind}" role="status">'
            f'<h2>{heading}</h2><p><strong>{short} '
            f'<time datetime="{esc(machine)}">{esc(visible)}</time>.</strong> {esc(note)}</p></section>')


def article_paragraphs_html(link, packet, draft):
    source_numbers = {s["id"]: i + 1 for i, s in enumerate(packet["sources"])}
    explainer = packet.get("kind") == "explainer"
    paragraphs = "".join(
        ((f'<h2 class="explainer-section">{esc(p["section"])}</h2>'
          if explainer and p.get("section") else "") +
         '<p>' + _paragraph_text_html(link, p, packet["sources"]) +
         ' <span class="citations">' +
         " ".join(f'<a href="#lahde-{source_numbers[s]}">[{source_numbers[s]}]</a>'
                  for s in p["source_ids"]) + '</span></p>')
        for p in draft["paragraphs"])
    return paragraphs


def cited_source_ids(draft):
    return {source_id for paragraph in draft["paragraphs"] for source_id in paragraph["source_ids"]}


def source_list_html(sources, draft=None):

    """Only actual editorial evidence; reuse/mirror terms are rendered separately."""
    rows = []
    from .road_status import public_url
    cited = cited_source_ids(draft) if draft is not None else {s["id"] for s in sources}
    for index, source in enumerate(sources, 1):
        if source["id"] not in cited:

            continue
        publisher = esc(source["publisher"])
        if source["publisher"].endswith((" / STT Info", " / ePressi")):
            publisher = "Lähde: " + publisher
        number = f' value="{index}"' if index != len(rows) + 1 else ""
        readable = ('<br><a href="https://liikennetilanne.fintraffic.fi/" rel="noopener noreferrer">'
                    'Fintrafficin liikennetilanne kartalla</a>'
                    if urlsplit(source["url"]).hostname == "tie.digitraffic.fi" else "")

        rows.append(
            f'<li id="lahde-{index}"{number}><a href="{esc(public_url(source["url"]))}" rel="noopener noreferrer">'
            f'{publisher}: {esc(source["title"])}</a><br>'
            f'<small>Lähteen päiväys: {source_time_html(source["published_at"])}</small>{readable}</li>'
        )
    return "".join(rows)


def source_time_html(value):
    local = timestamp(value).astimezone(HELSINKI)
    # Date-only municipal releases are normalized to local midnight at intake.
    # Suppress that uninformative clock without changing the stored timestamp.
    if not (local.hour or local.minute or local.second or local.microsecond):
        return calendar_day_html(local.date().isoformat())
    return time_html(value)


def reuse_rights_html(sources, *, correction=False):
    """Distribution/text-reuse records are not additional editorial sources."""
    rows = []
    for source in sources:
        reuse = source.get("reuse")
        if not reuse:
            continue
        # ePressi has no platform reuse grant to present as website terms. Its exact owner
        # decision remains hash-bound internal evidence; the reader sees only source
        # attribution, not a disclaimer or a misleading "Käyttöehdot" link.
        if source["publisher"].endswith(" / ePressi"):
            continue
        if correction and source["publisher"] == "Kuopion kaupunki":
            date = timestamp(source["published_at"]).astimezone(HELSINKI)
            rows.append(f'<li>© Kuopion kaupunki {date.day}.{date.month}.{date.year} · '
                        f'<a href="{esc(reuse["url"])}">Käyttöehdot</a> · Muokattu ja tiivistetty.</li>')
            continue
        if correction and source["publisher"] == "Oulun kaupunki":
            rows.append('<li><strong>Oulun kaupunki</strong> · '
                        '<a href="https://www.ouka.fi/yhteystiedot-ja-palaute/tietoa-sivustosta">'
                        'Käyttöehdot</a> · Muokattu ja tiivistetty.</li>')
            continue
        license_url = reuse.get("license_url")
        short_label = short_license_label(license_url)
        license_label = short_label or "Käyttöehdot"
        body = (f'<strong>{esc(source["publisher"])}</strong>: '
                f'<a href="{esc(license_url or reuse["url"])}">{esc(license_label)}</a>')
        if short_label:
            body += ' · Muokattu ja tiivistetty.'
        rows.append(f'<li>{body}</li>')
    if not rows:
        return ""
    return f'<section class="source-reuse"><ul>{"".join(rows)}</ul></section>'


def article_actions_html(link, category, public, title=""):
    """Working reader actions with no unverified account or email destination."""
    if not public:
        return ""
    canonical = SITE_URL.rstrip("/") + link
    return (
        '<nav class="article-actions" aria-label="Jutun toiminnot">'
        f'<button class="article-share" type="button" data-share-url="{esc(canonical)}" '
        'aria-describedby="share-feedback">'
        '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" '
        'stroke-width="1.9" aria-hidden="true"><circle cx="18" cy="5" r="2.5"/>'
        '<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="19" r="2.5"/>'
        '<path d="m8.2 10.8 7.6-4.5M8.2 13.2l7.6 4.5"/></svg>'
        '<span>Jaa tai kopioi linkki</span></button>'
        '<span id="share-feedback" class="article-action-feedback" aria-live="polite"></span>'
        '</nav>')


def article_correction_html():
    """Quiet process link placed after the article's evidence and rights."""
    return f'<a class="article-corrections" href="{CORRECTIONS_PATH}">Korjauskäytäntö</a>'


def article_report_html():
    return f'<a class="article-report" href="{CORRECTIONS_PATH}#ilmoita">Ilmoita virheestä</a>'


def listing_feed_html(items, empty_text, recovery_html="", candidates=None):
    """Text rows for a category/latest page in the native portal feed markup."""
    rows = []
    for job, draft, link, date, fixture, image, image_url in items:
        label = alert_label(job)
        if label:
            image = None
        modifier = "" if image else " portal-feed-item--no-image"
        modifier += " portal-alert-row" if label else ""
        thumb = listing_image_slot(image, image_url, "portal-feed-item__thumb", link, draft["title"], candidates=(candidates or {}).get(link)) if image else ""
        badge = f'<span class="portal-alert-label">{label}</span> ' if label else ''

        rows.append(f'<article class="portal-feed-item{modifier}">'
                    f'<div class="portal-feed-item__body">'
                    f'<p class="portal-feed-item__meta"><a href="{esc(category_route(draft.get("category")))}">'
                    f'{esc(category_display(draft.get("category")))}</a><span aria-hidden="true"> · </span>'
                    f'Julkaistu {time_html(job["created_at"], "portal-feed-item__time")}</p>'
                    f'<h2>{badge}<a href="{link}">{headline_html(draft["title"])}</a></h2>'
                    f'<p>{esc(draft["summary"])}</p></div>{thumb}{fixture}</article>')
    if not rows:
        return (f'<div class="portal-list-feed portal-list-feed--empty">'
                f'<p class="empty">{esc(empty_text)}</p>{recovery_html}</div>')
    return f'<div class="portal-list-feed">{"".join(rows)}</div>'


def category_page_body(title, note, items, empty_text, page_number=1, page_count=1,
                       base_path=None, total_count=None, recovery_html="", rss_href=None, candidates=None):
    """Native portal-list page: header plus a feed of text rows, never a card grid."""
    slug = category_page_slug(title)
    modifier = f' portal-list-header--{esc(slug)}' if slug else ''
    total = len(items) if total_count is None else total_count
    count_label = ("1 juttu" if total == 1 else f"{total} juttua") if page_number == 1 else "Arkisto"
    page_label = f" · sivu {page_number}" if page_count > 1 else ""
    rss_link = (f' · <a class="category-rss-link" href="{esc(rss_href)}">RSS: {esc(title)}</a>'
                if rss_href else "")
    pager = pagination_nav(page_number, page_count, base_path) if base_path else ""
    return (f'<div class="portal-list-page">'
            f'<header class="portal-list-header{modifier}"><h1>{esc(title)}</h1><p>{esc(note)}</p>'
            f'<p class="archive-count">{esc(count_label + page_label)}{rss_link}</p></header>'
            f'{listing_feed_html(items, empty_text, recovery_html, candidates)}{pager}</div>')


"""Private next guide candidate, not installed or served. Original synthesis of decree753/2001 §§1/3."""
from datetime import datetime as ClockDateTime
from zoneinfo import ZoneInfo as ClockZoneInfo
HELSINKI=ClockZoneInfo('Europe/Helsinki')
SECTION_ID='oppaat-kellojen-siirto-title'
LABEL='Kellojen siirto 25. lokakuuta'
SOURCE='https://www.finlex.fi/fi/lainsaadanto/2001/753'

def clock_guide_html(now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Aware current time required')
    day=now.astimezone(HELSINKI).date()
    if not (CalendarDate(2026,10,8) <= day < CalendarDate(2026,10,26)):
        return ''
    return (
        '<section class="portal-list-page" aria-labelledby="oppaat-kellojen-siirto-title">'
        '<header class="portal-list-header"><p class="portal-list-header__eyebrow">'
        'Arjen ohje</p><div class="portal-list-header__title">'
        '<h2 id="oppaat-kellojen-siirto-title">Kelloja siirretään sunnuntaina 25. lokakuuta 2026</h2></div>'
        '<p>Suomessa kesäaika päättyy lokakuun viimeisenä sunnuntaina. '
        'Vuonna 2026 päivä on 25. lokakuuta: kelloja siirretään aamulla neljästä kolmeen. '
        'Tarkista tarvittaessa laitteen automaattinen aika-asetus.</p>'
        '<p class="empty-recovery"><a href="https://www.finlex.fi/fi/lainsaadanto/2001/753" '
        'rel="noopener noreferrer">Kesäaikaa koskeva asetus Finlexissä</a></p>'
        '</header></section>'
    )



def guides_contents_html(body):
    """Link only to guidance sections actually present in this rendered collection."""
    entries = (
        ("oppaat-talvirenkaat-title", "Talvirenkaat ja rengaskunto"),
        ("oppaat-ajokeli-title", "Ajokeli ja tiesää"),
        ("oppaat-saavaroitukset-title", "Säävaroituksen alue ja voimassaolo"),
        ("oppaat-heijastin-title", "Heijastin ja näkyvyys"),
        ("oppaat-junamatka-title", "Junamatka syyslomalla"),
        ("oppaat-kellojen-siirto-title", "Kellojen siirto 25. lokakuuta"),
        ("oppaat-sahkokatko-title", "Toiminta sähkökatkossa"),
        ("oppaat-palovaroitin-title", "Palovaroittimen testinappi"),
    )
    links = [f'<li><a href="#{section}">{esc(label)}</a></li>'
             for section, label in entries if f'id="{section}"' in body]
    if not links:
        return ""
    return ('<nav class="empty-recovery guide-contents" aria-label="Oppaiden sisältö">'
            '<p><strong>Siirry ohjeeseen</strong></p><ul>' + "".join(links) + '</ul></nav>')


def recovery_links_html():
    """Useful exits for a genuinely empty section; every target is always rendered."""
    links = [
        (LATEST_PATH, "Katso tuoreimmat uutiset"),
        ("/categories/kotimaa/", "Kotimaa"),
        ("/categories/ulkomaat/", "Ulkomaat"),
        ("/categories/talous/", "Talous"),
    ]
    return ('<nav class="empty-recovery" aria-label="Jatka muihin uutisiin"><h2>Jatka lukemista</h2><ul>'
            + "".join(f'<li><a href="{href}">{esc(label)}</a></li>' for href, label in links)
            + '</ul></nav>')


def sources_page_body():
    """The real editorial-method page linked from the shell footer."""
    return ('<div class="portal-list-page source-page">'
            '<header class="portal-list-header"><h1>Lähteet ja toimitus</h1>'
            '<p>Uutisten lähteet, tarkistus ja kuvitusten käyttöoikeudet.</p></header>'
            '<div class="portal-list-feed">'
            '<section class="portal-feed-item"><div class="portal-feed-item__body">'
            '<h2>Alkuperäiset lähteet</h2>'
            '<p>Jokaisen uutisen varsinaiset uutislähteet näkyvät jutun yhteydessä suorina linkkeinä. '
            'Jakelupeilit ja tekstin käyttöehdot esitetään erikseen, eikä niitä lasketa riippumattomaksi vahvistukseksi.</p></div></section>'
            '<section class="portal-feed-item"><div class="portal-feed-item__body">'
            '<h2 id="kuvat">Kuvat</h2>'
            '<p>Valokuvan tekijä, lähde ja käyttöoikeus löytyvät jutun yhteydestä.</p></div></section>'
            '<section class="portal-feed-item"><div class="portal-feed-item__body">'
            '<h2>Toimitus</h2>'
            f'<p><a href="{ABOUT_PATH}">Tietoa Uutistenlukijasta</a> · '
            f'<a href="{CORRECTIONS_PATH}#ilmoita">Ilmoita virheestä</a></p></div></section>'
            '</div></div>')


def earnings_method_page_body():
    """Static, reader-facing explanation of the reproducible trend comparison."""
    return ('<article class="story about-page">'
            '<h1>Tulosuutisten trendiodotus</h1>'
            '<p>Uutistenlukija vertaa yhtiön ilmoittamaa neljänneskohtaista liikevoittoa '
            'omaan, aiemmista tuloksista laskettuun trendiodotukseen.</p>'
            '<h2>Näin laskelma tehdään</h2>'
            '<p>Lähtökohtana on saman neljänneksen toteutunut luku vuotta aiemmin. '
            'Sitä skaalataan kolmen sen jälkeen raportoidun neljänneksen peräkkäisten '
            'kasvuprosenttien keskiarvolla. Sama lasku tehdään liikevaihdolle ja yhtiön '
            'ensisijaisesti raportoimalle liikevoitolle, kuten oikaistulle tai '
            'vertailukelpoiselle liikevoitolle.</p>'
            '<p>Tulos merkitään linjassa olevaksi, jos poikkeama odotuksesta on enintään '
            'kaksi prosenttia kumpaankin suuntaan. Muuten tulos on odotuksen ylä- tai alapuolella.</p>'
            '<h2>Ohjeistuksen etenemä</h2>'
            '<p>Jos yhtiö antaa numeerisen koko vuoden ohjeistushaarukan, toteutunut '
            'vuoden alusta kertynyt luku muunnetaan koko vuoden arvioksi yhtiön oman '
            'kausivaihtelun avulla. Laskelma käyttää kahden edellisen täyden vuoden '
            'viimeisten neljännesten keskimääräistä osuutta koko vuoden liikevoitosta. '
            'Arviota ei näytetä ilman kahta täyttä vertailuvuotta eikä silloin, jos '
            'vuosien osuudet eroavat yli kymmenen prosenttiyksikköä.</p>'
            '<h2>Rajat</h2>'
            '<p>Vertailua ei näytetä ilman neljää peräkkäistä aiempaa neljännestä. '
            'Trendilaskelma ei huomioi kausivaihtelua, yrityskauppoja, rakennemuutoksia tai '
            'markkinan ennusteita. Se voi siksi poiketa olennaisesti sijoittajien odotuksista.</p>'
            '<p>Trendiodotus on Uutistenlukijan oma mekaaninen vertailuluku. Se ei ole '
            'analyytikkoennuste eikä analyytikkokonsensus.</p></article>')


def earnings_baseline_html(packet):
    baseline = packet.get('earnings_baseline') if isinstance(packet, dict) else None
    guidance = packet.get('guidance_check') if isinstance(packet, dict) else None
    baseline_available = isinstance(baseline, dict) and baseline.get('available')
    guidance_available = isinstance(guidance, dict) and guidance.get('available')
    if not baseline_available and not guidance_available:
        return ""
    paragraphs = []
    if baseline_available:
        result = baseline['operating_profit']
        expected = str(result['expected']).replace('.', ',')
        deviation = str(result['deviation_percent']).replace('.', ',')
        paragraphs.append('<p>Tulos oli Uutistenlukijan laskeman '
                          f'trendiodotuksen {esc(baseline["comparison"])} '
                          f'(odotus {esc(expected)} milj. euroa, poikkeama {esc(deviation)} %). '
                          'Laskelma perustuu yhtiön aiempiin neljänneksiin.</p>')
    if guidance_available:
        pace = str(guidance['seasonally_estimated_full_year']).replace('.', ',')
        low = str(guidance['low']).replace('.', ',')
        high = str(guidance['high']).replace('.', ',')
        share = str(guidance['q4_share']).replace('.', ',')
        position = guidance.get('position', 'ohjeistushaarukassa')
        years = ' ja '.join(str(year) for year in guidance.get('seasonal_years', []))
        paragraphs.append(f'<p>Kausivaihtelun perusteella laskettu arvio '
                          f'({esc(pace)} milj. euroa) on yhtiön {esc(position)}; '
                          f'yhtiö itse odottaa {esc(low)}–{esc(high)} milj. euroa. '
                          f'Laskelmassa vuosien {esc(years)} keskimääräinen Q4:n osuus '
                          f'on {esc(share)} %.</p>')
    return ('<aside class="article-context article-context--earnings" '
            'aria-label="Uutistenlukijan tuloslaskelmat">'
            '<h2>Uutistenlukijan tuloslaskelmat</h2>' + ''.join(paragraphs) +
            f'<p><a href="{EARNINGS_METHOD_PATH}">Näin laskelmat tehdään</a>.</p></aside>')


def about_page_body():
    """Short reader-facing description of the service and its publisher."""
    return ('<article class="story about-page">'
            '<h1>Tietoa Uutistenlukijasta</h1>'
            '<p>Uutistenlukija on suomalainen uutispalvelu, joka kertoo ministeriöiden, kaupunkien, '
            'poliisin, Tilastokeskuksen, EU:n ja muiden virallisten ja julkisten lähteiden uutisista.</p>'
            '<h2>Miten jutut tehdään</h2>'
            '<p>Jutut kirjoitetaan tekoälyn avulla linkitetyistä alkuperäislähteistä. Jokaisessa jutussa '
            'on linkit sen lähteisiin, ja jutun tiedot tarkistetaan automaattisesti niitä vasten ennen julkaisua.</p>'
            '<h2>Julkaisija</h2>'
            '<p>Vastaava julkaisija on <strong>Uutistenlukijan toimitus</strong>.</p>'
            '<p><a href="' + CORRECTIONS_PATH + '">Korjausperiaatteet</a> · '
            f'<a href="{CORRECTIONS_PATH}#ilmoita">Ilmoita virheestä</a> · '
            '<a href="' + SOURCES_PATH + '">Lähteet ja tuotantotapa</a> · '
            '<a href="' + seo.BLUESKY_PROFILE + '" rel="me noopener noreferrer">Uutistenlukija Blueskyssa</a></p>'
            '</article>')


def corrections_page_body(articles):
    """Correction policy plus the corrected stories recorded in this render."""
    corrected = []
    for job, packet, draft, _review in articles:
        status = packet.get("article_status")
        if isinstance(status, dict) and status.get("kind") == "corrected":
            corrected.append((job, draft, status))
    if corrected:
        rows = "".join(
            f'<li><a href="/{article_path(job)}">{esc(draft["title"])}</a> – '
            f'korjattu {time_html(status["at"])}. {esc(status["note"])}</li>'
            for job, draft, status in corrected
        )
        listing = f'<ul>{rows}</ul>'
    else:
        listing = '<p>Ei listattavia korjauksia.</p>'
    return ('<article class="story about-page">'
            '<h1>Korjausperiaatteet</h1>'
            '<p>Korjaamme jutussa havaitun virheen mahdollisimman pian. Korjaus merkitään juttuun '
            'ja merkinnässä kerrotaan korjauksen päivämäärä sekä mitä muutettiin.</p>'
            '<p>Vanhentunutta juttua voidaan päivittää, jos uudet tiedot täydentävät sitä. Juttu voidaan '
            'myös poistaa, jos sen pitäminen julkaistuna ei enää ole perusteltua.</p>'
            '<h2 id="ilmoita">Ilmoita virheestä</h2>'
            f'<p>Kerro virheestä <a href="{esc(seo.BLUESKY_PROFILE)}" rel="noopener noreferrer">'
            'Uutistenlukijalle Blueskyssa</a>. Liitä mukaan jutun tai oppaan linkki, '
            'virheellinen kohta ja oikea tieto lähteineen. Jätä henkilötiedot pois julkisesta viestistä.</p>'
            '<h2>Korjatut jutut</h2>' + listing +
            '</article>')


def calendar_day_html(value):
    day = CalendarDate.fromisoformat(value)
    return f'<time datetime="{day.isoformat()}">{day.day}.{day.month}.{day.year}</time>'


def edition_time_html(job, edition, *, lead=False):
    if edition and edition.change and edition.change[0] == job.get("id"):
        change = edition.change[1]
        label = "Korjattu" if change["kind"] == "corrected" else "Päivitetty"
        return f'{label} {front_time_html(change["at"])}'
    stamp = front_time_html(job["created_at"])
    if lead:
        stamp = "Pääuutinen · julkaistu " + stamp
    if edition and edition.deadline and edition.deadline[0] == job.get("id"):
        stamp += " · Määräpäivä " + calendar_day_html(edition.deadline[1])
    return stamp


def homepage_topic_items(items, exclude_ids=None):
    """One newest unseen item per populated category in taxonomy order."""
    excluded = set(exclude_ids or ())
    latest = {}
    for item in items:
        job, draft = item[:2]
        if job.get("id") in excluded:
            continue
        slug = category_page_slug(draft.get("category"))
        if slug and slug not in latest:
            latest[slug] = item
    return [latest[slug] for slug, _display in CATEGORY_PAGES[:HOMEPAGE_TOPIC_LIMIT]
            if slug in latest]


def homepage_topic_strip(items, exclude_ids=None, edition=None):
    """Render one native topic card per category from the already loaded archive.

    This deliberately consumes ``listing_items`` rather than fetching or inventing content. The
    first item in each taxonomy bucket is newest because the store is already newest-first. A
    fixed seven-card cap keeps the homepage render fast even when the archive grows.
    """
    cards = []
    labels = dict(CATEGORY_PAGES)
    if items and edition:
        # No week-old previews filling today's topic strip. Anchor the window
        # to reviewed records so identical replays leave the dated paper alone.
        newest = timestamp(items[0][0]["created_at"])
        changed = edition.change[0] if edition.change else None
        items = [item for item in items if item[0]["id"] == changed or (
            (newest - timestamp(item[0]["created_at"])).total_seconds() <= 48 * 3600
            and not consequence.hold(item[1]["title"]))]
        if changed:
            items.sort(key=lambda item: item[0]["id"] != changed)
    for item in homepage_topic_items(items, exclude_ids):
        job, draft, link, date = item[:4]
        slug = category_page_slug(draft.get("category"))
        display = labels[slug]
        cards.append(
            f'<div class="portal-topic-card portal-topic-card--{esc(slug)}">'
            f'<a class="portal-topic-card__label" href="/categories/{esc(slug)}/">{esc(display)}</a>'
            f'<h3><a href="{link}">{headline_html(draft["title"])}</a></h3>'
            f'<span class="portal-topic-card__time">{edition_time_html(job, edition)}</span>'
            f'</div>')
    if not cards:
        return ""
    return (f'<section class="portal-topic-strip" aria-labelledby="front-topics-title">'
            f'<div class="portal-module-head"><h2 id="front-topics-title">Aiheet</h2>'
            f'<a href="{LATEST_PATH}">Kaikki uutiset</a></div>'
            f'<div class="portal-topic-strip__grid">{"".join(cards)}</div></section>')


def guide_rail_html(current):
    links = "".join(f'<li><a href="{esc(item.path)}">{esc(item.name)}</a></li>' for item in current[:8])
    heading = "Ajankohtaiset oppaat" if links else "Oppaat"
    listing = f"<ol>{links}</ol>" if links else ""
    return ('<section class="portal-most-read portal-guides-rail" aria-labelledby="front-guides-title">'
            f'<h2 id="front-guides-title">{heading}</h2>{listing}'
            '<a class="portal-guides-rail__all" href="/oppaat/">Kaikki oppaat</a></section>')


def alert_packet(job):
    return listing_alerts.packet(job)


def alert_label(job):
    """Provider identity, never headline guesses, controls list presentation."""
    return listing_alerts.label(job)


def alert_expiry(item, now):
    """Require a sourced end for the live box; unbounded traffic gets its existing 4h TTL."""
    job, draft = item[:2]
    packet = alert_packet(job)
    primary = (packet.get("sources") or [{}])[0]
    if listing_alerts.resolved(packet, now) or timestamp(job["created_at"]) > now or consequence.expired_transport(primary, now):
        return None
    end = oma_kunta._extract_warning_end(packet, draft)
    if end is None and alert_label(job) == "Liikenne":
        start = consequence.transport_timestamp(primary)
        end = start + timedelta(hours=4) if start else None
    return end if end and end > now else None


def homepage_inventory(page_items, archive_items=None, edition=None, now=None):
    """One story, one slot. Seven days fits ~5 daily releases across sparse desks.

    A section needs a feature and two compact rows (three unused stories); cap at
    five. Sport has a stricter 48h window. Never anchor freshness to an old story.
    The full chronological inventory remains available under /tuoreimmat/.
    """
    now = now or ClockDateTime.now(timezone.utc)
    page_items = [item for item in page_items if not listing_alerts.resolved(alert_packet(item[0]), now)]
    archive = [item for item in (archive_items if archive_items is not None else page_items)
               if not listing_alerts.resolved(alert_packet(item[0]), now)]
    labels = {item[0]["id"]: alert_label(item[0]) for item in [*page_items, *archive]}
    lead = page_items[0] if page_items and (not edition or edition.lead) else None
    used = {lead[0]["id"]} if lead else set()
    latest = []
    for item in page_items:
        if item[0]["id"] not in used and not labels[item[0]["id"]]:
            latest.append(item)
            used.add(item[0]["id"])
            if len(latest) == HOMEPAGE_CENTER_ROWS:
                break
    alerts = []
    for item in archive:
        if item[0]["id"] not in used and labels[item[0]["id"]] and alert_expiry(item, now):
            alerts.append(item)
            used.add(item[0]["id"])
            if len(alerts) == 4:
                break
    sections = []
    for slug in ("kotimaa", "talous", "ulkomaat", "kulttuuri", "tiede", "urheilu"):
        limit = timedelta(hours=48) if slug == "urheilu" else timedelta(days=7)
        pool = [item for item in archive if item[0]["id"] not in used
                and not labels[item[0]["id"]] and category_page_slug(item[1].get("category")) == slug
                and timedelta(0) <= now - timestamp(item[0]["created_at"]) <= limit
                and not consequence.hold(item[1]["title"])]
        if len(pool) < 3:
            continue
        # A section needs its own reviewed feature image. Never borrow or invent one.
        feature = next((item for item in pool if item[5]), None)
        if feature is None:
            continue
        chosen = [feature] + [item for item in pool if item[0]["id"] != feature[0]["id"]][:4]
        sections.append((slug, chosen))
        used.update(item[0]["id"] for item in chosen)
    return lead, latest, alerts, sections


def municipality_strip_html():
    return ('<section id="front-municipality" class="portal-municipality" '
            'aria-labelledby="front-municipality-title" data-url="/mvp-assets/oma-kunta.json" '
            'data-weather-url="/mvp-assets/header-data.json">'
            '<div class="portal-municipality__head"><h2 id="front-municipality-title">Oma kunta</h2>'
            '<a id="front-municipality-link" href="/oma-kunta/">Avaa kuntasi tiedot</a></div>'
            '<form id="front-municipality-form" hidden><label for="front-municipality-select">Valitse kunta</label>'
            '<select id="front-municipality-select" name="kunta" required></select>'
            '<button type="submit">Näytä</button></form>'
            '<div id="front-municipality-result" class="portal-municipality__result" aria-live="polite">'
            '<p>Valitse kuntasi, niin näet sään, varoitukset ja paikalliset uutiset.</p>'
            '<div class="portal-municipality__cities">'
            + ''.join(f'<a href="/oma-kunta/#{name.lower()}">{name}</a>' for name in ('Helsinki', 'Espoo', 'Tampere', 'Vantaa', 'Oulu', 'Kuopio')) + '</div></div>'
            '</section>')


def listing_page_html(page_items, page_number, page_count, archive_items=None, snapshot=None, current=(),
                      candidates=None, edition=None, now=None):
    """Rendered listing for one page in the portal theme.

    Page 1 has the existing editorial lead, four latest news rows, live text
    alerts and fresh sections drawn from the archive without duplication.
    Later pages retain the complete chronological archive. Reviewed image
    identity, intrinsic dimensions and article credits are unchanged.
    """
    if not page_items:
        return ('<p class="empty">Ei vielä tarkastettuja uutisluonnoksia.</p>'
                + (municipality_strip_html() + guide_rail_html(current) if page_number == 1 else ""))
    is_homepage = page_number == 1
    candidates = candidates or {}
    now = now or ClockDateTime.now(timezone.utc)

    def row_category(draft):
        """Visible category label and colour slug, mapped without touching the draft.

        ``Maailma`` is shown to readers as ``Ulkomaat`` and takes the native
        ``ulkomaat`` colour slug. The mapping lives only in rendered markup, so
        reviewed drafts keep the category value they were reviewed with.
        """
        display = str(draft["category"])
        if display.strip() == "Maailma":
            display = "Ulkomaat"
        return esc(display), esc(category_slug(display))

    def teaser_row(item):
        job, draft, link, date, fixture, image, image_url = item[:7]
        category, slug = row_category(draft)
        label = alert_label(job)
        if label:
            category, image = label, None
        modifier = "" if image else " portal-teaser--no-image"
        thumb = listing_image_slot(image, image_url, "portal-teaser__thumb", link, draft["title"],
                                   candidates=candidates.get(link)) if image else ""
        return (f'<article class="portal-teaser{modifier}">{thumb}<div>'
                f'<div class="portal-teaser__meta">'
                f'<span class="portal-kicker portal-teaser__category portal-teaser__category--{slug}">{category}</span>'
                f'<span>{edition_time_html(job, edition)}</span></div>'
                f'<h3><a href="{link}">{headline_html(draft["title"])}</a></h3></div>'
                f'{fixture}</article>')

    def river_row(item, featured=False):
        """River row: use its native thumbnail slot when a reviewed image exists."""
        job, draft, link, date, fixture, image, image_url = item[:7]
        category, slug = row_category(draft)
        image = image if featured else None
        modifier = " portal-section-feature" if featured else " portal-section-row"
        modifier += "" if image else " portal-row-card--no-image"
        thumb = listing_image_slot(image, image_url, "portal-row-card__thumb", link, draft["title"],
                                   candidates=candidates.get(link), responsive_slot="section-feature" if featured else None) if image else ""
        summary = f'<p class="portal-section-summary">{esc(draft["summary"])}</p>' if not featured else ''
        return (f'<article class="portal-row-card{modifier}">{thumb}<div>'
                f'<div class="portal-row-card__meta">'
                f'<span class="portal-kicker portal-row-card__category portal-row-card__category--{slug}">{category}</span>'
                f'<span class="portal-row-card__time">{edition_time_html(job, edition)}</span></div>'
                f'<h3><a href="{link}">{headline_html(draft["title"])}</a></h3>{summary}</div>'
                f'{fixture}</article>')

    lead_html = ""
    rows = []
    lead, latest, alerts, sections = homepage_inventory(page_items, archive_items, edition, now) if is_homepage else (None, [], [], [])
    if lead:
        job, draft, link, date, fixture, image, image_url = lead
        category, slug = row_category(draft)
        if alert_label(job):
            category, image = alert_label(job), None
        figure_html = homepage_image_figure(image, image_url, lazy=False,
                                            candidates=candidates.get(link), story_url=link) if image else ""
        lead_classes = "portal-lead lead-story" + ("" if image else " lead-story--text-only")
        if image and image.get('kind') == 'statfi-data-chart-v1':
            lead_classes += ' portal-lead--data-chart'
        minutes = reading_time_minutes(draft)
        summary = draft["summary"]
        if edition and edition.change and edition.change[0] == job["id"]:
            summary = edition.change[1]["note"]
        lead_html = (f'<article class="{lead_classes}">{figure_html}'
                     f'<div class="portal-lead__body">'
                     f'<span class="portal-kicker portal-lead__category portal-lead__category--{slug}">{category}</span>'
                     f'<a class="portal-lead__time" href="{link}">'
                     f'{edition_time_html(job, edition, lead=True)}</a>'
                     f'<h2 id="front-lead-title"><a href="{link}">{headline_html(draft["title"])}</a></h2>'
                     f'<p>{esc(summary)}</p>{fixture}'
                     f'<div class="portal-meta-row">'
                     f'<a class="portal-save-link" href="{link}" aria-label="Lue juttu: {esc(draft["title"])}">Lue juttu</a>'
                     f'<span>{minutes} min lukuaika</span>'
                     f'</div></div></article>')
    if is_homepage:
        rows = [teaser_row(item) for item in latest]
    else:
        rows = [teaser_row(item) for item in page_items]
    if not is_homepage:
        return "".join(rows) + pagination_nav(page_number, page_count)
    center_title = ("Lisää otsikoita" if edition and (edition.deadline or edition.change)
                    else "Uusimmat otsikot")
    center = (f'<div class="portal-center-list" aria-labelledby="front-top-stories-title">'
              f'<div class="portal-mobile-section-head">'
              f'<h2 id="front-top-stories-title">{center_title}</h2></div>'
              f'{"".join(rows)}</div>') if rows else ""
    rail = ('<aside class="portal-right-rail portal-front-resources" aria-label="Oppaat ja markkinat">'
            + guide_rail_html(current)
            + frontpage.markets(snapshot)
            + '</aside>')
    grid_label = ' aria-labelledby="front-lead-title"' if lead_html else ""
    grid_class = "portal-front-grid"
    if lead and (lead[5] is None or alert_label(lead[0])):
        grid_class += " portal-front-grid--image-free-lead"
    grid = f'<section class="{grid_class}"{grid_label}>{lead_html}{center}</section>'
    notices = ''
    if alerts:
        notice_rows = ''.join(f'<div data-alert-until="{esc(alert_expiry(item, now).isoformat())}">{teaser_row(item)}</div>' for item in alerts)
        notices = ('<section class="portal-alerts" aria-labelledby="front-alerts-title">'
                   '<h2 id="front-alerts-title">Liikenne ja sää</h2>' + notice_rows + '</section>')
    labels = dict(CATEGORY_PAGES)
    desks = []
    for slug, items in sections:
        desks.append(f'<section class="portal-news-section" aria-labelledby="front-section-{slug}">'
                     f'<h2 id="front-section-{slug}"><a href="/categories/{slug}/">{labels[slug]}</a></h2>'
                     f'<div class="portal-news-section__body">{river_row(items[0], featured=True)}'
                     f'<div class="portal-news-section__rows">{"".join(river_row(item) for item in items[1:])}</div></div></section>')
    return (grid + notices + municipality_strip_html() + ''.join(desks) + rail
            + f'<p class="portal-front-archive"><a href="{LATEST_PATH}">Kaikki uutiset aikajärjestyksessä</a></p>')


def article_path(job):
    """Use the first published address even after headline/kind corrections."""
    frozen = slugs.load_frozen_aliases().get('/uutiset/' + job['id'] + '/')
    if frozen:
        return frozen.lstrip('/')
    recorded = getattr(job, 'published_path', None)
    if recorded:
        from .addresses import validate
        return validate(job['id'], recorded)
    prefix = "selittaja-" if _job_kind(job) == "explainer" else ""
    return "uutiset/" + prefix + slugs.article_slug(job["id"], _job_title(job)) + "/"


def _job_kind(job):
    """Read kind from the durable packet, falling back to draft metadata projections."""
    for field in ("packet", "draft"):
        try:
            value = job.get(field)
            if isinstance(value, (str, bytes)):
                value = json.loads(value)
            if isinstance(value, dict) and value.get("kind") == "explainer":
                return "explainer"
        except (ValueError, TypeError, AttributeError):
            continue
    return "article"


def _job_title(job):
    """Best-effort headline for slug derivation; never fails the render."""
    try:
        draft = job["draft"]
        if isinstance(draft, (str, bytes)):
            draft = json.loads(draft)
        if not isinstance(draft, dict):
            # Jobs with a NULL/unparsed draft (e.g. intake that failed before the
            # writer ran) still need a slug; fall back to id-only identity.
            return ""
        return draft.get("title", "") or ""
    except (ValueError, TypeError, KeyError, AttributeError):
        return ""


THEME_SHEETS = ("css/style.css", "css/homepage-polish.css", "css/article.css",
                "css/category.css", "css/category-hero.css", "css/empty-state.css",
                "css/search.css", "css/portal-overhaul.css")
THEME_BUNDLE = "css/portal.bundle.css"


def theme_bundle(static_root):
    """Join only sibling sheets. Relative URLs keep the same CSS base directory."""
    parts = [bundle_io.read_bytes(static_root / name) for name in THEME_SHEETS]
    # File-scoped directives could become invalid or affect neighbouring rules.
    if any(part.startswith(b"\xef\xbb\xbf") or re.search(
            rb"@(?:import|charset|namespace)\b", part, re.I) for part in parts):
        return None
    return b"\n".join(parts)


def asset_url(assets, name):
    """Stable content version: returning browsers must not mix release assets."""
    source = ROOT / ('cutover' if name == 'analytics.js' else 'static') / name
    version = hashlib.sha256(bundle_io.read_bytes(source)).hexdigest()[:12]
    return f'/{assets}/versioned/{version}/{name}' if assets == "mvp-assets" else f'/{assets}/{name}?v={version}'


def page(title, body, canonical_path=None, head_meta="", readability_present=True, canonical=True,
         snapshot=None, active_section=None, article_page=False, technology_populated=False,
         extra_scripts=""):
    """Full public page shell. `canonical_path` alone selects the public build.

    `canonical=False` keeps the public shell (public assets and the consent/privacy
    UI) but drops the canonical link, for a public page that must not claim a URL of
    its own; such a page is served noindex like a private preview, but without the
    private-preview banner and without the private asset paths.
    """
    public = canonical_path is not None
    # Only a page that owns its URL gets a canonical link; public pages that must not
    # claim one (the 404 body) keep the public shell but stay noindex.
    head = (f'<link rel="canonical" href="https://uutistenlukija.fi{esc(canonical_path)}">'
            if public and canonical else '<meta name="robots" content="noindex,nofollow">')
    # Public pages advertise the RSS feed so readers and aggregators can find it.
    if public:
        head += '<link rel="alternate" type="application/rss+xml" title="Uutistenlukija" href="/rss.xml">'
    # `head_meta` carries the description/OG/JSON-LD block for public pages; private
    # previews stay noindex and get none of it.
    if public and canonical:
        head_meta = seo.complete_page_head(head_meta, title, canonical_path, body)
    head += head_meta if public else ""
    assets = "mvp-assets" if public else "assets"
    icon_links = (
        '<link rel="icon" href="/favicon.ico" sizes="any">'
        f'<link rel="icon" type="image/png" sizes="32x32" href="/{assets}/images/favicon-32.png">'
        f'<link rel="apple-touch-icon" sizes="180x180" href="/{assets}/images/apple-touch-icon.png">'
    )
    # This tiny first-party loader reserves the latest rows before the first paint.
    # Its URL depends on code bytes only; publishing a story never changes it.
    if article_page:
        head += f'<script src="{asset_url(assets, story_recommendations.SCRIPT_FILE)}"></script>'

    def brand_images(class_name, loading):
        """Theme-selectable logos with one accessible text alternative."""
        shared = (f'loading="{loading}" decoding="async" width="480" height="94"')
        return (f'<img src="/{assets}/images/logo-compact.webp" alt="Uutistenlukija" '
                f'class="{class_name} theme-logo" {shared}>')

    def footer_brand_image():
        """The footer is always dark, independent of the reader's page theme."""
        return (f'<img src="/{assets}/images/logo-compact.webp" alt="Uutistenlukija" '
                f'class="site-footer-brand__image" loading="lazy" decoding="async" '
                f'width="480" height="94">')
    # Keep the separately reconciled compatibility layer and optional reading
    # rules last. Private previews continue to use individual source sheets.
    bundle = theme_bundle(ROOT / "static") if public else None
    if bundle is not None:
        version = hashlib.sha256(bundle).hexdigest()[:12]
        style_links = f'<link rel="stylesheet" href="/{assets}/versioned/{version}/{THEME_BUNDLE}">'
    else:
        style_links = "".join(f'<link rel="stylesheet" href="{asset_url(assets, name)}">'
                              for name in THEME_SHEETS)
    style_links += f'<link rel="stylesheet" href="{asset_url(assets, "style.css")}">'
    if readability_present:
        style_links += f'<link rel="stylesheet" href="{asset_url(assets, "style-readability.css")}">'
    guide_surface = ((canonical_path or '').startswith('/oppaat/')
                     or canonical_path == OMA_KUNTA_PATH
                     or 'class="story single-article guide-page"' in body)
    guide_script = ''
    if guide_surface:
        # Keep the three shared stylesheets and article asset hashes intact.
        style_links += '<style data-reader-module="guide-layout">' + bundle_io.read_text(ROOT / 'static/guide-dates.css') + '</style>'
        guide_script = '<script data-reader-module="guide-print">' + bundle_io.read_text(ROOT / 'static/guide-print.js') + '</script>'
    banner = "" if public else '<div class="preview">Yksityinen esikatselu · ei julkaistu</div>'
    consent = (bundle_io.read_text(ROOT / "static/consent.html") if public else "")
    if public:
        for name in ('analytics.js', 'consent.js'):
            consent = consent.replace(f'/{assets}/{name}', asset_url(assets, name))
    # Public pages link their privacy notice and RSS feed; the private preview has
    # neither, so it must not advertise pages that were never published.
    if public:
        footer_tagline = 'Uutistenlukija.'
        footer_columns = ('<div class="site-footer-col"><h3>Uutiset</h3><ul class="site-footer-links">'
                          f'<li><a href="{LATEST_PATH}">Tuoreimmat uutiset</a></li>'
                          '<li><a href="/categories/kotimaa/">Kotimaa</a></li>'
                          '<li><a href="/categories/ulkomaat/">Ulkomaat</a></li>'
                          '<li><a href="/categories/talous/">Talous</a></li></ul></div>'
                          '<div class="site-footer-col"><h3>Palvelu</h3><ul class="site-footer-links">'
                          f'<li><a href="{OPPAAT_PATH}">Oppaat</a></li>'
                          f'<li><a href="{TANAAN_PATH}">Tänään</a></li>'
                          f'<li><a href="{OMA_KUNTA_PATH}">Oma kunta</a></li>'
                          f'<li><a href="{SEURAA_PATH}">Seuraa</a></li>'
                          f'<li><a href="{ABOUT_PATH}">Tietoa Uutistenlukijasta</a></li>'
                          f'<li><a href="{CORRECTIONS_PATH}">Korjausperiaatteet</a></li>'
                          f'<li><a href="{CORRECTIONS_PATH}#ilmoita">Ilmoita virheestä</a></li>'
                          f'<li><a href="{SOURCES_PATH}">Lähteet ja tuotantotapa</a></li>'
                          f'<li><a href="{EARNINGS_METHOD_PATH}">Tulosuutisten menetelmä</a></li>'
                          f'<li><a href="{PRIVACY_PATH}">Tietosuoja</a></li>'
                          '<li><a href="/rss.xml">RSS-syöte</a></li></ul>'
                          '<p class="site-footer-weather-source">Sääennuste: '
                          '<a href="https://api.met.no/weatherapi/locationforecast/2.0/documentation">MET Norway</a> '
                          '(<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>). '
                          'Lämpötila on pyöristetty.</p>'
                          '<button class="site-footer-consent-button" id="consent-settings" '
                          'data-consent-settings type="button">Evästeasetukset</button></div>')
    else:
        footer_tagline = "Tämä paikallinen versio on tarkastelua varten."
        footer_columns = ('<div class="site-footer-col"><h3>Toimitus</h3>'
                          '<p>Lähteet ja toimitus julkaistaan sivuston mukana.</p></div>'
                          '<div class="site-footer-col"><h3>Tietoa</h3>'
                          '<p>Tietosuoja ja RSS-syöte julkaistaan sivuston mukana.</p></div>')
    # The public brand links home; the private preview must not advertise a published
    # destination it does not have, so there the brand is plain text.
    footer_brand = (f'<a class="site-footer-brand" href="/" aria-label="Uutistenlukija etusivulle">'
                    f'{footer_brand_image()}</a>' if public else
                    '<div class="site-footer-brand"><h2>Uutistenlukija</h2></div>')
    labels_by_slug = dict(CATEGORY_PAGES)
    nav_items = (("/", "Etusivu"),) + tuple(
        (f"/categories/{slug}/", labels_by_slug[slug]) for slug in PRIMARY_CATEGORY_SLUGS
    ) + ((OPPAAT_PATH, "Oppaat"), (LATEST_PATH, "Tuoreimmat"),
         (TANAAN_PATH, "Tänään"), (OMA_KUNTA_PATH, "Oma kunta"))
    nav_link_items = []
    current_section = active_section or canonical_path
    if current_section and current_section.startswith(OPPAAT_PATH):
        current_section = OPPAAT_PATH
    for href, label in nav_items:
        aria_current = ' aria-current="page"' if current_section == href else ""
        nav_link_items.append(f'<li><a href="{href}"{aria_current}>{esc(label)}</a></li>')
    nav_links = "".join(nav_link_items)
    section_links = []
    for slug, label in CATEGORY_PAGES:
        if public and slug == "teknologia" and not technology_populated:
            continue
        href = f"/categories/{slug}/"
        aria_current = ' aria-current="page"' if current_section == href else ""
        section_links.append(f'<li><a href="{href}"{aria_current}>{esc(label)}</a></li>')
    theme_icons = ('<svg class="theme-icon theme-icon--dark" xmlns="http://www.w3.org/2000/svg" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/></svg>'
                   '<svg class="theme-icon theme-icon--light" xmlns="http://www.w3.org/2000/svg" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')
    theme_button = (f'<button id="theme-toggle" data-theme-toggle="header" class="portal-icon-button theme-toggle-btn" type="button" aria-label="Tumma teema" aria-pressed="false">{theme_icons}</button>')
    menu_theme_button = (f'<button id="theme-toggle-menu" data-theme-toggle="menu" class="theme-toggle-btn" type="button" aria-label="Tumma teema" aria-pressed="false">{theme_icons}<span>Vaihda teema</span></button>')
    def menu_link(href, label):
        active = ' aria-current="page"' if current_section == href else ''
        return f'<li><a href="{href}"{active}>{label}</a></li>'
    full_menu = ('<div class="menu-directory" aria-label="Koko valikko">'
                 '<div class="menu-directory__head"><strong>Valikko</strong>'
                 '<button id="menu-close" class="menu-close" type="button">Sulje valikko</button></div>'
                 '<div class="menu-directory__group"><p class="menu-directory__title">Osastot</p><ul>'
                 + "".join(section_links) + menu_link(OPPAAT_PATH, "Oppaat") + '</ul></div>'
                 '<div class="menu-directory__group"><p class="menu-directory__title">Palvelu</p><ul>'
                 + ''.join(menu_link(href, label) for href, label in (
                     (LATEST_PATH, "Tuoreimmat"), (TANAAN_PATH, "Tänään"), (OMA_KUNTA_PATH, "Oma kunta"),
                     (SEURAA_PATH, "Seuraa"), (ABOUT_PATH, "Tietoa Uutistenlukijasta"),
                     (CORRECTIONS_PATH, "Korjausperiaatteet"), (SOURCES_PATH, "Lähteet ja tuotantotapa"))) + '</ul></div>'
                 '<div class="menu-directory__group"><p class="menu-directory__title">Asetukset</p><ul>'
                 f'<li class="theme-menu-item">{menu_theme_button}</li>'
                 + ('<li><button class="menu-consent-settings" data-consent-settings type="button">Evästeasetukset</button></li>' if public else '')
                 + '</ul></div></div>')
    if public:
        search_form_extra = ' data-first-party-action="/haku/"'
        search_label = "Hae julkaistuista uutisista, oppaista ja palveluista"
        search_placeholder = "Hae sivustolta"
        search_submit_label = "Hae sivustolta"
        search_script = f'<script src="{asset_url(assets, "search.js")}" defer></script>'
    else:
        search_form_extra = ""
        search_label = "Hae sivustolta Googlesta"
        search_placeholder = "Hae sivustolta Googlesta"
        search_submit_label = "Hae Googlesta"
        search_script = ""
    if 'id="front-municipality"' in body:
        if not public:
            body = body.replace('/mvp-assets/oma-kunta.json', '/assets/oma-kunta.json').replace('/mvp-assets/header-data.json', '/assets/header-data.json')
        extra_scripts += f'<script src="{asset_url(assets, "frontpage.js")}" defer></script>'
    title_for_head = (seo.meta_title(title, 59 - len(" · Uutistenlukija"))
                      if canonical_path and canonical_path.startswith(OPPAAT_PATH) and canonical_path != OPPAAT_PATH
                      else title)

    return f'''<!doctype html>
<html lang="fi"{' class="reader-page"' if article_page else ""}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="p:domain_verify" content="a2d575667319dc275a10ee095a79b376">
<meta name="msvalidate.01" content="56013CE1805BED2AD3E5755AE14A4D84">
{head}<title>{esc(title_for_head)} · Uutistenlukija</title>
<script id="initial-theme">(function(){{var t;try{{t=localStorage.getItem("uutistenlukija-theme")}}catch(e){{}}if(t!=="dark"&&t!=="light")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t;document.documentElement.style.colorScheme=t}})()</script>

{icon_links}{style_links}</head><body{' class="reader-page"' if article_page else ""}>
<a class="skip skip-to-content" href="#sisalto">Siirry sisältöön</a>
{banner}
<header class="site-header" role="banner">
<div class="portal-masthead">
<a class="portal-logo" href="/" aria-label="Uutistenlukija etusivulle">{brand_images("portal-logo__image", "eager")}</a>
<div id="header-search" class="portal-search portal-search--wide site-search site-search--collapsed">
<button id="header-search-toggle" class="portal-icon-button search-toggle-btn" type="button" aria-label="Avaa haku" aria-expanded="false" aria-controls="header-search-form"><svg class="search-icon--open" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4.2-4.2"/></svg><svg class="search-icon--close" viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.1" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg><span class="visually-hidden">Haku</span></button>
<form id="header-search-form" class="site-search__form" action="{esc(SEARCH_ACTION)}" method="get" role="search" aria-label="Hae sivustolta"{search_form_extra}>
<label class="site-search__label" for="header-search-input">{esc(search_label)}</label>
<input id="header-search-input" class="site-search__input" type="search" name="q" placeholder="{esc(search_placeholder)}" autocomplete="off" maxlength="200">
<input type="hidden" name="sitesearch" value="{esc(SEARCH_SITE)}">
<button class="site-search__submit" type="submit" aria-label="{esc(search_submit_label)}"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4.2-4.2"/></svg></button>
</form>
</div>
<div class="portal-actions" aria-label="Pikatoiminnot">
{frontpage.weather(assets=assets)}
{theme_button}
<button id="hamburger" class="portal-icon-button hamburger-btn" type="button" aria-label="Avaa valikko" aria-expanded="false" aria-controls="main-nav-menu"><svg class="portal-menu-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg><span class="portal-mobile-label">Valikko</span></button>
</div>
</div>
<nav class="main-nav" id="main-nav-menu" aria-label="Päävalikko"><ul class="main-nav__primary">{nav_links}</ul>{full_menu}</nav>
</header>
<main class="container" id="sisalto" tabindex="-1">{body}</main>
<footer class="site-footer" role="contentinfo" aria-label="Sivuston alatunniste">
<div class="container">
<div class="site-footer-grid">
<div class="site-footer-col site-footer-brand-col">{footer_brand}<p class="site-footer-slogan">Selkeä suomenkielinen uutispalvelu.</p></div>
{footer_columns}
</div>
</div>
<div class="site-footer-copyright"><div class="container"><p>{footer_tagline}</p></div></div>
</footer>
{consent}
<script src="{asset_url(assets, 'header.js')}" defer></script>
<script src="{asset_url(assets, 'portal.js')}" defer></script>
{search_script}{extra_scripts}{guide_script}
</body></html>'''


# Search forms retain this literal, site-scoped Google action as their no-JavaScript
# fallback. Public-page JavaScript progressively redirects those forms to /haku/.
# The missing-page form uses the public first-party search route.

SEARCH_ACTION = "https://www.google.com/search"
SEARCH_SITE = "uutistenlukija.fi"
SEARCH_PATH = "/haku/"
SEARCH_INDEX_PATH = "/assets/search-index.json"
# Callers may name the archive listing the old link most plausibly belonged to. Only the
# exact paths the renderer itself writes are accepted, so nothing else can be linked.
ARCHIVE_PATH_RE = re.compile(r"/(?:tuoreimmat/)?sivu/([0-9]+)/\Z")


def archive_page_path(archive_path="/"):
    """The caller-supplied listing path if it is a real page, else the homepage.

    Only "/", "/sivu/<n>/" and "/tuoreimmat/sivu/<n>/" with n >= 2 and no leading zero are pages the
    renderer writes; anything else is a bug in the caller and is rejected instead of
    being rendered as a link readers cannot use.
    """
    value = "/" if archive_path is None else archive_path
    if isinstance(value, str) and value == "/":
        return value
    match = ARCHIVE_PATH_RE.fullmatch(value) if isinstance(value, str) else None
    if match and match.group(1)[0] != "0" and int(match.group(1)) >= 2:
        return value
    raise ValueError(f"Invalid archive path: {archive_path!r}")


def search_form_html():
    """Use the site's own search, including when JavaScript is unavailable here."""

    return ('<form id="missing-search-form" class="search search-box" action="/haku/" method="get" role="search" aria-label="Etsi uutisia">'
            '<label for="missing-search-input">Hae sivustolta</label><div class="search-box__controls">'
            '<input type="search" id="missing-search-input" name="q" placeholder="Etsi uutisia" maxlength="200">'
            '<button class="search-box__submit" type="submit">Hae</button></div></form>')


def guide_directory_group(item):
    if item.current:
        return "current"
    return "year" if item.path in {"/oppaat/sahkokatko/", "/oppaat/palovaroittimen-tarkistus/"} else "archive"


def guide_directory_entries(catalogue):
    groups = {"current": 0, "year": 1, "archive": 2}
    return sorted(catalogue.values(), key=lambda item: groups[guide_directory_group(item)])


def search_service_rows(catalogue):
    if catalogue is None:
        return []
    rows = [entry.search_row() for entry in guide_directory_entries(catalogue)]
    for path, title, summary in (
        ("/oma-kunta/", "Oma kunta", "Kunnallisvero, paikallisuutiset, sää ja oman kunnan palvelut."),
        ("/tanaan/", "Tänään", "Päivän uutiset, kalenteri, sääennuste, valuuttakurssit ja junaliikenne."),
    ):
        rows.append(dict(path=path, title=title, summary=summary, current=True, places=[]))
    for town in kunnallisvero.load_data():
        name = town["kunta"]
        rows.append(dict(path="/oma-kunta/#" + oma_kunta.municipality_slug(name),
                         title=name + " – Oma kunta", summary="Kunnallisvero, sää ja paikallisuutiset.",
                         current=True, places=[name]))
    return rows


def search_page_body(catalogue=None):
    """The HTML, independent of the fetched index, authorizes exact service paths."""
    allowed_paths = " ".join(row["path"] for row in search_service_rows(catalogue))
    return (f'<section class="portal-list-page search-page" aria-labelledby="search-title">'
            '<header class="portal-list-header"><p class="portal-list-header__eyebrow">Haku</p>'
            '<div class="portal-list-header__title"><h1 id="search-title">Hae uutisia, oppaita ja palveluita</h1></div>'
            '</header>'
            f'<form id="search-page-form" class="search search-box" action="{esc(SEARCH_ACTION)}" '
            'method="get" role="search" aria-label="Hae sivustolta" '
            'data-first-party-action="/haku/">'
            '<label for="search-input">Hakusanat</label><div class="search-box__controls">'
            '<input id="search-input" type="search" name="q" autocomplete="off" maxlength="200" '
            'placeholder="Hae sivustolta">'
            f'<input type="hidden" name="sitesearch" value="{esc(SEARCH_SITE)}">'
            '<button class="search-box__submit" type="submit">Hae</button></div>'
            '</form>'
            '<p id="search-count" class="search-count" role="status" aria-live="polite">'
            'Kirjoita hakusana.</p><ol id="search-results" class="search-results" '
            f'data-service-paths="{esc(allowed_paths)}"></ol>'
            '<button id="search-more" class="oma-kunta-btn" type="button" hidden>Näytä lisää</button>'
            '<nav class="search-recovery" aria-label="Muita reittejä"><h2>Jatka selaamista</h2>'
            '<p>Jos haku ei onnistu, löydät sisällöt myös näistä:</p><ul>'
            '<li><a href="/oppaat/">Arjen oppaat</a></li><li><a href="/tuoreimmat/">Uusimmat uutiset</a></li>'
            '<li><a href="/oma-kunta/">Oma kunta</a></li><li><a href="/tanaan/">Tänään</a></li></ul>'
            '<noscript><p>JavaScript ei ole käytössä. Lomakkeella voit hakea Googlesta tai valita linkin alta.</p></noscript>'
            '</nav></section>')


def search_index_json(listing_items, catalogue=None):
    """Keep services within the client cap. Articles retain their four-field schema."""
    rows = search_service_rows(catalogue)
    for job, draft, link, *_rest in listing_items:
        published, _visible = semantic_datetime(job["created_at"])
        rows.append({
            "title": draft["title"],
            "summary": (alert_label(job) + " · " if alert_label(job) else "") + draft["summary"],
            "path": link,
            "published": published,
        })
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n"


def render_search_surface(output_dir, listing_items, snapshot=None, catalogue=None, *, shell=page):
    """Write the noindex page and the matching article and service projection."""
    output_dir = Path(output_dir)
    atomic_write(output_dir / "haku/index.html",
                 shell("Hae sivustolta", search_page_body(catalogue), SEARCH_PATH,
                      canonical=False, snapshot=snapshot))
    atomic_write(output_dir / SEARCH_INDEX_PATH.lstrip("/"),
                 search_index_json(listing_items, catalogue))


def missing_page(archive_path="/", *, technology_populated=False):
    """Public 404 body for URLs this site no longer serves.

    The copy says plainly that the page is missing and the old link may be stale, then
    points at routes that do exist: the newest listing, the caller-named archive page
    when there is one, and the site search, guides and sections. It renders through the ordinary
    public page shell, so the assets and consent/privacy UI are the same as every other
    public page.
    """
    archive = archive_page_path(archive_path)
    if archive == "/":
        archive_link = ""
        destinations = "uusimmat uutiset ja haku"
    else:
        number = esc(archive.split("/")[-2])
        archive_link = f'<li><a href="{esc(archive)}">Arkiston sivu {number}</a></li>'
        destinations = "uusimmat uutiset, arkiston sivu {0} ja haku".format(number)
    latest_section = ('<section><h2>Uusimmat uutiset</h2><ol id="missing-latest" class="search-results"></ol><p><a href="/tuoreimmat/">Kaikki uusimmat uutiset</a></p></section>')
    body = f'''<section class="portal-list-page intro missing"><h1>Sivua ei löytynyt</h1>
<p>Tätä osoitetta ei löytynyt. Vanha linkki voi viitata sisältöön, jota ei enää julkaista.</p>
<p>Voit jatkaa täältä: {destinations}.</p>
<ul class="missing-links"><li><a href="/">Siirry uusimpiin uutisiin</a></li>{archive_link}</ul>
{search_form_html()}
{latest_section}<nav aria-label="Löydä sisältöä"><h2>Oppaat ja osastot</h2><ul>
<li><a href="/oppaat/">Arjen oppaat</a></li><li><a href="/oppaat/verokortti-2027/">Verokortti 2027</a></li>
<li><a href="/oppaat/sahkokatko/">Sähkökatko</a></li><li><a href="/oma-kunta/">Oma kunta</a></li>
<li><a href="/tanaan/">Tänään</a></li><li><a href="/categories/kotimaa/">Kotimaa</a></li>
<li><a href="/categories/talous/">Talous</a></li><li><a href="/categories/ulkomaat/">Ulkomaat</a></li>
<li><a href="/categories/kulttuuri/">Kulttuuri</a></li><li><a href="/categories/tiede/">Tiede</a></li>
<li><a href="/categories/urheilu/">Urheilu</a></li></ul></nav></section>'''
    return page("Sivua ei löytynyt", body, "/404.html", canonical=False,
                technology_populated=technology_populated)


def render_paginated_archive(output_dir, base_path, items, heading, page_title, note,
                             empty_text, public, snapshot=None, active_section=None,
                             recovery_html="", *, shell=page, rss_href=None, rss_title=None, renditions=None,
                             preserve_candidates=False):
    """Write one finite category/latest archive and remove only retired page children."""
    # Call the shared path validator before deriving a filesystem location. These
    # values are renderer-owned constants, but keeping the boundary explicit makes
    # it impossible for a future caller to turn a URL into path traversal.
    paginated_listing_path(base_path, 1)
    if not re.fullmatch(r"/(?:[a-z0-9-]+/)+", base_path):
        raise ValueError("Invalid archive base path")
    output_dir = Path(output_dir)
    archive_root = output_dir.joinpath(*base_path.strip("/").split("/"))
    pages = archive_pages(items)
    page_count = len(pages)
    prune_stale_paginated_children(archive_root / "sivu", page_count)
    if public:
        aliases = output_dir / "mvp-assets/archive-pages.json"
        counts = json.loads(bundle_io.read_text(aliases)) if aliases.exists() else {}
        counts[base_path] = paginated_listing_path(base_path, 2 if page_count > 1 else 1)
        atomic_write(aliases, json.dumps(counts, ensure_ascii=False, sort_keys=True) + "\n")
    rss_alt = (f'<link rel="alternate" type="application/rss+xml" title="{esc(rss_title)}" '
               f'href="{esc(rss_href)}">' if public and rss_href and rss_title else "")
    for page_number, page_items in enumerate(pages, 1):
        path = paginated_listing_path(base_path, page_number)
        title = page_title if page_number == 1 else f"{page_title} – sivu {page_number}"
        body = category_page_body(
            heading, note, page_items, empty_text,
            page_number=page_number, page_count=page_count, base_path=base_path,
            total_count=len(items), recovery_html=recovery_html,
            rss_href=rss_href if public else None,
            candidates={item[2]: renditions.candidates(item[5], item[6], "portal-feed-item__thumb")
                        for item in page_items} if renditions else None,
        )
        head_meta = (homepage_head_meta(
            page_items, path=path, page_title=title,
            start_position=(page_number - 1) * PAGE_SIZE + 1,
            description=seo.meta_description(f"{heading} – {note} Selaa uutisarkistoa ja lue uutisten alkuperäiset lähteet Uutistenlukijassa."),
        ) + rss_alt if public else "")
        relative = (archive_root / "index.html" if page_number == 1
                    else archive_root / "sivu" / str(page_number) / "index.html")
        write_page(relative, shell(
            title, body, path if public else None, head_meta=head_meta,
            snapshot=snapshot, active_section=active_section,
        ), preserve_candidates)
    return page_count


def _rss_xml(title, link, description, self_url, items):
    feed_items = []
    for job, draft, _link, _date, _fixture, _image, _image_url in items:
        item_link = "https://uutistenlukija.fi/" + article_path(job)
        cat = category_display(draft.get("category"))
        cat_xml = f"<category>{esc(cat)}</category>" if cat else ""
        feed_items.append(
            '<item><title>' + esc(draft["title"]) + '</title><link>' + esc(item_link) +
            '</link><guid isPermaLink="true">' + esc(item_link) + '</guid><pubDate>' +
            format_datetime(timestamp(job["created_at"])) + '</pubDate>' + cat_xml +
            '<description>' + esc(draft["summary"]) + '</description></item>')
    last_build = (f'<lastBuildDate>{format_datetime(timestamp(items[0][0]["created_at"]))}</lastBuildDate>'
                  if items else "")
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0">'
            '<channel xmlns:atom="http://www.w3.org/2005/Atom">'
            f'<title>{esc(title)}</title><link>{esc(link)}</link>'
            f'<description>{esc(description)}</description><language>fi</language>'
            f'<atom:link href="{esc(self_url)}" rel="self" type="application/rss+xml"/>'
            + last_build + "".join(feed_items) + '</channel></rss>')


def build_train_page(output_dir, state_dir, public, snapshot, links, *, shell=page):
    """Use the date of the rendered Dataset, never the fetch clock or a second state read."""
    data_day = None

    def with_reports(title, body, *args, **kwargs):
        nonlocal data_day
        meta = kwargs.get("head_meta", "")
        match = re.search(r'"temporalCoverage"\s*:\s*"(\d{4}-\d{2}-\d{2})"', meta)
        if match:
            data_day = CalendarDate.fromisoformat(match[1])
        if links:
            rows = "".join(f'<li><a href="{esc(path)}">{esc(name)}</a></li>' for path, name in links)
            body += ('<nav class="empty-recovery" aria-label="Junaliikenteen uutiset">'
                     f'<h2>Lue myös</h2><ul>{rows}</ul></nav>')
        return shell(title, body, *args, **kwargs)

    built = junavahti.build(output_dir, state_dir, with_reports, public, snapshot)
    if built and (output_dir / junavahti.PATH.strip("/") / "index.html").is_file():
        if isinstance(built, str) and built != (data_day.isoformat() if data_day else None):
            raise ValueError("Junavahti data day differs from its public Dataset")
        return data_day
    return None


def guide_directory_html(catalogue, note):
    """The count covers standalone destinations only. Archive stories are a separate feed."""
    body = ('<div class="portal-list-page"><header class="portal-list-header"><h1>Oppaat</h1>'
            f'<p>{esc(note)}</p><p class="archive-count">Oppaita ja palveluita yhteensä {len(catalogue)}</p>'
            '</header>')
    for group, label in (("current", "Ajankohtaiset oppaat ja palvelut"),
                         ("year", "Ympäri vuoden"), ("archive", "Arkisto ja tulevat oppaat")):
        rows = []
        for item in catalogue.values():
            item_group = guide_directory_group(item)
            if item_group == group:
                rows.append(f'<li><a href="{esc(item.path)}">{esc(item.name)}</a></li>')
        if rows:
            body += (f'<nav class="empty-recovery guide-directory" aria-label="{label}"><h2>{label}</h2>'
                     f'<ul>{"".join(rows)}</ul></nav>')
    return body + "</div>"


@bundle_io.cached_reads
def render_site(store, output_dir, state_dir=None, public=False, include_ids=None, verify_policy_ids=None, snapshot=None, correction_version=None):
    if public:
        index_policy.verify_policy()
    jobs = [j for j in store.articles() if include_ids is None or j["id"] in include_ids]
    from .store import Store
    import sqlite3
    if public and isinstance(getattr(store, "db", None), sqlite3.Connection):
        address_store = store if isinstance(store, Store) else Store(store.db, state_dir)
        with store.db:
            for job in jobs:
                address_store.record_address(job)
        jobs = [address_store.bind_address(job) for job in jobs]
    assets = "mvp-assets" if public else "assets"
    # Re-check stored decisions before writing any page; source-derived HTML is always escaped.
    articles = []
    from . import road_status
    road_clock = ClockDateTime.now(timezone.utc)
    resolved_roads = set()
    from . import source_amendment
    if public:
        source_amendment.check_predecessors(store, jobs)
    corrections = source_amendment.projections(store, state_dir, correction_version)
    amendments = {}
    from .release_contract import AMENDMENT_RELEASE, check_article, media
    for job in jobs:
        packet, draft, review = (json.loads(job[k]) for k in ("packet", "draft", "review"))
        if job["id"] in corrections:
            record = corrections[job["id"]]
            view = record["view"]
            if (digest(job) != view["evidence"]["job_sha256"] or
                    view["route"] != "/" + article_path(job)):
                raise ValueError("Correction predecessor changed during render")
            # Leave job.draft alone. Every route helper sees the predecessor title.
            draft, review = view["draft"], record["review"]
            packet = dict(view["packet"], article_status=source_amendment.notice(record))
        elif packet.get("schema") == AMENDMENT_RELEASE:
            # The composite remains the authentication object. Only this local view is
            # shaped like an ordinary packet for established rendering/scoring helpers.
            binding = media(packet, draft, policy_gate=True)
            envelope = packet["final_review_input"]["source_packet"]
            metadata = binding["amendment"]["public_metadata"]
            predecessor = envelope["preparation"]["predecessor"]["job"]
            predecessor_link = "/" + article_path(predecessor)
            current_link = "/" + article_path(job)
            if (job["id"] != binding["amendment"]["job_id"] or
                    job["id"] != predecessor["id"] or
                    job["created_at"] != predecessor["created_at"] or
                    metadata.get("datePublished") != predecessor["created_at"] or
                    metadata.get("canonical") != SITE_URL.rstrip("/") + predecessor_link or
                    current_link != predecessor_link):
                raise ValueError("Amendment predecessor/public identity mismatch")
            notice = metadata.get("notice")
            if (not isinstance(notice, dict) or
                    notice.get("at") != metadata.get("dateModified")):
                raise ValueError("Amendment notice/dateModified mismatch")
            sources = []
            for citation in envelope["preparation"]["citations"]:
                source = deepcopy(citation["capture_source"])
                source["id"] = citation["id"]
                sources.append(source)
            render_packet = {
                "sources": sources,
                "image": deepcopy(envelope["final_image"]),
                "article_status": deepcopy(notice),
            }
            validate_draft(draft, render_packet)
            if review != packet["final_review_result"]["review"]:
                raise ValueError("Amendment row review differs from combined review")
            amendments[job["id"]] = (packet, metadata["canonical"])
            packet = render_packet
        else:
            # Amendment-shaped packets never fall through as ordinary records when
            # their required marker is missing or unsupported.
            if any(key in packet for key in ("preparation_json", "capture_json",
                                             "final_review_input", "final_review_result",
                                             "version")):
                media(packet, draft)
            validate_draft(draft, packet)
            if public:
                # The policy gate is a PUBLISH-time check: it binds a packet to the policy in force
                # when it is released, via an exact policy digest. Re-running it for articles that
                # were already released against an earlier policy would fail every historical page,
                # so adding a source would brick the whole archive and block all future publishing.
                # verify_policy_ids names the articles being published now; those get the full gate.
                # Everything else is already bound to its captured bytes by verify_intake at release
                # time, and is re-checked structurally by validate_draft above.
                if verify_policy_ids is None or job["id"] in verify_policy_ids:
                    media(packet, draft)
                else:
                    media(packet, draft, policy_gate=False)
        if public and not display_image(draft.get('image')):
            if 'publication_variant' not in draft:
                raise ValueError('Published article requires a reviewed relevant image')
            reviewed_packet = corrections[job['id']]['view']['packet'] if job['id'] in corrections else packet
            text_only.validate_variant(reviewed_packet, draft)
            if job['id'] != digest(packet['story_key']):
                raise ValueError('Text-only story identity changed')
        validate_review(review, draft)
        if not review["approved"]:
            raise ValueError("Unapproved record cannot be rendered")
        traffic_notice = road_status.notice(packet, snapshot, job['created_at'], road_clock)
        if traffic_notice:
            resolved_roads.add(job['id'])
            old_status = packet.get('article_status')
            if not old_status or timestamp(old_status['at']) < timestamp(traffic_notice['at']):
                packet = dict(packet, article_status=traffic_notice)
        articles.append((job, packet, draft, review))
    validate_round1_related_text_pins(articles)
    # Keep the manually curated guide references in their existing order.
    guide_order = {row[0]["id"]: i for i, row in enumerate(articles)
                   if row[0]["id"] in GUIDES_JOB_IDS}
    # ISO strings with different UTC offsets do not sort by instant.
    articles.sort(key=lambda item: timestamp(item[0]["created_at"]), reverse=True)
    # Listing cards are collected while the article pages are written, then split into
    # pages of at most PAGE_SIZE stories. Page 1 promotes one lead
    # (the lead counts toward that page's 30); later pages need no promoted lead.
    listing_items = []
    output_dir = Path(output_dir)
    # Article continuations look strictly backwards from their publication time.
    related_for = {}
    duplicate_ids = duplicate_story_ids(articles)
    eligible = []
    for row in articles:
        status = row[1].get("article_status")
        if row[0]["id"] not in duplicate_ids | resolved_roads and not (isinstance(status, dict) and status.get("kind") == "withdrawn"):
            eligible.append(row)
    # Bind this render's directory to the same visible rows used by the desk.
    technology_populated = any(category_page_slug(draft.get("category")) == "teknologia"
                               for _, _, draft, _ in eligible)
    shell = partial(page, technology_populated=technology_populated)
    subjects = {job["id"]: continuations.subject(packet, draft)
                for job, packet, draft, _review in articles}
    guide_now = ClockDateTime.now(timezone.utc)
    from . import current_facts
    facts_content = current_facts.content(snapshot, guide_now)
    if facts_content is not None:
        atomic_write(output_dir / current_facts.FILE, facts_content)
    elif (output_dir / current_facts.FILE).is_file():
        (output_dir / current_facts.FILE).unlink()
    guides = utility_guides.guides(guide_now)
    events = {guide["path"]: utility_guides.guide_events(guide) for guide in guides}
    for guide in guides:
        llms_exports.remember_legacy_events(guide, events[guide["path"]])
    reports = continuations.recent_reports(eligible, subjects, guide_now, article_path)
    train_day = build_train_page(output_dir, state_dir, public, snapshot, continuations.report_links(reports, "rail"),
                                 shell=shell)
    catalogue = services.catalogue(guide_now, guides, events, train_day)
    current = services.current(catalogue)
    for job, packet, draft, _review in articles:
        # Use the historical pool rather than today's listing deduplication: a
        # newer duplicate must not evict an older article's chosen destination.
        excluded = {target for origin, target in _REVIEWED_RELATED_EXCLUSIONS if origin == job["id"]}
        scored = story_recommendations.rank(job, packet, draft, articles, subjects, story_title_key, excluded)
        related_for[job["id"]] = [(candidate_job, candidate_draft)
                                  for _score, _position, candidate_job, candidate_draft in scored[:3]]
    # Resolve each original once; the bounded queue only writes derived files
    # into this release, never to the media archive. Its ordering is stable.
    image_items = []
    for job, packet, draft, review in articles:
        image = display_image(draft.get("image"))
        url = resolved_image_url(image, state_dir, output_dir, assets) if image else None
        if image:
            image = rendered_image_dimensions(image, url, output_dir)
        queued_job = dict(job, _responsive_new=(job.get("status") == "approved" or
                          verify_policy_ids is not None and job["id"] in verify_policy_ids))
        image_items.append((queued_job, draft, "/" + article_path(job), "", "", image, url))
    if public:
        atomic_write(output_dir / "mvp-assets/archive-pages.json", "{}\n")
    renditions = responsive.Renditions(output_dir, atomic_write, responsive.release_token(store)) if public else None
    if renditions:
        visible_ids = {row[0]["id"] for row in eligible}
        visible = [item for item in image_items if item[0]["id"] in visible_ids]
        edition_preview = editions.choose(eligible, guide_now, PAGE_SIZE)
        front_slice = edition_preview.order(visible[:PAGE_SIZE])
        front_lead, front_latest, _, front_sections = homepage_inventory(front_slice, visible, edition_preview, guide_now)
        features = [items[0] for _, items in front_sections]
        for item in features + front_latest + front_slice:
            item[0]["_responsive_feature"] = True
        priority = ([front_lead] if front_lead else [])
        priority += [item for item in visible if item[0]["_responsive_new"]]
        priority += front_latest + features + front_slice
        for slug, _ in CATEGORY_PAGES:
            priority += [item for item in visible if category_page_slug(item[1].get("category")) == slug][:PAGE_SIZE]
        renditions.prepare(priority + visible)
    originals = {item[2]: (item[5], item[6]) for item in image_items}
    for job, packet, draft, review in articles:
        link = "/" + article_path(job)
        _machine_date, date = semantic_datetime(job["created_at"])
        fixture = '<p class="fixture">Testiaineisto: keksitty uutinen, ei oikea julkaisu.</p>' if packet.get("fixture") else ""
        explainer = packet.get("kind") == "explainer"
        paragraphs = article_paragraphs_html(link, packet, draft)
        from .explainers import cited_sources
        visible_sources = cited_sources(packet, draft)
        source_list = source_list_html(packet["sources"], draft)
        reuse_rights = reuse_rights_html(visible_sources, correction=job["id"] in corrections)
        image, image_url = originals[link]

        # Public text-only articles have neither a placeholder nor a preview note.
        # Amendment markup is also an exact historical verification contract.
        prioritize = public and job["id"] not in amendments and job["id"] not in corrections
        figure = article_hero_figure(image, image_url, prioritize=prioritize,
                                     candidates=renditions.candidates(image, image_url, "hero")
                                     if renditions and job["id"] not in amendments and job["id"] not in corrections else ()) if image else ""
        image_note = "" if image or public or "publication_variant" in draft else '<p class="image-note">Ei kuvaa: tekstiversion yksityinen esikatselu.</p>'
        image_rights = image_rights_html(image)
        picks = reviewed_related_picks(job, related_for[job["id"]])
        related_items = ""
        if picks:
            related_items = "".join(related_story_html(
                j, {**d, "image": None} if "publication_variant" in draft else d,
                state_dir, output_dir, assets, renditions=renditions,
                resolved_image=originals.get("/" + article_path(j))) for j, d in picks)
        related_html = ('<section class="related">'
                        + (f'<h2>Lue seuraavaksi</h2><ul>{related_items}</ul>' if picks else "")
                        + latest_stories_html(assets) + '</section>')
        breadcrumb = (f'<nav class="article-breadcrumb" aria-label="Murupolku"><ol>'
                      f'<li><a href="/">Etusivu</a></li>'
                      f'<li aria-current="page"><a href="{esc(category_route(draft["category"]))}">'
                      f'{esc(category_display(draft["category"]))}</a></li></ol></nav>')
        status_data = packet.get("article_status")
        status = article_status_html(status_data)
        withdrawn = isinstance(status_data, dict) and status_data.get("kind") == "withdrawn"
        if status_data is not None and timestamp(status_data["at"]) < timestamp(job["created_at"]):
            raise ValueError("Article status cannot predate publication")
        if status_data is not None and timestamp(status_data["at"]) > guide_now:
            raise ValueError("Article status cannot be in the future")
        source_count = len(visible_sources)

        source_label = "1 uutislähde" if source_count == 1 else f"{source_count} uutislähdettä"
        actions = article_actions_html(link, draft["category"], public, draft["title"])
        service = continuations.match_service(subjects[job["id"]], current)
        municipalities = oma_kunta.match_municipalities(
            subjects[job["id"]].places, limit=3, title=draft.get("title", ""),
        )
        context = article_context_html(job, draft, articles, service=service, now=guide_now,
                                       primary=_primary_source(packet), municipalities=municipalities)
        reading = (f'{figure}{image_note}<div class="content">{paragraphs}</div>'
                   f'{earnings_baseline_html(packet)}')
        afterword = (f'<div class="article-afterword"><div class="article-evidence">'
                     f'<section class="sources"><h2>Lähteet</h2>'
                     f'<p class="source-count">{esc(source_label)}</p><ol>{source_list}</ol></section>'
                     f'{reuse_rights}{image_rights}{article_correction_html()} {article_report_html()}</div>{related_html}</div>')
        story_content = "" if withdrawn else (
            f'<div class="article-reading-grid"><div class="article-reading-main">'
            f'{reading}</div>{actions}{afterword}{context}</div>')
        if withdrawn:
            story_content = f'{actions}{related_html}'
        deck = "" if withdrawn else f'<p class="lead">{esc(draft["summary"])}</p>'
        reading_time = (f'<span class="article-reading-time">{reading_time_minutes(draft)} min lukuaika</span>'
                        if not withdrawn else "")
        kind_attribute = ' data-article-kind="explainer"' if explainer else ""
        article_attribute = ' data-source-correction="1"' if job["id"] in corrections else kind_attribute
        kicker = '<p class="article-kicker">Selittäjä</p>' if explainer else ""
        body = f'''<article class="story single-article"{article_attribute}>{breadcrumb}{fixture}{kicker}
<h1>{headline_html(draft["title"])}</h1>
<p class="article-meta" data-category="{esc(draft["category"])}"{kind_attribute}><span>{"Luonnos · " if not public else ""}Julkaistu&nbsp;{time_html(job["created_at"])}</span>{reading_time}</p>
{status}{deck}{story_content}</article>'''
        # --- SEO metadata ---------------------------------------------------
        # Built only for the public build; the private preview stays noindex.
        head_meta = ""
        if public:
            paragraph_text = [p["text"] for p in draft["paragraphs"]]
            description = seo.article_description(draft["title"], draft["summary"], paragraph_text)
            image_for_meta = image_url or None
            published_iso = timestamp(job["created_at"]).astimezone(timezone.utc).isoformat()
            modified_iso = published_iso
            if isinstance(status_data, dict) and status_data.get("kind") in ("updated", "corrected"):
                modified_iso = timestamp(status_data["at"]).astimezone(timezone.utc).isoformat()
            head_meta = seo.article_head(
                seo.meta_title(draft["title"]),
                description,
                link,
                image_url=(image_for_meta or (seo.DEFAULT_PREVIEW_IMAGE if text_only.forced(packet) else None)),
                published=published_iso,
                modified=modified_iso if job["id"] in corrections else None,
                index=index_policy.indexable(link),
            ) + seo.news_article_jsonld(
                draft["title"],
                description,
                link,
                published=published_iso,
                modified=modified_iso,
                category="explainer" if explainer else draft.get("category"),
                image_url=image_for_meta,
                sources=visible_sources,
            )
        rendered_page = shell(draft["title"], body, link if public else None, head_meta=head_meta,
                             snapshot=snapshot, active_section=category_route(draft["category"]), article_page=True)
        amendment = amendments.get(job["id"])
        if public and "publication_variant" in draft and job["id"] not in corrections:
            original_packet = json.loads(job['packet'])
            check_article(rendered_page, original_packet, draft, canonical=SITE_URL.rstrip("/") + link,
                          status_projection=packet.get('article_status') if packet != original_packet else None)
        if public and amendment is not None:
            original_packet, canonical = amendment
            check_article(rendered_page, original_packet, draft, canonical=canonical)
        write_page(output_dir / article_path(job) / "index.html", rendered_page,
                   retired=renditions.retired if renditions else (),
                   preserve_candidates=public and bool(verify_policy_ids) and job['id'] not in verify_policy_ids)
        if job["id"] not in duplicate_ids | resolved_roads and not withdrawn:
            listing_items.append((job, draft, link, date, fixture,
                                  None if alert_label(job) else image, None if alert_label(job) else image_url))
    pages = archive_pages(listing_items)
    page_count = len(pages)
    if public:
        atomic_write(output_dir / "mvp-assets/archive-pages.json",
                     json.dumps({"/": listing_page_path(2 if page_count > 1 else 1)}) + "\n")
    # Only the home slice is curated. OG/ItemList share the visible ordering.
    # RSS, search, categories, pagination boundaries and Tuoreimmat stay chronological.
    edition = editions.choose(eligible, guide_now, PAGE_SIZE)
    # The curated newspaper always has its complete candidate slice. Only the
    # chronological archive's open batch varies between one and thirty rows.
    pages[0] = edition.order(listing_items[:PAGE_SIZE])
    # A render with fewer stories must not leave its retired archive pages behind.
    prune_stale_listing_pages(output_dir, page_count)
    for page_number, page_items in enumerate(pages, 1):
        path = listing_page_path(page_number)
        page_title = "Uusimmat uutiset" if page_number == 1 else f"Uusimmat uutiset – sivu {page_number}"
        visible_items = page_items
        lead_link = ""
        feature_links = set()
        if page_number == 1:
            front_lead, front_latest, front_alerts, front_sections = homepage_inventory(page_items, listing_items, edition, guide_now)
            visible_items = ([front_lead] if front_lead else []) + front_latest + front_alerts + [item for _, section in front_sections for item in section]
            lead_link = front_lead[2] if front_lead else ""
            feature_links = {items[0][2] for _, items in front_sections}
        candidates = ({item[2]: renditions.candidates(item[5], item[6],
                      "lead" if item[2] == lead_link else "section-feature" if item[2] in feature_links else "portal-row-card__thumb")
                      for item in visible_items} if renditions else None)

        listing = listing_page_html(
            page_items, page_number, page_count,
            archive_items=listing_items if page_number == 1 else None, snapshot=snapshot, current=current,
            candidates=candidates, edition=edition if page_number == 1 else None, now=guide_now)
        intro_class = "intro homepage-intro visually-hidden" if page_number == 1 else "intro"
        body = f'''<section class="{intro_class}"><h1>{esc(page_title)}</h1></section>
{listing}'''
        # JSON-LD/OG describe this page's own slice and URL; the private preview keeps none.
        head_meta = homepage_head_meta(visible_items, path=path, page_title=page_title,
                                       start_position=(page_number - 1) * PAGE_SIZE + 1) if public else ""
        listing_path = "index.html" if page_number == 1 else f"sivu/{page_number}/index.html"
        write_page(output_dir / listing_path, shell(
            page_title, body, path if public else None, head_meta=head_meta,
            snapshot=snapshot, active_section="/" if page_number == 1 else LATEST_PATH,
        ), public and bool(verify_policy_ids))
    # Category, latest and guides pages share the reviewed listing items: no story is
    # re-fetched, and an empty category says so honestly instead of hiding itself.
    populated_categories = []
    for slug, display in CATEGORY_PAGES:
        items = [item for item in listing_items
                 if category_page_slug(item[1].get("category")) == slug]
        path = f"/categories/{slug}/"
        title = f"{display} – uutiset"
        cat_rss_path = f"/categories/{slug}/rss.xml"
        cat_rss_file = output_dir / f"categories/{slug}/rss.xml"
        if items:
            populated_categories.append((slug, display, len(items)))
            atomic_write(cat_rss_file, _rss_xml(
                f"{SITE_NAME} – {display}",
                SITE_URL.rstrip("/") + path,
                f"Uusimmat {display.lower()}-uutiset.",
                SITE_URL.rstrip("/") + cat_rss_path,
                items[:RSS_CATEGORY_LIMIT],
            ))
        elif cat_rss_file.is_file() and not cat_rss_file.is_symlink():
            cat_rss_file.unlink()
        render_paginated_archive(
            output_dir, path, items, display, title,
            f"Uusimmat {display.lower()}-aiheet.",
            "Ei vielä tarkastettuja uutisia tässä kategoriassa.",
            public, snapshot=snapshot, active_section=path,
            recovery_html=recovery_links_html(), shell=shell, renditions=renditions,
            preserve_candidates=public and bool(verify_policy_ids),
            rss_href=cat_rss_path if items else None,
            rss_title=f"{SITE_NAME} – {display}" if items else None,
        )
    latest_path = LATEST_PATH
    latest_title = "Tuoreimmat uutiset"
    render_paginated_archive(
        output_dir, latest_path, listing_items, "Tuoreimmat", latest_title,
        "Kaikki tarkastetut uutiset uusimmasta vanhimpaan.",
        "Ei vielä tarkastettuja uutisia.", public, snapshot=snapshot,
        active_section=LATEST_PATH, recovery_html=recovery_links_html(), shell=shell, renditions=renditions,
        preserve_candidates=public and bool(verify_policy_ids),
    )
    guides_title = "Oppaat"
    guides_note = "Tapahtumat, arjen ohjeet ja tietopalvelut paikkakunnittain ja aiheittain."
    guides_items = [(None, {"title": item.name}, item.path) for item in guide_directory_entries(catalogue)]
    directory = guide_directory_html(catalogue, guides_note)
    archive = guides_listing_items(listing_items)
    archive.sort(key=lambda item: guide_order[item[0]["id"]])
    guides_body = '<div class="portal-list-page"><h2>Syysloma 2026 – arkisto</h2>'
    if archive:
        guides_body += listing_feed_html(archive, "", candidates=responsive.guide_candidates(
            archive, output_dir, atomic_write, renditions) if renditions else None)
    guides_body += '</div>'
    if guide_now < holiday_reference.EXPIRES:
        guides_body += (
            '<section class="portal-list-page" aria-labelledby="oppaat-lisaa-title">'
            '<header class="portal-list-header">'
            '<p class="portal-list-header__eyebrow">'
            'Oulu</p>'
            '<div class="portal-list-header__title">'
            '<h2 id="oppaat-lisaa-title">Lisää syyslomatekemistä</h2></div>'
            '<p>Oulu: kaupungin Fiilis-sivulle on koottu lasten ja nuorten toimintaa '
            'syyslomalle 19.–23.10.2026. Tarkista tapahtumien ikärajat, hinnat ja '
            'ilmoittautuminen kaupungin sivulta.</p>'
            '<p class="empty-recovery"><a href="https://www.ouka.fi/fiilis" rel="noopener noreferrer">'
            'Oulun kaupungin syyslomatoiminta</a></p>'
            '<p class="portal-list-header__eyebrow">'
            'Turku</p>'
            '<p>Turku: kaupungin ohjelmakoosteessa on tekemistä lasten ja nuorten syyslomalle '
            '12.–18.10.2026. Tarkista maksut, ikärajat ja ennakkovaraukset tapahtuman tiedoista.</p>'
            '<p class="empty-recovery"><a href="https://www.turku.fi/ajankohtaista/'
            'turussa-tapahtuu-syyslomalla-joka-paiva" rel="noopener noreferrer">'
            'Turun kaupungin syyslomaohjelma</a></p>'
            '<p class="portal-list-header__eyebrow">'
            'Jyväskylä</p>'
            '<p>Jyväskylän Lomalokki kokoaa syyslomatekemistä lapsille, nuorille ja perheille. '
            'Tarkista järjestäjän ohjelmasta ikärajat, hinnat ja ilmoittautuminen.</p>'
            '<p class="empty-recovery"><a href="https://www.jyvaskyla.fi/harrastukset/lomalokki" '
            'rel="noopener noreferrer">Jyväskylän kaupungin Lomalokki</a></p>'
            '<p class="portal-list-header__eyebrow">'
            'Kuopio</p>'
            '<p>Kuopion kaupungin tapahtumakalenterista löytyy syyslomatekemistä lapsille ja nuorille. '
            'Tarkista tapahtuman ikärajat, hinnat ja ilmoittautuminen järjestäjältä.</p>'
            '<p class="empty-recovery"><a href="https://www.kuopionseina.fi/tapahtumat/'
            '?event-search-s=Supersyysloma" rel="noopener noreferrer">'
            'Kuopion kaupungin syyslomakalenteri</a></p>'
            '<p class="portal-list-header__eyebrow">'
            'Espoo</p>'
            '<p>Espoon kaupungin sivulta löytyy lomatekemistä lapsille ja nuorille. '
            'Tarkista ohjelmasta ikärajat, maksut ja ilmoittautumisen määräajat.</p>'
            '<p class="empty-recovery"><a href="https://www.espoo.fi/fi/lomatekemista" '
            'rel="noopener noreferrer">Espoon kaupungin lomaohjelma</a></p>'
            '<p class="portal-list-header__eyebrow">'
            'Tampere</p>'
            '<p>Tampereen kaupungin sivulle on koottu syyslomatekemistä lapsille, nuorille ja perheille. '
            'Tarkista järjestäjiltä ikärajat, hinnat ja ilmoittautuminen.</p>'
            '<p class="empty-recovery"><a href="https://www.tampere.fi/ajankohtaista/'
            'syyslomalla-tapahtuu-2026" rel="noopener noreferrer">'
            'Tampereen kaupungin syyslomaohjelma</a></p>'
            '</header></section>'
        )
        guides_body += (
            '<section class="portal-list-page" aria-labelledby="oppaat-junamatka-title">'
            '<header class="portal-list-header">'
            '<p class="portal-list-header__eyebrow">'
            'Junaliikenne</p>'
            '<div class="portal-list-header__title">'
            '<h2 id="oppaat-junamatka-title">'
            'Junamatka syyslomalla: tarkista korvaava bussi ja lähtöpaikka</h2></div>'
            '<p>Syyslomalla junalla pohjoiseen? VR korvaa osan Oulu–Rovaniemi–Kemijärvi-reitin '
            'junista busseilla 13.–15. lokakuuta ja 20.–21. lokakuuta 2026. Oulussa korvaava '
            'bussi lähtee linja-autoaseman tilausajolaiturista, noin 400 metrin päästä '
            'rautatieasemalta. Tarkista oman matkan aikataulu lipusta ja VR:n ajantasaiselta '
            'ratatyösivulta.</p>'
            '<p class="empty-recovery"><a href="https://www.vr.fi/radalla/suunnitellut-ratatyot" '
            'rel="noopener noreferrer">VR:n ratatyöt ja korvaavien bussien lähtöpaikat</a></p>'
            '</header></section>'
        )
    guides_body += '<section class="portal-list-page" aria-labelledby="oppaat-talvirenkaat-title"><header class="portal-list-header"><p class="portal-list-header__eyebrow">Liikenneturvallisuus</p><div class="portal-list-header__title"><h2 id="oppaat-talvirenkaat-title">Talvirenkaat: keli ratkaisee marraskuusta alkaen</h2></div><p>Henkilöautossa, jonka kokonaismassa on enintään 3,5 tonnia, sekä pakettiautossa on käytettävä talvirenkaita 1. marraskuuta–31. maaliskuuta, jos sää tai keli sitä edellyttää. Näissä ajoneuvoissa talvirenkaiden kulutuspinnan pääurien lakisääteinen vähimmäissyvyys on 3 millimetriä. Traficom suosittelee vaikeissa lumi- tai loskaoloissa vähintään 5 millimetrin kulutuspintaa. Henkilö- ja pakettiauton nastattomissa talvirenkaissa on oltava lumipitomerkintä; vaatimus on ollut voimassa 1. joulukuuta 2024 alkaen.</p><p class="empty-recovery"><a href="https://traficom.fi/fi/autoilijat/vinkkeja-liikenteeseen/auton-kesa-ja-talvirenkaat" rel="noopener noreferrer">Traficomin ohje auton renkaista</a></p></header></section>'
    guides_body += (
        '<section class="portal-list-page" aria-labelledby="oppaat-heijastin-title">'
        '<header class="portal-list-header">'
        '<p class="portal-list-header__eyebrow">'
        'Jalankulku</p>'
        '<div class="portal-list-header__title">'
        '<h2 id="oppaat-heijastin-title">Heijastin: näy pimeällä</h2></div>'
        '<p>Pimeällä liikkuessa heijastin auttaa autoilijaa huomaamaan jalankulkijan. '
        'Tarkista heijastimen sijoittaminen Liikenneturvan ohjeesta ja kokeile havaintotestissä, '
        'miten heijastinliivi muuttaa näkyvyyttä.</p>'
        '<p class="empty-recovery"><a href="https://www.liikenneturva.fi/liikenteessa/'
        'heijastin/" rel="noopener noreferrer">Liikenneturvan heijastinohje</a></p>'
        '<p class="empty-recovery"><a href="https://extrat.liikenneturva.fi/heijastin/" '
        'rel="noopener noreferrer">Kokeile näkyvyyttä havaintotestissä</a></p>'
        '</header></section>'
    )
    guides_body += clock_guide_html(guide_now)
    # Derive contents from rendered section IDs: retired guidance has no stale link.
    guides_body += '<section class="portal-list-page" aria-labelledby="oppaat-sahkokatko-title"><header class="portal-list-header"><p class="portal-list-header__eyebrow">Varautuminen</p><div class="portal-list-header__title"><h2 id="oppaat-sahkokatko-title">Sähkökatko: katkaise virta laitteista ja tarkista paikalliset ohjeet</h2></div><p>72 tuntia -ohje neuvoo sammuttamaan sähkölaitteet katkon alettua. Veden ja wc:n käytössä seuraa oman vesihuoltolaitoksesi ohjeita. Tarkista toimintaohjeet alkuperäiseltä sivulta.</p><p class="empty-recovery"><a href="https://72tuntia.fi/sahkokatko/" rel="noopener noreferrer">72 tuntia: toiminta sähkökatkossa</a></p></header></section>'
    guides_body += '<section class="portal-list-page" aria-labelledby="oppaat-palovaroitin-title">\n  <header class="portal-list-header">\n    <p class="portal-list-header__eyebrow">Kodin turvallisuus</p>\n    <div class="portal-list-header__title"><h2 id="oppaat-palovaroitin-title">Palovaroittimen testinappi ei mittaa savuherkkyyttä</h2></div>\n    <p>Tarkista palovaroittimen valmistajan ilmoittama uusimisajankohta. Tukesin mukaan tieto löytyy yleensä laitteen pohjasta. Testinappi tarkistaa pariston ja hälytysäänen toiminnan, mutta ei sitä, havaitseeko varoitin savua.</p>\n    <p class="empty-recovery"><a href="https://tukes.fi/tuotteet-ja-palvelut/pelastustoimen-laitteet/palovaroittimet" rel="noopener noreferrer">Tukesin ohje palovaroittimista</a></p>\n  </header>\n</section>\n'
    guides_body += '<section class="portal-list-page" aria-labelledby="oppaat-ajokeli-title"><header class="portal-list-header"><p class="portal-list-header__eyebrow">Liikenne</p><div class="portal-list-header__title"><h2 id="oppaat-ajokeli-title">Tarkista ajokeli ennen matkaa</h2></div><p>Fintrafficin Liikennetilanne-palvelussa voit tarkistaa ajokelin ja tiesääasemien tiedot. Valitse kartalta oman reittisi alue ja tarkista, mille ajankohdalle tieto on annettu. Palvelussa voi olla myös alueita, joista kelitietoa ei ole saatavilla.</p><p class="empty-recovery"><a href="https://liikennetilanne.fintraffic.fi/tie/saa_ja_keliolosuhteet/" rel="noopener noreferrer">Tarkista ajokeli Fintrafficin palvelussa</a></p></header></section>'
    guides_body += '<section class="portal-list-page" aria-labelledby="oppaat-saavaroitukset-title"><header class="portal-list-header"><p class="portal-list-header__eyebrow">Sää</p><div class="portal-list-header__title"><h2 id="oppaat-saavaroitukset-title">Tarkista säävaroituksen alue ja voimassaoloaika</h2></div><p>Valitse Ilmatieteen laitoksen varoituskartasta päivä, jota haluat tarkastella. Avaa kartan alapuolelta oman alueesi tekstilaatikko ja tarkista varoituksen voimassaoloaika sekä vaikutuskuvaus. Pelkkä kartan väri ei kerro kaikkia varoituksen tietoja.</p><p class="empty-recovery"><a href="https://www.ilmatieteenlaitos.fi/varoitukset" rel="noopener noreferrer">Ilmatieteen laitoksen ajantasaiset säävaroitukset</a></p><p class="empty-recovery"><a href="https://www.ilmatieteenlaitos.fi/tietoa-varoituksista" rel="noopener noreferrer">Näin luet varoituskarttaa</a></p></header></section>'
    atomic_write(output_dir / holiday_reference.PATH.strip('/') / 'index.html',
                 holiday_reference.render(guide_now, shell, public, snapshot))
    for guide in guides:
        guide = {**guide, "related": services.guide_links(guide, catalogue, reports)}
        atomic_write(output_dir / guide['path'].strip('/') / 'index.html',
                     utility_guides.render_guide(guide, shell, public, snapshot, events=events[guide["path"]]))
        if public:
            atomic_write(output_dir / guide['path'].strip('/') / 'index.md',
                         llms_exports.guide_markdown(guide))
        for filename, contents in guide.get('downloads', {}).items():
            atomic_write(output_dir / guide['path'].strip('/') / filename, contents)
    if public:
        atomic_write(output_dir / "llms-full.txt",
                     llms_exports.llms_full_txt(guide_now, guides_list=guides, services_catalogue=catalogue))
    guides_body = directory + '<div class="guide-index-content portal-list-page">' + guides_contents_html(guides_body) + guides_body + (
        '<nav class="empty-recovery" aria-label="Muut palvelut"><h2>Muut palvelut</h2><ul>'
        f'<li><a href="{OMA_KUNTA_PATH}">Oma kunta</a></li>'
        f'<li><a href="{TANAAN_PATH}">Tänään</a></li>'
        f'<li><a href="{SEURAA_PATH}">Seuraa</a></li>'
        '</ul></nav></div>'
    )
    guides_meta = (homepage_head_meta(
        guides_items, path=OPPAAT_PATH, page_title=guides_title,
        description=guides_note,
    ) if public else "")
    atomic_write(output_dir / "oppaat/index.html",
                 shell(guides_title, guides_body, OPPAAT_PATH if public else None, head_meta=guides_meta, snapshot=snapshot))
    train_result, _train_history = junavahti.load(state_dir)
    kunta_dataset = oma_kunta.build_dataset(
        eligible, subjects, current, train_result, article_path, category_display, semantic_datetime,
        now=guide_now,
    )
    kunta_bytes = oma_kunta.json_bytes(kunta_dataset)
    kunta_data_url = f'/{assets}/{oma_kunta.JSON_FILE}?v={hashlib.sha256(kunta_bytes).hexdigest()[:12]}'
    weather_data_url = f'/{assets}/{frontpage.HEADER_FILE}'
    atomic_write(output_dir / assets / oma_kunta.JSON_FILE, kunta_bytes)
    atomic_write(output_dir / assets / oma_kunta.JS_FILE, bundle_io.read_bytes(ROOT / "static" / oma_kunta.JS_FILE))
    atomic_write(output_dir / assets / tanaan.JS_FILE, bundle_io.read_bytes(ROOT / "static" / tanaan.JS_FILE))
    atomic_write(
        output_dir / "oma-kunta/index.html",
        oma_kunta.render(kunta_dataset, assets, asset_url(assets, oma_kunta.JS_FILE),
                         shell, public=public, snapshot=snapshot),
    )
    atomic_write(
        output_dir / "tanaan/index.html",
        tanaan.render(
            guide_now, eligible, edition, snapshot, train_result, current,
            shell, article_path, category_display, time_html, public=public,
            kunta_data_url=kunta_data_url, weather_url=weather_data_url,
            js_url=asset_url(assets, tanaan.JS_FILE),
        ),
    )
    atomic_write(
        output_dir / "seuraa/index.html",
        seuraa.render(populated_categories, shell, public=public, snapshot=snapshot),
    )
    sources_title = "Lähteet ja toimitus"
    atomic_write(output_dir / "lahteet/index.html",
                 shell(sources_title, sources_page_body(), SOURCES_PATH if public else None, snapshot=snapshot))
    about_title = "Tietoa Uutistenlukijasta"
    atomic_write(output_dir / "tietoja/index.html",
                 shell(about_title, about_page_body(), ABOUT_PATH if public else None,
                      head_meta=jsonld_script(news_media_organization_jsonld()) if public else "",
                      snapshot=snapshot))
    corrections_title = "Korjausperiaatteet"
    atomic_write(output_dir / "korjaukset/index.html",
                 shell(corrections_title, corrections_page_body(articles),
                      CORRECTIONS_PATH if public else None, snapshot=snapshot))
    method_title = "Tulosuutisten trendiodotus"
    atomic_write(output_dir / "talous/menetelma/index.html",
                 shell(method_title, earnings_method_page_body(),
                      EARNINGS_METHOD_PATH if public else None, snapshot=snapshot,
                      active_section="/categories/talous/"))
    if public:
        # This noindex page and its bounded index are deliberately absent
        # from the sitemap and RSS. `listing_items` already excludes withdrawn and
        # conservatively detected duplicate records.
        render_search_surface(output_dir, listing_items, snapshot=snapshot, catalogue=catalogue, shell=shell)

    # Shell assets. The imported theme and everything it loads relatively is copied
    # byte-for-byte into the current assets namespace, so the CSS keeps resolving its
    # own nested images and the built site ships the exact audited bytes.
    static_root = ROOT / "static"
    atomic_write(output_dir / "favicon.ico", bundle_io.read_bytes(static_root / "favicon.ico"))
    for sheet in sorted((static_root / "css").glob("*.css")):
        atomic_write(output_dir / assets / "css" / sheet.name, bundle_io.read_bytes(sheet))
    if public:
        bundle = theme_bundle(static_root)
        if bundle is not None:
            atomic_write(output_dir / assets / THEME_BUNDLE, bundle)
    for source_image in sorted((static_root / "images").rglob("*")):
        if source_image.is_file():
            relative = source_image.relative_to(static_root / "images")
            atomic_write(output_dir / assets / "images" / relative, bundle_io.read_bytes(source_image))
    atomic_write(output_dir / assets / frontpage.HEADER_FILE, frontpage.header_data(snapshot))
    # Normal publication and site refresh both call this renderer, then bind every
    # generated asset in the release manifest. No per-article freshness token.
    thumbnails = {}
    if renditions:
        for _job, _draft, link, _date, _fixture, image, url in listing_items[:10]:
            if image and image_dimensions(image):
                width, height = image_dimensions(image)
                thumbnails[link] = dict(src=url, alt=image['alt'], width=width, height=height,
                    candidates=renditions.candidates(image, url, 'related-story__thumb'),
                    chart=image.get('kind') == 'statfi-data-chart-v1')
    atomic_write(output_dir / assets / story_recommendations.LATEST_FILE,
                 story_recommendations.latest_data(articles, article_path, category_display,
                                                   story_title_key, guide_now, thumbnails))
    atomic_write(output_dir / assets / story_recommendations.SCRIPT_FILE,
                 bundle_io.read_bytes(static_root / story_recommendations.SCRIPT_FILE))
    atomic_write(output_dir / "_headers", (
        f'/{assets}/{story_recommendations.LATEST_FILE}\n'
        '  Content-Type: application/json; charset=utf-8\n'
        '  Cache-Control: public, max-age=0, must-revalidate\n'
        '  X-Content-Type-Options: nosniff\n'))
    atomic_write(output_dir / assets / "header.js", bundle_io.read_bytes(static_root / "header.js"))
    atomic_write(output_dir / assets / "portal.js", bundle_io.read_bytes(static_root / "portal.js"))
    atomic_write(output_dir / assets / "frontpage.js", bundle_io.read_bytes(static_root / "frontpage.js"))
    if public:
        atomic_write(output_dir / assets / "search.js", bundle_io.read_bytes(static_root / "search.js"))
    # Root /assets/style.css is the small compatibility layer (consent, skip/focus,
    # 44px controls) that loads after the imported theme sheets.
    atomic_write(output_dir / assets / "style.css", bundle_io.read_bytes(static_root / "style.css"))
    # Reading-quality layer, kept separate so the base design stays untouched.
    readability = static_root / "style-readability.css"
    if readability.exists():
        atomic_write(output_dir / assets / "style-readability.css", bundle_io.read_bytes(readability))
    if public:
        atomic_write(output_dir / assets / "analytics.js", bundle_io.read_text(ROOT / "cutover/analytics.js"))
        atomic_write(output_dir / assets / "consent.js", bundle_io.read_text(ROOT / "static/consent.js"))
        # IndexNow key file: proves site ownership to participating search engines.
        atomic_write(output_dir / indexing.key_name(), indexing.INDEXNOW_KEY)
    if public:
        # Immutable caching is restricted to URLs that actually include their
        # content version. Unversioned JSON/feed/HTML stays short and revalidates.
        from .hosting import ASSET
        requested = set()
        for rendered in output_dir.rglob('*.html'):
            if rendered.is_file() and not rendered.is_symlink():
                requested.update(ASSET.findall(bundle_io.read_text(rendered)))
        for path in list((output_dir / assets).rglob("*")):
            if not path.is_file() or "versioned" in path.relative_to(output_dir / assets).parts:
                continue
            name = path.relative_to(output_dir / assets).as_posix()
            if name.endswith((".css", ".js")):
                data = bundle_io.read_bytes(path)
                version = hashlib.sha256(data).hexdigest()[:12]
                destination = output_dir / assets / "versioned" / version / name
                if destination.relative_to(output_dir).as_posix() not in requested:
                    continue
                if destination.is_symlink():
                    raise ValueError('Linked versioned asset')
                if destination.exists():
                    if bundle_io.read_bytes(destination) != data:
                        raise ValueError('Versioned asset bytes changed')
                else:
                    atomic_write(destination, data)
        atomic_write(output_dir / "_headers", """/*
  Cache-Control: public, max-age=0, must-revalidate
/mvp-assets/versioned/*
  ! Cache-Control
  Cache-Control: public, max-age=31536000, immutable
/mvp-assets/responsive/*
  ! Cache-Control
  Cache-Control: public, max-age=31536000, immutable
/mvp-assets/:digest.jpg
  ! Cache-Control
  Cache-Control: public, max-age=31536000, immutable
""")
    # RSS feed: a standard discovery surface for readers and aggregators, built from the
    # same reviewed records as the pages. Newest first (articles order), capped at 100 items.
    feed = _rss_xml(
        SITE_NAME,
        SITE_URL,
        "Selkeä suomenkielinen uutispalvelu.",
        SITE_URL.rstrip("/") + "/rss.xml",
        listing_items[:RSS_MAIN_LIMIT],
    )
    atomic_write(output_dir / "rss.xml", feed)
    if correction_version is None:
        store.mark_rendered([j["id"] for j, _, _, _ in articles if j["id"] not in corrections])
    return len(articles)
