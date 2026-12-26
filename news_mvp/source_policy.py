"""Forward-only editorial checks. Stored evidence is inspected, never rewritten.

Similarity and citation counts are screening signals. The reviewer must still
verify each claim, independence and order against the complete captured text.
"""
import html
from collections import defaultdict
from functools import lru_cache
import re
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit

# Reviewed issuer + distributor identity. See reviews/source-policy/issuers.md.
# Never infer eligibility from a name fragment, business type or URL alone.
PUBLIC_ISSUERS = {
    "3777": "Digi- ja väestötietovirasto",
    "69818823": "Pirkanmaan hyvinvointialue",
    "69821063": "Keski-Suomen hyvinvointialue",
    "69821611": "Sisä-Suomen elinvoimakeskus",
    "69820426": "Kela/FPA",
    "57858920": "Oulun yliopisto",
    "69821631": "Lupa- ja valvontavirasto",
    "69819005": "Työterveyslaitos",
    "3747": "Helsingin yliopisto",
    "69820565": "Österbottens välfärdsområde – Pohjanmaan hyvinvointialue",
    "60590302": "Helsingin kaupunki, sosiaali-, terveys- ja pelastustoimiala",
    "69817736": "Helsingin kaupungin pelastuslaitos",
    "69818722": "Kokkolan kaupunki",
    "3385": "Espoon kaupunki - Esbo stad",
    "69820726": "Oma Häme",
    "67975446": "Vaasan kaupunki - Vasa stad",
    # Reviewed 21 Dec 2026 (first releases 16-21 Dec were refused): state agencies,
    # public-law universities, a wellbeing services county and a city division.
    "69821609": "Pohjanmaan elinvoimakeskus",
    "69818616": "Valtiokonttori",
    "69817172": "Jyväskylän yliopisto",
    "69819791": "Vaasan yliopisto",
    "69819221": "Keski-Uudenmaan hyvinvointialue (Keusote)",
    "60590288": "Helsingin kaupunki, kaupunginkanslia",
    "69821059": "Paraisten kaupunki",
    "69820130": "Varsinais-Suomen hyvinvointialue, Varha",
    # Reviewed 22 Dec 2026 from the distributor's whole newsroom directory, so a public
    # body's first release is no longer lost while it waits for a review.
    "37936456": "Aalto-yliopisto",
    "69820717": "Espoon seudun koulutuskuntayhtymä Omnia",
    "69821603": "Etelä-Pohjanmaan elinvoimakeskus",
    "69817444": "Finanssivalvonta",
    "60577833": "Helsingin kaupunki, kasvatuksen ja koulutuksen toimiala",
    "60577852": "Helsingin kaupunki, kaupunkiympäristön toimiala",
    "60579873": "Helsingin kaupunki, kulttuurin ja vapaa-ajan toimiala",
    "3345": "Huoltovarmuuskeskus",
    "69817797": "Hyvinkään kaupunki",
    "69820042": "Ilmatieteen laitos",
    "69821604": "Itä-Suomen elinvoimakeskus",
    "69819601": "Itä-Uudenmaan hyvinvointialue – Östra Nylands välfärdsområde",
    "69820474": "Juupajoen kunta",
    "69821064": "KEHA-keskus",
    "69821605": "Kaakkois-Suomen elinvoimakeskus",
    "69820458": "Kauhajoen kaupunki",
    "69821606": "Keski-Suomen elinvoimakeskus",
    "69818513": "Korkein hallinto-oikeus",
    "69820156": "Koulutuskuntayhtymä OSAO",
    "69820505": "Kymenlaakson hyvinvointialue",
    "69821607": "Lapin elinvoimakeskus",
    "69820980": "Lempäälän kunta",
    "69821039": "Lohjan kaupunki",
    "69821608": "Lounais-Suomen elinvoimakeskus",
    "69818831": "Länsi-Uudenmaan hyvinvointialue – Västra Nylands välfärdsområde",
    "69817837": "Maahanmuuttovirasto",
    "69817990": "Maanmittauslaitos",
    "69817951": "Museovirasto",
    "20959202": "Naantalin kaupunki",
    "69817768": "Pirkanmaan liitto",
    "69819808": "Pirkanmaan pelastuslaitos",
    "69817636": "Pohjois-Pohjanmaan hyvinvointialue Pohde",
    "69821610": "Pohjois-Suomen elinvoimakeskus",
    "69820870": "Päijät-Hämeen hyvinvointialue",
    "69820853": "Päijät-Hämeen liitto",
    "69820768": "Rahoitusvakausvirasto",
    "2090": "Rikosseuraamuslaitos (RISE) - Brottspåföljdsmyndigheten",
    "69819062": "Suomen riistakeskus",
    "69819243": "Suomen ympäristökeskus",
    "64456131": "Säteilyturvakeskus (STUK)",
    "69817792": "Taideyliopisto",
    "69819837": "Tampereen Kaupunki, Sivistyspalvelut/Kulttuuri",
    "69818730": "Tampereen yliopisto",
    "69817778": "Terveyden ja hyvinvoinnin laitos THL",
    "69818838": "Tilastokeskus",
    "69817820": "Tuomioistuinvirasto",
    "69821258": "Turun yliopisto",
    "69821596": "Ulosottolaitos",
    "69821612": "Uudenmaan elinvoimakeskus",
    "1512": "VTV Valtiontalouden tarkastusvirasto",
    "69819818": "Vantaan ja Keravan hyvinvointialue",
    "1865": "Suomen Pankki",  # central bank, under Parliament
    "23980819": "HUS",  # joint municipal authority (HUS-yhtymä)
    "3751": "Lääkealan turvallisuus- ja kehittämiskeskus Fimea",  # state agency
    "3981": "Tasavallan presidentin kanslia",  # state office
    "4346": "HSY",  # joint municipal authority (Helsingin seudun ympäristöpalvelut)
    "4396": "HSL Helsingin seudun liikenne",  # joint municipal authority
    "17712812": "Lapsiasiavaltuutettu",  # independent state authority
    "69817948": "Helsingin hallinto-oikeus - Helsingfors förvaltningsdomstol",  # court
    "69818512": "Korkein oikeus / Högsta domstolen",  # court
    "69819223": "Valtion taloudellinen tutkimuskeskus VATT",  # state research institute
    "69821084": "Helsingin työllisyyspalvelut",  # City of Helsinki service
    "69821578": "Vanhusasiavaltuutettu/ Äldreombudsmannen",  # independent state authority
}

# Public bodies whose names pass no name rule, so the 22 December directory review never saw them
# (26 December 2026: HSY could not have told its 1.2 million customers to boil their water).
BRANDED_PUBLIC_ISSUERS = frozenset(PUBLIC_ISSUERS[key] for key in (
    "1865", "23980819", "3751", "3981", "4346", "4396",
    "17712812", "69817948", "69818512", "69819223", "69821084", "69821578"))

# Pass the public-body name rule but were reviewed and declined (companies, associations,
# foundations, abolished offices). Refused under their own label: a decision, not a gap.
HELD_ISSUERS = {
    "69818205": "Diakonia-ammattikorkeakoulu (Diak)",  # company
    "4268": "Diakonissalaitos",  # foundation
    "69821602": "Elinvoimakeskukset",  # collective newsroom; the ten centres are listed separately
    "1634": "Eläketurvakeskus (ETK)",  # pension-sector body, not an authority
    "69819767": "Espoon seurakuntayhtymä",  # parish union, not an authority
    "69817875": "Etelä-Savon ELY-keskus",  # abolished 1 January 2026
    "69819679": "HYY – Helsingin Yliopiston Ylioppilaskunta",  # student union
    "69817828": "Haaga-Helia ammattikorkeakoulu",  # company
    "58817177": "Hanasaari - ruotsalais-suomalainen kulttuurikeskus",  # public-body status unproven
    "69817876": "Hämeen ELY-keskus",  # abolished 1 January 2026
    "69817877": "Kaakkois-Suomen ELY-keskus",  # abolished 1 January 2026
    "69817878": "Kainuun ELY-keskus",  # abolished 1 January 2026
    "69817879": "Keski-Suomen ELY-keskus",  # abolished 1 January 2026
    "69817880": "Lapin ELY-keskus",  # abolished 1 January 2026
    "4379": "Liikennevakuutuskeskus",  # insurers' association
    "1811": "Messukeskus",  # company
    "69817881": "Pirkanmaan ELY-keskus",  # abolished 1 January 2026
    "69817883": "Pohjois-Karjalan ELY-keskus",  # abolished 1 January 2026
    "69817884": "Pohjois-Pohjanmaan ELY-keskus",  # abolished 1 January 2026
    "69817885": "Pohjois-Savon ELY-keskus",  # abolished 1 January 2026
    "4283": "Potilasvakuutuskeskus",  # insurers' association
    "69817886": "Satakunnan ELY-keskus",  # abolished 1 January 2026
    "69819041": "TYÖ2030 | Työterveyslaitos",  # programme brand, not an issuer of its own
    "69818731": "Tampereen ammattikorkeakoulu",  # company
    "69817216": "Tapaturmavakuutuskeskus (TVK)",  # insurers' association
    "69817887": "Uudenmaan ELY-keskus",  # abolished 1 January 2026
    "67975980": "Vaasan ammattikorkeakoulu VAMK",  # company
    "69817888": "Varsinais-Suomen ELY-keskus",  # abolished 1 January 2026
    "1629": "Yliopiston Apteekki",  # commercial pharmacy
    "69820350": "Zodiak – Uuden tanssin keskus",  # dance theatre
}

# All web-search hits are secondary, even if an unknown newsroom or another
# authority appears. Only these outlets have reviewed attribution spellings.
OUTLETS = {
    "yle.fi": ("Yle", "Svenska Yle", "Yleisradio"),
    "aamuposti.fi": ("Aamuposti",),
    "karjalainen.fi": ("Karjalainen",),
    "kymensanomat.fi": ("Kymen Sanomat", "Kymen Sanomien"),
    "lapinkansa.fi": ("Lapin Kansa",),
    "suomenmaa.fi": ("Suomenmaa",),
    "turkulainen.fi": ("Turkulainen",),
    "stara.fi": ("Stara",),
    "kotimaa.fi": ("Kotimaa",),
    "alibi.fi": ("Alibi",),
    "voice.fi": ("Voice",),
    "viikkosavo.fi": ("Viikkosavo",),
    "akaanseutu.fi": ("Akaan Seutu",),
    "jurvansanomat.fi": ("Jurvan Sanomat",),
    "torstai-lehti.fi": ("Torstai-lehti",),
    "siikajokilaakso.fi": ("Siikajokilaakso",),
    "sss.fi": ("Salon Seudun Sanomat",),
    "shl.fi": ("Sydän-Hämeen Lehti",),
    "sjl.fi": ("Sisä-Suomen Lehti",),
    "oivaseutu.fi": ("UutisOiva",),
    "reservinsanomat.fi": ("Reserviläissanomat",),
    "aksa.fi": ("Äänekosken Kaupunkisanomat",),
    "hs.fi": ("HS", "Helsingin Sanomat"),
    "is.fi": ("IS", "Ilta-Sanomat"),
    "iltasanomat.fi": ("IS", "Ilta-Sanomat"),
    "iltalehti.fi": ("IL", "Iltalehti"),
    "il.fi": ("IL", "Iltalehti"),
    "mtv.fi": ("MTV", "MTV Uutiset"),
    "mtvuutiset.fi": ("MTV", "MTV Uutiset"),
    "kauppalehti.fi": ("Kauppalehti",),
    "aamulehti.fi": ("Aamulehti",),
    "kaleva.fi": ("Kaleva",),
    "hbl.fi": ("HBL", "Hufvudstadsbladet"),
    "ksml.fi": ("Keskisuomalainen",),
    "savonsanomat.fi": ("Savon Sanomat",),
    "satakunnankansa.fi": ("Satakunnan Kansa",),
    "helsinginuutiset.fi": ("Helsingin Uutiset",),
    "maaseuduntulevaisuus.fi": ("Maaseudun Tulevaisuus",),
    "vihdinuutiset.fi": ("Vihdin Uutiset",),
    "kirkkonummensanomat.fi": ("Kirkkonummen Sanomat",),
    "iisalmensanomat.fi": ("Iisalmen Sanomat",),
    "theguardian.com": ("The Guardian", "Guardian"),
    "uusisuomi.fi": ("Uusi Suomi",),
}
AGENCY = re.compile(r"(?<!\w)(?:stt(?!\s*info\b)(?:\b|[nl]le\b|n\b|ltä\b)|suomen\s+tietotoimisto\w*\b|fnb\b|finska\s+notisbyrån?\b)", re.I)
DISTRIBUTORS = ("stt.fi", "sttinfo.fi", "sttinfo.com", "epressi.com")
MIN_SHARED_RUN = 9
MAX_FACT_CHARS = 300


def decision_digest():
    from .editorial import digest
    return digest({"version": 2, "issuers": PUBLIC_ISSUERS, "held": HELD_ISSUERS,
                   "outlets": OUTLETS,
                   "max_fact_chars": MAX_FACT_CHARS,
                   "agency": AGENCY.pattern, "restricted": DISTRIBUTORS, "run": MIN_SHARED_RUN})


def host(url):
    from .editorial import web_url
    parts = urlsplit(web_url(url))
    name = (parts.hostname or "").rstrip(".").lower()
    if parts.port not in (443, None) or not re.fullmatch(r"[a-z0-9.-]+", name):
        raise ValueError("Invalid source host")
    return name.removeprefix("www.")


def domain_of(name, domains):
    return next((d for d in domains if name == d or name.endswith("." + d)), None)


def agency(value):
    clean = unicodedata.normalize("NFKC", html.unescape(str(value)))
    clean = re.sub("[\u00ad\u200b-\u200d\ufeff]", "", clean)
    return bool(AGENCY.search(clean))


def reject_wire(value):
    if agency(value):
        raise ValueError("STT agency origin or attribution needs exclusion")


def sttinfo_id(canonical, url, issuer):
    """The rotating feed frequently omits publisherId. The page may not."""
    if host(url) != "sttinfo.fi" or host(canonical) != "sttinfo.fi" or (
            urlsplit(canonical).path != urlsplit(url).path):
        raise ValueError("STT Info canonical mismatch")
    ids = parse_qs(urlsplit(canonical).query, keep_blank_values=True).get("publisherId", [])
    requested = parse_qs(urlsplit(url).query, keep_blank_values=True).get("publisherId", ids)
    if len(ids) != 1 or ids != requested or PUBLIC_ISSUERS.get(ids[0]) != issuer:
        if len(ids) == 1 and HELD_ISSUERS.get(ids[0]) == issuer:
            raise ValueError("Held STT Info issuer: " + issuer)
        # Name the issuer and ID: a public body missing from the reviewed list must be
        # visible to the monitor on first sight, not hidden behind one generic line.
        raise ValueError("Unverified STT Info public issuer: %s (%s)"
                         % (issuer, ids[0] if len(ids) == 1 else "no ID"))
    return ids[0]


def check_search_url(url):
    """No web-search shortcut around the pinned press-release collection path."""
    name = host(url)
    if domain_of(name, DISTRIBUTORS):
        raise ValueError("Wire/distributor in related search")
    reject_wire(unquote(urlsplit(url).path))
    return name


def check_page(raw):
    # Check before clipping excerpts. Byline/credit information can be outside
    # <article>, in metadata, or at the very end of a dispatch.
    value = raw.decode("utf-8", errors="replace")
    reject_wire(re.sub(r"<[^>]*>", " ", value))
    reject_wire(" ".join(re.findall(r"<meta\b[^>]*>", value, re.I)))


def _forms(name):
    yield name
    if name.endswith("at") or name.endswith("et"):
        yield name[:-2] + "ien"
    if name.endswith("set"):
        yield name[:-3] + "sten"
    if name.endswith("lehti"):
        yield name[:-5] + "lehden"
    if name.endswith("Kansa"):
        yield name + "n"
    if name == "Uusi Suomi":
        yield "Uuden Suomen"
    if name.endswith("lainen"):
        yield name[:-3] + "sen"


@lru_cache(maxsize=256)
def attribution(name):
    key = domain_of(name, OUTLETS)
    names = {name, *(OUTLETS.get(key, ()))}
    forms = "|".join(re.escape(form) for n in names for form in _forms(n))
    # A mere mention of the broadcaster or a mechanical [B] is insufficient.
    return re.compile(
        rf"(?<!\w)(?:{forms})(?:(?::?n)?\s+(?:(?:omien\s+)?tietojen\s+)?mukaan\b|"
        r"\s+(?:kertoo|kertoi|uutisoi|raportoi|kirjoittaa|kirjoitti|haastatteli)\b|"
        r":?lle\b|n\s+(?:haastattelema\w*|tietojen\s+perusteella)\b)", re.I)


def check_sources(packet):
    sources = packet.get("sources") or []
    if (not sources or not sources[0].get("text", "").strip()
            or not sources[0].get("publisher", "").strip()):
        raise ValueError("Missing primary evidence")
    basis = packet.get("publication_basis") or {}
    for i, source in enumerate(sources):
        name = host(source.get("url"))
        publisher = source.get("publisher", "")
        for key in ("publisher", "title", "text", "byline", "author", "agency", "origin"):
            reject_wire(source.get(key, ""))
        if domain_of(name, ("stt.fi",)) or basis.get("wire_provider") == "sttinfo":
            raise ValueError("Forbidden wire source")
        if domain_of(name, ("sttinfo.fi", "sttinfo.com")) or basis.get("provider") == "sttinfo" and i == 0:
            issuer_id = source.get("sttinfo_publisher_id")
            issuer = PUBLIC_ISSUERS.get(issuer_id)
            requested = parse_qs(urlsplit(source["url"]).query, keep_blank_values=True).get("publisherId", [issuer_id])
            if (i or not issuer or name != "sttinfo.fi" or basis.get("provider") != "sttinfo"
                    or requested != [issuer_id] or publisher != issuer + " / STT Info"):
                raise ValueError("Unverified STT Info release")
        elif re.search(r"\bstt\s*info\b", publisher, re.I):
            raise ValueError("Unbound distributor identity")
        if not i or packet.get("kind") == "weekly-economy":
            if (domain_of(name, OUTLETS) or source.get("related") or
                    source.get("primary_type") == "original_reporting" or
                    publisher.casefold() in {v.casefold() for names in OUTLETS.values() for v in names}):
                raise ValueError("A newsroom cannot supply the primary evidence")
        else:
            if publisher.casefold() == sources[0]["publisher"].casefold():
                raise ValueError("A publisher cannot corroborate itself")
            check_search_url(source["url"])
            if (source.get("related") is not True or source.get("primary") or
                    publisher.casefold() != name or name == host(sources[0]["url"])):
                raise ValueError("Unbound secondary evidence")
    if (len(sources) == 1 and (basis.get("related_sources") or "secondary_sha256" in basis)):
        raise ValueError("Missing bound secondary evidence")
    if len(sources) > 1 and packet.get("kind") != "weekly-economy":
        if len(set(s.get("id") for s in sources)) != len(sources):
            raise ValueError("Duplicate evidence identity")
        if sources[0].get("id") != "A" or not sources[0].get("text", "").strip():
            raise ValueError("Related coverage requires primary A")
        if packet.get("kind") != "explainer":
            from .editorial import digest
            if (basis.get("policy") != "official-text-v1" or
                    basis.get("source_fields_sha256") != digest(sources[0]) or
                    basis.get("related_sources") != len(sources) - 1 or
                    basis.get("secondary_sha256") != digest(sources[1:]) or
                    basis.get("source_policy_sha256") != decision_digest()):
                raise ValueError("Missing or changed secondary evidence binding")


def words(value):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold().replace("\xad", ""))


def _grams(tokens, n):
    return {tuple(tokens[i:i+n]) for i in range(len(tokens)-n+1)}


def _terms(tokens):
    return {t[:6] for t in tokens if len(t) >= 5 or t.isdigit()}


def _follows_order(parts, primary, other):
    """Three paragraphs following the source's sequence of distinctive phrases."""
    shared = _grams(primary, 3)
    locations = defaultdict(list)
    for start in range(len(other) - 2):
        phrase = tuple(other[start:start+3])
        if phrase not in shared:
            locations[phrase].append(start)
    last = -1
    aligned = 0
    for pos, part in parts.items():
        if not pos.startswith("p"):
            continue
        hits = [indices[0] for phrase in _grams(part, 3)
                if len(indices := locations.get(phrase, ())) == 1 and indices[0] > last]
        if hits:
            aligned += 1
            last = min(hits) + 2
    return aligned >= 3


def screen(sources, draft):
    """Return inspectable reason codes, including uncited reuse. Never a finding of plagiarism."""
    paragraphs = draft.get("paragraphs")
    if (not isinstance(paragraphs, list) or not paragraphs or
            any(not isinstance(p, dict) or not isinstance(p.get("text"), str)
                or not isinstance(p.get("source_ids"), list) for p in paragraphs)
            or not all(isinstance(draft.get(k), str) for k in ("title", "summary"))):
        raise ValueError("Invalid source review manuscript")
    findings = []
    a = sources[0]
    primary = words(a.get("title","") + " " + a.get("text",""))
    primary_terms = _terms(primary)
    primary_runs = _grams(primary, MIN_SHARED_RUN)
    primary_triples = _grams(primary, 3)
    parts = {"title": draft["title"], "summary": draft["summary"]}
    parts.update({f"p{i}": p["text"] for i, p in enumerate(paragraphs, 1)})
    tokens = {k: words(v) for k, v in parts.items()}
    secondary = {s["id"]: s for s in sources[1:]}
    for s in sources:
        if any(agency(s.get(k, "")) for k in ("title", "text", "publisher", "byline")):
            findings.append("wire:" + s["id"])
    if any(agency(t) for t in parts.values()):
        findings.append("wire:copy")
    # Naming an outlet without the corresponding URL and citation is not a link.
    present = {domain_of(host(s["url"]), OUTLETS) for s in secondary.values()}
    for key, names in OUTLETS.items():
        if not any(set(names) & set(OUTLETS.get(h, ())) for h in present):
            for pos, part in parts.items():
                if attribution(key).search(part):
                    findings.append(f"missing:{key}:{pos}")
    if not secondary:
        return findings
    counted = sum(len(tokens[f"p{i}"]) for i, p in enumerate(paragraphs, 1)
                  if set(p["source_ids"]) & secondary.keys())
    if set(paragraphs[0]["source_ids"]) != {a["id"]}:
        findings.append("lead")
    if counted * 2 >= sum(len(words(p["text"])) for p in paragraphs):
        findings.append("share")
    for pos in ("title", "summary", "p1"):
        terms = _terms(tokens[pos])
        if terms and not terms & primary_terms:
            findings.append("no-A:" + pos)
    for sid, s in secondary.items():
        name = host(s["url"])
        attributed = attribution(name)
        other = words(s["title"] + " " + s["text"])
        if _follows_order(tokens, primary, other):
            findings.append(f"order:{sid}")
        if sum(sid in p["source_ids"] for p in paragraphs) > 1:
            findings.append(f"repeat:{sid}")
        extra = _terms(other) - primary_terms
        novel_runs = _grams(other, MIN_SHARED_RUN) - primary_runs
        novel_triples = _grams(other, 3) - primary_triples
        for pos, part in tokens.items():
            shared = _grams(part, 3) & novel_triples
            if (_grams(part, MIN_SHARED_RUN) & novel_runs or
                    len(shared) >= 5 and len(shared) * 2 >= len(part) - 2):
                findings.append(f"close:{sid}:{pos}")
            terms = _terms(part)
            if pos in ("title", "summary", "p1"):
                distinct = terms & extra
                if (any(t.isdigit() for t in distinct) or
                        len(distinct) >= 2 and len(distinct) >= len(terms & primary_terms)):
                    findings.append(f"core:{sid}:{pos}")
            cited = pos.startswith("p") and sid in paragraphs[int(pos[1:])-1]["source_ids"]
            if cited and (len(parts[pos]) > MAX_FACT_CHARS or re.search(r"(?<!\d)[.!?]\s+(?=[A-ZÅÄÖ])", parts[pos])):
                findings.append(f"scope:{sid}:{pos}")
            if cited and not attributed.search(parts[pos]):
                findings.append(f"credit:{sid}:{pos}")
            if not cited and (attributed.search(parts[pos]) or
                              len(terms & extra) >= 3 and len(terms & extra) * 2 >= len(terms)):
                findings.append(f"link:{sid}:{pos}")
    return findings


def check_copy(packet, draft):
    """Call on admission to review and on first release. No policy rewrite on replay."""
    check_sources(packet)
    sources = packet["sources"]
    if packet.get("kind") == "weekly-economy":
        # Structured primary series use the weekly figure contract, with no wire exception.
        reject_wire(draft.get("title", ""))
        reject_wire(draft.get("summary", ""))
        for paragraph in draft.get("paragraphs", []):
            reject_wire(paragraph.get("text", ""))
        return
    known = {s["id"] for s in sources}
    issues = screen(sources, draft)
    if any(not p["source_ids"] or not set(p["source_ids"]) <= known for p in draft["paragraphs"]):
        raise ValueError("Missing or unknown source citation")
    if issues:
        raise ValueError("Source review required: " + ", ".join(issues[:10]))


def writer_view(packet):
    """A writer sees primary evidence and at most one short, dated source fact per hit.

    The independent reviewer and deterministic comparison keep the unabridged
    packet. Never use a search snippet or let the writer see the article outline.
    """
    sources = packet.get("sources", [])
    if len(sources) < 2 or packet.get("kind") == "weekly-economy":
        return packet
    result = [sources[0]]
    keys = _terms(words(sources[0]["title"]))
    for s in sources[1:]:
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÅÄÖ])", s["text"])
        eligible = [t for t in sentences if 30 <= len(t) <= 260 and len(t) < len(s["text"])]
        if eligible:
            fact = max(eligible, key=lambda t: len(keys & _terms(words(t))))
            name = host(s["url"])
            outlet = OUTLETS.get(domain_of(name, OUTLETS), (name,))[0]
            result.append({k: s[k] for k in ("id", "url", "publisher", "published_at")} |
                          {"related": True, "attribution": outlet, "text": fact})
    return {**packet, "sources": result}
