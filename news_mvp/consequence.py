"""Conservative, offline selection from the primary capture. Never edit the packet."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

from . import continuations
from .editorial import digest, timestamp


HELSINKI = ZoneInfo("Europe/Helsinki")
_MONTHS = "tammi helmi maalis huhti touko kesä heinä elo syys loka marras joulu".split()
_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.\s*(?:(\d{1,2})\.\s*(20\d\d)|("
                   + "|".join(_MONTHS) + r")kuuta(?:\s+(20\d\d))?)(?!\d)", re.I)
_DEADLINE = re.compile(r"\b(?:kysely|vastausaika|vastata|kommentoi|haettavana|hakuaika|"
                       r"ilmoittautumi|lausuntoja|hakemukset|määräpäivä|määräaika)", re.I)
_LIMIT = re.compile(r"\b(?:asti|saakka|mennessä|viimeistään|päättyy|määräpäivä|määräaika)\b", re.I)
_RELEASE = re.compile(r"\b(?:julkaisee|julkaistaan|julkistetaan|julkistaa)\b", re.I)
_REVISION = re.compile(r"\b(?:tarken\w* tiedot|lopullise\w*|seuraava\w*|päivitet\w* tiedot)", re.I)
_RISK = re.compile(
    r"\bkadonn(?:ut|een|utta|eesta)\b.{0,60}\b(?:laps|alaikäi|tyttö|poika|\d+-vuotias)|"
    r"syöp[äa]|syövän|sairastu[i en]|diagnoosi|potilaskerto|itsemurh|"
    r"\beronsa jälkeen|joutui (?:talousvaikeuksiin|pulaan)|(?:asunnon|kodin) sähköt katkaist|"
    r"häätöuh|ulosotossa|kodittomaksi|velkakierte|maksuvaikeuks|perhetraged|"
    # Not allegations against anyone: advice ("jos epäilet"), "epäilyttävä yhteydenotto",
    # and a public body's own "suljettu epäillyn tietomurron vuoksi".
    r"\b(?:epäil(?!lyn (?:tieto|kyber)|ty(?:ä)? (?:tietomurto|tietovuoto|tietoturvaloukkaus|kyberhyökkäys)|yttäv)"
    r"(?:l|y|t|e(?!t(?:te)?(?:kö)?\b))|syytet|syyttää|väitet|väittää|rikosepäil|murha|henkiriko|"
    r"pahoinpit|raiskau|seksuaalirik|huhujen|vahvistamat|nimettöm\w* lähte|"
    r"yksityiseläm|haastattelussa kertoi|yhteistyössä \w*lehden)", re.I)
_ENDED = re.compile(r"\b(?:tilanne|häiriö|liikennehaitta|katko|vaara|keskeytys) (?:on )?"
                    r"(?:jo )?(?:ohi|päätty\w*|poistunut)|liikenne (?:on )?palautu\w* "
                    r"normaaliksi|liikenne sujuu (?:jälleen |taas )?normaalisti|"
                    r"\b(?:palvelu|tie) (?:on )?(?:jälleen|taas) (?:käytössä|avoinna)", re.I)
_ONGOING_OUTAGE = re.compile(
    r"\b(?:osa\b.{0,45}\b(?:yhä|edelleen|vielä)\s+(?:poissa|pois|suljet|katk|häiri)|"
    r"(?:häiriö|katko|käyttökatko|tilanne|palauttami\w*|selvittely)\s+(?:on\s+)?(?:yhä\s+|edelleen\s+)?(?:jatkuu|kesken|käynnissä)|"
    r"(?:yhä|edelleen|vielä)\s+(?:poissa|pois)\s+käytöstä|"
    r"kaikki\w*\s+palvelu\w*\s+ei(?:vät)?\s+(?:ole|vielä)|"
    r"palautet\w*\s+vaiheittain|osittain\s+palautet)",
    re.I)
_BUS = re.compile(r"\b(?:\w*bussi|linja-auto)\w*\b", re.I)
_PIT = re.compile(r"(?:kaivant|kaivan[nm]|monttu|kuoppaan)", re.I)
_CHANGE = re.compile(r"muuttu|muutta|muutos|nouse|nousi|laski|laske|vähen|kasvoi|kallist|"
                     r"halpen|kiiht|hidast|lämpen|lämmenn|kaksinkertai|uusi[ta]|"
                     r"voimaan|hyväksy|vahvisti|sopi|yhteisymmärry|päätti|suljet|avata|"
                     r"avau|alkaa|päätty|peruu|katko|häiriö|poissa käytöstä|kysely|haettavana|"
                     r"aukioloa|poikkeus|poikkeav|palautu|palautet|käynnist|laajent|supista|"
                     r"uudista|korja|rakenn|rakent|investoi|päätös|talousarvio|budjet|ilmoittautu", re.I)
_COST = re.compile(r"inflaatio|kuluttajahinta|elinkustannus|ohjauskork|asumistuki|"
                   r"kansaneläk|lapsilisä|sähkön hin|lämmitysenergian hin|veroprosent|"
                   r"kunnallisvero|kuntavero|asuntojen hin|ansiotaso|työttömyysaste", re.I)
_SERVICE = re.compile(r"kirjasto|terveysasem|päiväkoti|sähköis\w* palvel|joukkoliiken|"
                      r"bussilinj|junaliiken|junavuoro|liikennehäiriö|kiertotie|tietyö|"
                      r"käyttökatko|vedenjakelu|sähkökatko|palvelupiste|koulukuljetus|"
                      r"esiopetu|perusopetu|koulu|varhaiskasvatu|uimahall|liikuntapaik|"
                      r"kierräty|jätehuol|katutyö|kaavoitu|rakentami|tontti|asumi|"
                      r"asunto(?:rakent|alue|tuotant|kaav|ja|jen)|"
                      r"terveyspalvel|hammashoi|neuvol|pelastuslaitos", re.I)
_ACTION = re.compile(r"vastaa kyselyyn|voivat kommentoida|hae (?:tukea|paikkaa)|"
                     r"ilmoittaudu|ilmoittautu|ilmoitetaan|ilmoittavat|"
                     r"voi(?:vat|daan)? (?:hakea|lainata|käyttää|vastata|ilmoittautua|asioida|palauttaa)|"
                     r"haetaan|hakemu\w* (?:jätet|lähet|toimit|tehd)|"
                     r"sähköis\w* (?:asioin|lomak|palvelu)|wilma|omatoimikirjast|verkkokirjast|"
                     r"kiertotie|korvaava|vaihtoehtoi\w* (?:reitti|palvelu)|"
                     r"asioi\w*|tarkista\w*|varaa aika|käytettävissä|ovat (?:jälleen )?käytössä", re.I)
_COMPARISON = re.compile(r"vuosi(?:muutos|tasolla)|kuukausimuutos|vuoden\s?takai|vuotta aiem|"
                         r"verrattuna|edellis\w*\s*(?:vuode|vuote|kuukau|neljänne)|"
                         r"ilman maankäyttö|vertailukaud", re.I)
_DECISION = re.compile(r"\b(?:eduskunta|valtioneuvosto|hallitus|presidentti)\b.{0,65}"
                       r"\b(?:hyväksyi|vahvisti|päätti|sääti)\b", re.I)
_LOCAL_DECISION = re.compile(
    r"\b(?:kaupunginvaltuusto|kaupunginhallitus|kunnanvaltuusto|kunnanhallitus|"
    r"aluevaltuusto|aluehallitus|valtuusto)\b.{0,80}\b(?:hyväksyi|vahvisti|päätti)\b|"
    r"\b(?:talousarvio|budjet\w*|kunnallisvero\w*|kuntavero\w*)\b.{0,65}\b(?:hyväksy\w*|päätt\w*|päätös|voimaan|muuttu\w*|nouse\w*|laske\w*)\b|"
    r"\b(?:hyväksyi|päätti|vahvisti)\b.{0,65}\b(?:talousarvio\w*|budjet\w*|investoin\w*|kaav\w*)\b",
    re.I)
_DEADLINE_EXTRA = re.compile(
    r"\b(?:kysely|vastausaika|vastata|kommentoi|haettavana|hakuaika|haku\b|"
    r"haetaan|ilmoittau\w*|ilmoitetaan|ilmoittavat|lausuntoja|hakemuk\w*|"
    r"määräpäivä|määräaika)", re.I)
_SHORT_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.\s*(\d{1,2})\.(?!\s*20\d\d)(?!\d)")
_QUANTIFIED_PUBLIC = re.compile(
    r"\d[\d\s,.]*\s*(?:%|prosentt|euro\w*|milj\w*|mrd\b|asunto\w*|asukas\w*|koti\w*|"
    r"oppilas\w*|paikka\w*|rakennu\w*|km\b|metri\w*|hehtaar\w*)",
    re.I)
_SEVERE_FMI_META = re.compile(
    r"Vakavuus:\s*(?:Severe|Extreme)\b|Väri:\s*(?:orange|red|darkred|purple)\b", re.I)
_YELLOW_FMI_META = re.compile(r"Väri:\s*(?:yellow|green)\b", re.I)
_SEVERE_FMI_TEXT = re.compile(
    r"\b(?:oranssi\w*|punai(?:nen|s\w*)|erittäin vaaralli\w*|vaaralli\w*|severe|extreme)\b", re.I)
_MAJOR_TRAFFIC = re.compile(
    r"\btie(?:osuus)?\b(?:(?!ajokaista)[^\n]){0,25}\bsuljettu\b|"
    r"\b(?:koko\s+tie|molemmat\s+ajokaistat|kaikki\s+ajokaistat|molemmat\s+ajoradat)\b[^\n]{0,20}\bsuljettu\b|"
    r"liikenne\s+(?:on\s+)?(?:pysähtynyt|poikki)|"
    r"ketjukolari|usean\s+ajoneuvon|monen\s+ajoneuvon|useita\s+ajoneuvoja|"
    r"(?:merkittävä|vakava|suuri)\s+(?:liikenne)?(?:haitta|häiriö)",
    re.I)
_TRAFFIC_NOTICE = re.compile(
    r"Tiedotetyyppi:\s*(?:ACCIDENT_REPORT|PRELIMINARY_ACCIDENT_REPORT|GENERAL|"
    r"ROAD_WORK|WEIGHT_RESTRICTION|EXEMPTED_TRANSPORT)\b|"
    r"Tieliikennekeskus|Tilanne alkaa",
    re.I)
_MULTIDAY_CLOSURE = re.compile(
    r"Tiedotetyyppi:\s*(?:ROAD_WORK|WEIGHT_RESTRICTION)\b|"
    r"\b(?:useita|usean|monen)\s+(?:päivä|vuorokau|viiko)|"
    r"\b(?:[2-9]|\d{2,})\s*(?:päivä\w*|vrk\b|vuorokau\w*|viikko\w*|viikon|kuukau\w*)|"
    r"\b(?:monipäiväi|viikkojen|kuukausien|kelirikko|painorajoitu)|"
    r"\b\d{1,2}\.(?:\d{1,2}\.(?:20\d\d)?)?\s*[–-]\s*\d{1,2}\.\d{1,2}\.(?:20\d\d)?",
    re.I)
_TRANSPORT_START_OR_VERSION = re.compile(
    r"(?:viimeisin versio |Tilanne alkaa )(\d+\.\d+\.20\d\d klo \d\d\.\d\d) \(Suomen aika\)")
_OPEN_TRAFFIC_TTL = timedelta(hours=4)
_BREACH = re.compile(r"tietoturva(?:loukkau|poikkeam|hyökkäy)|tietosuojaloukkau|tietomur|tietovuo|kyberhyökkäy", re.I)
_BREACH_TOLD = re.compile(  # for a release whose headline does not name the breach
    r"\b(?:havait(?:tu|tiin|un)|tapahtu(?:nut|i)\b|ilmoitt(?:anut|i)\b|kohdistu(?:nut|i)\b|"
    r"päätynyt|pääs(?:syt|tä) käsiksi|vuotan(?:ut|ee)|joutun(?:ut|ee)|epäillyn (?:tieto|kyber))", re.I)
# Signs of an actual event, not a list of the known ways to tell one: what was noticed, who was hit,
# who was told, what is being looked into.
_BREACH_HAPPENED = re.compile(
    r"\b(?:havai(?:t(?:tu|tiin|un|si|sivat)|nnut|nneet)|todet(?:tu|tiin)|tapahtu(?:nut|nee\w*|i)\b|"
    r"ilmoitt(?:anut|i)\b|kohdistu(?:nut|nee\w*|i)\b|kohtee(?:na|ksi)\b|kosk(?:ee|i|enut)\b|"
    r"aiheut(?:ti|tanut|unut|ui)\b|pää(?:tynyt|tyi|dy)|pääs(?:syt|tä) käsiksi|vuotan(?:ut|ee)|joutu(?:nut|nee|i\b)|"
    r"tietoon(?:sa|mme)?\b|sai tiedon|saanut tiedon|selvitetään|selvittää|tutkitaan|tutkintapyyn|rikosilmoitu|"
    r"tietosuojavaltuutetulle|epäillyn (?:tieto|kyber))", re.I)
_BREACH_BACKGROUND = re.compile(
    # Not "koulutuksen toimiala", "raportointijärjestelmä" or "tutkimustulokset": those are where it happened.
    r"harjoitu|webinaar|koulutu(?!skuntayht|ksen toimial)|\bopas|vinki|varautu|varaudu|viikko|kysely|hank(?:e|kee)|"
    r"strateg|tilasto|katsau|rapor(?!tointi)|tutkimu(?!stulo)|palkin|tunnustus|palaut(?:et|u)|"
    r"väitös|seminaar|kutsu\b|\bohje|toimintaohje|\bneuvo(?:t|ja|a)?\b|\bKKO\b|\bKHO\b|toimi näin|\bnäin\b|\?|\buhka|\buhat|lakimuutos|lakiesity|"
    r"hallituksen esity|valtuutettu:|kirjallinen kysymys|oikeus\b|oikeuden\b|valitu[sk]|syyte|rikosvahin|"
    # Several breaches at once are a phenomenon: "Tietomurrot yleistyvät", "kyberhyökkäysten määrä".
    r"tietomur(?:rot|to(?:ja|jen|ihin)|roi)|tietovuo(?:dot|to(?:ja|jen|ihin)|doi)|"
    r"(?:loukkau|hyökkäy)(?:kset|ksi|sten|ksien)|tietoturvapoikkeam(?:at|ia|ien|ista)\b", re.I)
_EXPOSED = re.compile(
    r"(?:tieto(?:ja|jen|nsa)?|tiedot|aineisto\w*|henkilötunnu\w*)\b.{0,90}\b(?:päätynyt|vuotan\w*|vaarantu\w*)|"
    r"pääs(?:syt|tä) käsiksi|\bvuotan(?:ut|eet|ee\w*)\b.{0,60}(?:tieto|aineisto|henkilötunnu)", re.I)
# "ulkopuolinen taho on ladannut lomakkeille tallennettuja tietoja" (Fimlab, 22-23 Dec 2026):
# taken data is exposed data, also when the issuer never writes "vuotanut".
_TAKEN = re.compile(
    r"\b(?:ladan(?:nut|neet)|varasta(?:nut|neet)|kopioi(?:nut|neet)|vienyt|vieneet|saanut haltuunsa)\b"
    r".{0,60}\b(?:\w*tieto(?:ja|jen|nsa|jaan)?|\w*tiedot|aineisto\w*|henkilötunnu\w*)\b|"
    r"\b(?:\w*tieto(?:ja|jen)|\w*tiedot|aineisto\w*|henkilötunnu\w*)\b.{0,60}"
    r"\b(?:varastet(?:tu|tiin)|on (?:ladattu|kopioitu|viety))\b", re.I)
# "Tietomurto koski Varhan toimittajatietoja", "työntekijä on katsellut henkilötietoja": data that was
# hit, seen or lost is exposed data, whichever verb the issuer picks.
_HELD_DATA = (r"(?:\w*tieto(?:ja|jen|nsa|jaan|jensa|ihin)|\w*tie(?:dot|toihinsa|doista|doissa)|aineisto\w*|"
              r"henkilötunnu\w*|\w*tilinumero\w*|asiakirj\w*|potilaskirj\w*|tiedosto\w*)")
_BREACH_ACT = r"(?:tietoturva(?:loukkau|poikkeam|hyökkäy)|tietosuojaloukkau|tietomur|tietovuo|kyberhyökkäy)\w*"
_HIT = re.compile(
    r"\b" + _HELD_DATA + r"\b.{0,90}\b(?:joutu(?:nut|neet|nee\w*|i|ivat|a)|pääty(?:i|ivät|ä|nee\w*|neet)|altistu\w*|"
    r"vuoti(?:vat)?|vuotaa|näkyvi(?:llä|in|ssä)|nähtävi(?:llä|lle)|kats(?:el|o)\w*|kadon(?:nut|neet)|kadoksissa|varastet\w*)\b|"
    r"\b(?:kats(?:el|o)(?:nut|neet|ut|lut|lleet|ltu|ttu|i|ivat)|kats(?:ellut|elleet|eltu|ottu|eli|elivat))\b.{0,90}\b" + _HELD_DATA + r"\b|"
    r"\b" + _BREACH_ACT + r"\b.{0,40}\b(?:kosk(?:ee|i|enut)|kohdistu\w*|kohtee(?:na|ksi))\b.{0,90}\b" + _HELD_DATA + r"\b|"
    r"\b" + _HELD_DATA + r"\b.{0,40}\bkohdistu\w*\b.{0,40}\b" + _BREACH_ACT + r"|"
    r"\b(?:joutu|pääty|pääs)\w*\b.{0,60}\b(?:vääriin käsiin|(?:ulkopuolis|sivullis)\w* (?:haltuun|käsiin|tietoon))", re.I)
_IF = re.compile(r"^\W*(?:jos|mikäli)\b", re.I)
_NEGATED = re.compile(r"\b(?:ei|eivät|eikä|epätodennäköis\w*)\b", re.I)
_STOPPED = re.compile(r"pois käytöstä|viiväst|viivet|estää|estänyt|keskeyt|käyttökatko|suljet|"
                      r"rajan(?:nut|neet)\b.{0,40}käyttö|käyttö\w*\b.{0,30}\brajoitet|"
                      r"\bei(?:vät)? ole käytettävissä", re.I)
# "Hyvinvointialueella epäillään tietoturvaloukkausta", "tietomurtoepäily": an organisation's own
# suspicion of an event. A person is suspected "tietomurrosta", and "poliisi epäilee" stays held.
_BREACH_SUSPICION = re.compile(
    r"\bepäillään\s+(?:[\w-]+\s+){0,2}?(?:tietoturvaloukkausta|tietoturvapoikkeamaa|tietosuojaloukkausta|"
    r"tietomurtoa|tietovuotoa|kyberhyökkäystä|tietomurroksi|tietoturvaloukkaukseksi|kyberhyökkäykseksi)\b|"
    r"\bon syytä epäillä\s+(?:tietomurtoa|tietoturvaloukkausta|tietovuotoa|kyberhyökkäystä)\b|"
    r"\b(?:tietomurto|tietovuoto|tietoturvaloukkaus|kyberhyökkäys)epäily\w*", re.I)


# The state's own wording for an incident ("epäilty alueloukkaus"). It accuses no person, so it
# is taken out before the allegation check; the same words about a person stay held.
# Every inflection counts (26 Dec 2026: "vastaavankaltaisia epäiltyjä alueloukkauksia"). Only "epäilty
# drooni-iskusta" is a person: there the word for the act stands in another case than "epäilty".
_STATE_ACT = r"(?:alueloukkau|ilmatilaloukkau|ilmatilan loukkau|drooni-?isku|drooni-?hyökkäy)(?!\w*\s+tekij)\w*"
_STATE_SUSPICION = re.compile(
    r"\bepäil(?:lyi?stä|y(?:t|n|ä|jä|jen|stä|istä)?)\s+" + _STATE_ACT + r"|"
    r"\bepäil[tl]y\w*\s+(?!(?:ilmatilan\s+)?[\w-]+(?:ks[ei]|skui?)st[aä]\b)" + _STATE_ACT + r"|"
    r"\bepäil(?:lään|tiin|ee|evät)\s+(?:[\w-]+\s+){0,3}?[\w-]*(?:kone|aluks|droon|lennok|ohjuks)\w*\s+"
    r"loukanneen \w*\s?(?:ilmatila|aluevesi|alue)\w*|"
    r"\bepäillään loukanneen \w*\s?(?:ilmatila|aluevesi|alue)\w*|"
    r"\bepäillä(?:än|\w*) (?:alueloukkau|ilmatilaloukkau)\w*", re.I)
_STATE_INCIDENT = re.compile(
    r"alueloukkau|ilmatilaloukkau|ilmatilan loukkau|loukan(?:nut|neen) \w*\s?(?:ilmatila|aluevesi|alue)|"
    r"\b(?:ammuttiin|ampu(?:i|ivat|nut|neet)) alas\b|drooni-?isku|drooni-?hyökkäy|"
    r"torjun(?:ut|eet)\b.{0,40}ilmatila|\balas ammut|\bristeilyohju", re.I)
_STATE_INCIDENT_HAPPENED = re.compile(
    r"\b(?:havaits(?:i|ivat)|havaittiin|ammuttiin|ampu(?:i|ivat)|torju(?:i|ivat|ttiin)|torjunut|"
    r"loukan(?:nut|neen)|osu(?:i|ivat|nut)|tapahtu(?:i|nut)|tutkitaan|selvitetään|tutkii|"
    r"räjäyt(?:ti|ettiin)|raivattiin)\b", re.I)
_STATE_BACKGROUND = re.compile(
    r"harjoitu|lakiesity|hallituksen esity|lausun|asetu(?:s|kse)|selvityshenki|kehittämi|yhteistyö|"
    r"tilasto|katsau|raport|tutkimushan|webinaar|seminaar", re.I)
_STATE_MANY = re.compile(r"(?:loukkau|hyökkäy)(?:kset|ksi[aeis]|sten|ksien)|drooni-?isku(?:t\b|j|i[lsnh])", re.I)


def state_incident(title, body):
    """An authority's report of an actual airspace, territorial or drone incident.

    One named in the headline is an event by itself; only a headline about several ("ilmatilaloukkauksiin
    varaudutaan") must also say what happened. On 29 Dec 2026 "TP-UTVA käsitteli venäläisen risteilyohjuksen
    tapausta", which told that Russia had admitted responsibility, scored 0: it used none of the known verbs.
    """
    title, body = title.replace("\u00ad", ""), body.replace("\u00ad", "")
    return bool(_STATE_INCIDENT.search(title) and not _STATE_BACKGROUND.search(title)
                and (not _STATE_MANY.search(title) or _STATE_INCIDENT_HAPPENED.search(title + "\n" + body)))


_VIOLATED = re.compile(r"\bloukanneen\s+((?:Suomen\s+)?(?:ilmatila|aluevesi|alue)[^\n;]{5,160}?\b\d{1,2}\.\d{1,2}\.20\d\d)", re.I)
_INCIDENT_STAGE = re.compile(
    r"(?:tutkin\w*|selvity\w*) (?:on )?(?:valmistunut|valmistui|päättynyt|päättyi)|\bselvisi\b|\bselvinnyt\b|"
    r"\bvahvist(?:ui|unut|aa|i)\b|syyttäj|syyteharkin|\balas\b|\bammut|\bpudon|\bloukkaantu|\bkuol", re.I)


def incident_key(source):
    """The place and time words of a first report, which the ministry and the Border Guard share.

    Both tell the same violation ("loukanneen Suomen ilmatilaa Suomenlahdella, Porvoon edustalla
    perjantai-iltana 25.12.2026"). A finding, a shoot-down or a report three days later is new.
    """
    text = (source.get("title", "") + "\n" + source.get("text", "")).replace("\u00ad", "")
    if not state_incident(source.get("title", ""), source.get("text", "")) or _INCIDENT_STAGE.search(text):
        return None
    published = _event_day(source.get("published_at"))
    told = {" ".join(re.findall(r"\w+", match[1].casefold())): match[1] for match in _VIOLATED.finditer(text)}
    if not published or len(told) != 1:
        return None
    words, phrase = next(iter(told.items()))
    days = {day for day, _ in _dates(phrase, published)}
    if len(days) != 1 or not 0 <= (published - next(iter(days))).days <= 2:
        return None
    return (words, "state-incident", days.pop().isoformat())


# A police force's own report of a serious local event. From 14 to 25 December 2026 every police
# release was held, because the words of any crime report ("epäilee", "henkirikos") also mark
# allegations. The writer and reviewer rules still forbid identifying anyone.
_POLICE_GRAVE = re.compile(
    r"\bhenkiriko|\btapo(?:n|sta|ksi)\b|\btappo|\bmurha|puuko|teräase|ampuma-ase|ampumi|räjäh|"
    r"\bkuol(?:i|lut|emaan|ettava)|\bmenehty|kuolonkolar|työtapaturma|vakava\w* (?:liikenne)?onnettomuu|"
    r"\bohju(?:s|ks)|risteilyohju|\balas am[mp]u|miehittämät\w* ilma-alu", re.I)
_POLICE_EVENT = re.compile(
    _POLICE_GRAVE.pattern + r"|väkivalta(?:rikos|riko|teko|tilan)|väkivallante|ryöst(?!äytymi)|tulipalo|rakennuspalo|"
    r"loukkaantu|siltaonnettomuu|linja-auto kyljellään|poliisioperaatio|poliisitehtävä|"
    r"usean partion tehtävä|uhkau|taskuvar|asuntomur|poliisi varoittaa", re.I)
_POLICE_FOUND = re.compile(r"\b(?:kado(?:nnut|nneeksi|nneen)|kateissa)\b.*\blöyty", re.I)
_POLICE_KILLING = re.compile(r"henkiriko|\btapo(?:n|sta|ksi)\b|\btappo|\bmurha", re.I)
_POLICE_ROUTINE = re.compile(
    r"rattijuop|liikennejuop|päihtyn|valvo|valvont|harjoit|poliisilaitoksen|poliisilla rauhalli|aukiolo|huutokaup|"
    r"oikaisu|syyteharkin|esitutkin|käräjäoikeu|vangi|mielenosoitu|vuosi\w* sitten|(?:tammi|helmi|maalis|huhti|touko|"
    r"kesä|heinä|elo|syys|loka|marras|joulu)kuu(?:ssa|inen)", re.I)
# Children, sexual and family violence, and deaths that may be self-inflicted are never picked
# automatically, whatever else the release says.
_POLICE_PROTECTED = re.compile(
    r"seksuaal|raisk|sukuelim|paritu|ihmiskaup|itsemurh|itsetuho|\blaps(?!etta)|\blaste|alaikäi|"
    r"\btyttö|\btytö|\bpoika|\bpojan|\bpojat|\bpoik(?:ia|ien)|\bnuor(?:i|en|et|ta|ten|ia|uko|ehko)|"
    r"\b(?:\d|1[0-7])(?:\s*[–-]\s*\d+)?[- ]vuoti|vauva|koulun|koulussa|koululla|päiväko|"
    r"lähisuh|parisuh|perhe|puoliso|avopuoli|avovaimo|avomie|vaimo|aviomie|äiti|isänsä|yksityisasun|"
    r"parvekke|junan alle|jäi junan|vainaj|kuolleena|hoivakot|vanhainkod|selviämishoi", re.I)
# "Liikenneonnettomuus Nakkilassa" names a place, not the death of 26 Dec 2026: only the text tells
# how a crash ended. About ten fatal ones were passed over unread from September to December.
_POLICE_CRASH = re.compile(r"onnettomuu|kolar|ulosaj|törmä|suistu|yliaj|päälleaj", re.I)
_CRASH_DEATH = re.compile(r"\bmenehty|\bkuol(?:i|lut|leet|ema)|\bkuolon|\bsurmansa", re.I)
_CRASH_INJURY = re.compile(
    r"\bvakav\w*\s+(?:\w+\s+)?(?:loukkaantu|vammo|henkilövahin)|loukkaantu\w*\s+(?:\w+\s+)?vakava|"
    r"hengenvaaral", re.I)
_CRASH_NOT = re.compile(r"\b(?:ei|eivät|ilman|välty\w*|olisi|vuosittain|vuodessa)\b", re.I)
_POLICE_APPEAL = re.compile(
    r"pyytää (?:\w+ ){0,4}(?:havainto|vihje|yhteydeno|ottamaan|välttämään)|havain(?:toja|noista)|vihjee|varoittaa", re.I)


def _crash_outcome(body):
    told = [part for part in re.split(r"(?<=[.!?])\s+|\n", body) if not _CRASH_NOT.search(part)]
    if any(_CRASH_DEATH.search(part) for part in told):
        return "grave"
    return "event" if any(_CRASH_INJURY.search(part) for part in told) else ""


def police_event(title, body=""):
    """'grave' or 'event' for a police report worth a story; '' keeps the ordinary hold.

    "Kadonnut mies on löytynyt" is one private person's trouble, already over. The writer must decline
    it, so it is not picked: on 29 and 30 Dec 2026 two of them took a round each, the second ahead of a
    town's own data breach. A killing named in the headline still counts.
    """
    if _POLICE_ROUTINE.search(title) or _POLICE_PROTECTED.search(title + "\n" + body):
        return ""
    if _POLICE_FOUND.search(title) and not _POLICE_KILLING.search(title):
        return ""
    if not _POLICE_EVENT.search(title):
        if not _POLICE_CRASH.search(title):
            return ""
        return _crash_outcome(body) if body else "event"  # a bare headline is worth opening
    return "grave" if _POLICE_GRAVE.search(title) else "event"


def is_police(provider):
    return str(provider or "").startswith("poliisi-")


def breach(title, body):
    """A breach the issuer reports as its own event: 'exposed', 'disrupted', 'reported' or ''.

    Guidance, exercises, statistics and restored services are not new breaches, and a sentence that
    denies a leak ("tietoja ei ole vuotanut") never counts as exposure.

    The words only grade the event. On 29 Dec 2026 Varha's and Kuopio's releases passed for no news
    at all, because neither used a known wording for a leak or an outage. Of 48 real releases by public
    bodies since 2020 it missed 29. A breach in the headline is now news by itself.
    """
    title, body = title.replace("\u00ad", ""), body.replace("\u00ad", "")  # ePressi hyphenates words
    lead = title + "\n" + body[:700]
    named = _BREACH.search(title)
    if (not _BREACH.search(lead) or _BREACH_BACKGROUND.search(title)
            or not (_BREACH_HAPPENED.search(title + "\n" + body) if named else _BREACH_TOLD.search(body))):
        return ""
    sentences = re.split(r"(?<=[.!?])\s+|\n", title + "\n" + body)
    if any((_EXPOSED.search(part) or ((_TAKEN.search(part) or _HIT.search(part)) and not _IF.search(part)))
           and not _NEGATED.search(part) for part in sentences):
        return "exposed"
    if _STOPPED.search(body):
        return "disrupted"
    return "reported" if named else ""


# Danger to everyone in an area, told by the body responsible. On 10 Dec 2026 Huittinen told a
# thousand residents to boil their tap water; no rule knew the words, so all six releases scored 0.
_WATER = re.compile(
    r"keittokehotu|(?:juoma|talous|hana|käyttö)?ve(?:si|ttä|den)\b.{0,30}\bkeitettävä|"
    r"(?:juoma|talous|käyttö)ve(?:de|te|si|tt)\w*.{0,60}\b(?:saastu|bakteer|käyttökiel|kielletty|klooraus)|\bvedessä\b.{0,40}\bbakteer|"
    r"veden ?käyttö.{0,40}\bkielletty", re.I)
_WATER_TITLE = re.compile(r"ve(?:si|ttä|den|teen|dessä)|keittokehotu", re.I)
_WATER_OVER = re.compile(
    r"keittokehotu\w*.{0,60}\b(?:pur(?:etaan|ettiin|ettu|kanut|ku)|poist(?:etaan|ettu|unut)|päätty)|"
    r"\bpurkanut\b.{0,30}keittokehotu|(?:käyttää|käytettävissä) (?:taas |jälleen )?normaalisti", re.I)
_WATER_BACKGROUND = re.compile(
    r"harjoitu|vuotta\b|verkosto\w* uusimi|hinna|hinnat|taksa|tutkimu|teknologia|liittouma|vinki|varautu|\bopas", re.I)
_EMERGENCY = re.compile(
    r"\b(?:suur)?(?:tuli|rakennus|teollisuushalli)pal(?:o|on|ossa|osta|oa)\b|\bpaloi\b|räjäh|kaasuvuo|"
    r"\bsortu(?:i|nut|neen)|evakuoi|\bonnettomuu(?:s|den|dessa|desta)\b", re.I)
_EMERGENCY_BACKGROUND = re.compile(
    r"harjoitu|turvallisuu|varautu|ehkäi|kampanja|tilasto|vuosi\w*|tutkinta|tutkimu|koulutu|\bohje|opas|"
    r"muistutta|valvon|tiedote$|kooste|yhteenveto|asiantuntij|suunnitelma|käräjäoikeu|syyte", re.I)
_EMERGENCY_HAPPENED = re.compile(
    r"\b(?:syttyi|syttynee|havaittiin|sattui|tapahtui|sortui|räjähti|evakuoitiin|evakuoitu|sammutet\w*|"
    r"sammutti|siirrettiin|eristetty|rajattu|suljettu)", re.I)
# "Raakavesikaivon epäillään saastuneen" suspects a well, not a person.
_CAUSE_SUSPECTED = re.compile(
    r"\bepäil(?:lään|tiin|ty)\b(?=[^.\n]{0,60}\b(?:saast|johtu|aiheutu|vuota|vuoto|vika|vian|saneeraus|kaivo|putk))|"
    r"(?:lähteeksi|syyksi|syynä|aiheuttajaksi)\s+epäillään", re.I)
_CRIME = re.compile(
    r"poliisi|rikos|rikok|rikoks|tahalla|tuhotyö|ilkival|vahingonte|törkeä|saastutta|sabota|"
    r"\bmie(?:s|stä|hen|het)\b|\bnai(?:nen|sta|sen)\b|\bhenkilö(?:ä|n)\b|\bepäilty\b", re.I)


def public_danger(title, body=""):
    """'water', 'water-over' or 'emergency' for a public body's own notice of a danger; '' otherwise."""
    title, body = title.replace("\u00ad", ""), body.replace("\u00ad", "")
    lead = title + "\n" + body[:900]
    if _WATER_TITLE.search(title) and _WATER.search(lead) and not _WATER_BACKGROUND.search(title):
        return "water-over" if _WATER_OVER.search(title) else "water"
    if (_WATER_TITLE.search(title) and _WATER_OVER.search(title) and "keittokeho" in body[:900].casefold()):
        return "water-over"
    if (_EMERGENCY.search(title) and not _EMERGENCY_BACKGROUND.search(title)
            and (not body or _EMERGENCY_HAPPENED.search(body))):
        return "emergency"
    return ""


# A supreme or administrative court's ruling that reaches beyond its parties (who pays for a bank
# scam, the Länsirata appeals). Criminal cases, leave to appeal and the court's own reports stay out.
_COURT = re.compile(r"korkein oikeus|korkein hallinto-oikeus|hallinto-oikeus|markkinaoikeus|työtuomioistuin", re.I)
_RULING = re.compile(
    r"\b(?:kumosi|hylkäsi|hyväksyi|ratkaisi|ratkaissut|arvioi|linjasi|vahvisti|katsoi|määräsi|kielsi|"
    r"antoi päätöksen)\b", re.I)
_RULING_OUT = re.compile(
    r"valituslu|toimintakertom|tutkimatta|rikos|rikok|rikoks|tuomittiin|tuomion|syyte|vangi|murha|tappo|"
    r"kansanedustaj|entinen|\bns\.", re.I)


def court_ruling(publisher, title):
    return bool(_COURT.search(publisher) and _RULING.search(title) and not _RULING_OUT.search(title))


def _danger_hold(text):
    """The ordinary hold, except that a suspected cause without a crime accuses nobody."""
    return hold(text if _CRIME.search(text) else _CAUSE_SUSPECTED.sub(" ", text))


# In a release about a breach "epäillä" is mostly advice ("Jos epäilee tietojensa väärinkäyttöä") or
# the breach itself. It is an allegation when the sentence also has somebody to accuse.
_ACCUSED = re.compile(
    r"\b(?:\w*(?:j|kk)(?:aa|ää)|\w*mies(?:tä|ten)|naista|henkilöä|lääkäriä|virkamiestä)\b|poliis\w* (?:\w+ ){0,2}epäil|syyttäj|"
    r"\bepäil(?:ty(?:ä|jä|nä)?|lyn|lylle|lyt)\b|vangit|vangin|pidätet|kiinni otet|otettu kiinni", re.I)


def _breach_hold(text):
    """The ordinary hold, without the doubts in a breach release that accuse nobody."""
    parts = re.split(r"(?<=[.!?])\s+|\n", text)
    return hold("\n".join(part if _ACCUSED.search(part) and not _IF.search(part) else re.sub(r"\bepäil\w*", " ", part, flags=re.I)
                          for part in parts))


def breach_story(packet):
    """What breach() says of a packet's primary; '' for sources with rules of their own."""
    primary = (packet.get("sources") or [{}])[0]
    provider = (packet.get("publication_basis") or {}).get("provider")
    if is_police(provider) or provider in ("fmi-warnings", "fintraffic-traffic", "stat", "earnings", "weekly-economy"):
        return ""
    return breach(primary.get("title", ""), primary.get("text", ""))


def wire_rank(title, lead=""):
    """How urgently a press-wire item must be opened: 5 state incident, 4 breach, 0 ordinary.

    A wire opens one release per round. Only the feed's own headline and summary are known then;
    they order the fetch and are never evidence for publication.
    """
    if hold(title):
        return 0
    if _STATE_INCIDENT.search(title) and not _STATE_BACKGROUND.search(title):
        return 5
    if public_danger(title, lead) in ("water", "emergency"):
        return 5
    if not _BREACH_BACKGROUND.search(title) and (
            _BREACH.search(title) or (_BREACH.search(lead) and _BREACH_TOLD.search(lead)
                                      and not re.search(r"muistutta|neuvo|ohje", title, re.I))):
        return 4
    return 0


def hold(text):
    """Headlines are negative signals only, never evidence for publication."""
    text = text.replace("\u00ad", "")  # ePressi hyphenates words
    if _RISK.search(_BREACH_SUSPICION.sub(" ", _STATE_SUSPICION.sub(" ", text))):
        return "sensitive-or-unverified"
    if _ENDED.search(text) and not (
            _ONGOING_OUTAGE.search(text)
            and not re.search(r"\btilanne (?:on )?(?:jo )?ohi\b", text, re.I)):
        return "ended-disruption"
    if _BUS.search(text) and _PIT.search(text) and not re.search(
            r"kiertotie|poikkeusreitti|suljettu|häiriö jatkuu", text, re.I):
        return "incident-without-current-effect"
    return ""


def _dates(text, published):
    for match in _DATE.finditer(text):
        day, month, year, name, long_year = match.groups()
        month = int(month) if month else 1 + _MONTHS.index(name.casefold())
        # A bare "17. joulukuuta" is usable only inside a dated December
        # report. Never silently roll a bare date over New Year.
        if not (year or long_year) and month != published.month:
            continue
        try:
            yield date(int(year or long_year or published.year), month, int(day)), match
        except ValueError:
            continue


@dataclass(frozen=True)
class Milestone:
    kind: str
    day: date

    @property
    def label(self):
        return {"deadline": "Määräpäivä", "revision": "Lähteen ilmoittama julkaisupäivä"}[self.kind]


def milestone(source, draft=None):
    """Require one unambiguous date in context, also in A-cited copy for display."""
    try:
        published = timestamp(source.get("published_at")).astimezone(HELSINKI).date()
    except (TypeError, ValueError):
        return None

    def find(text):
        found = set()
        for day, match in _dates(text, published):
            if day < published:
                continue
            before, after = text[max(0, match.start() - 140):match.start()], text[match.end():match.end() + 40]
            # Do not let a cue in an adjacent sentence or heading date an event.
            prefix = re.split(r"[\n!?]|\.(?=\s+[A-ZÅÄÖ])", before)[-1]
            suffix = re.split(r"[\n.!?]", after)[0]
            if _DEADLINE.search(prefix) and (_LIMIT.search(prefix + suffix)
                                             or re.search(r"\d{1,2}\.\s*[–-]\s*$", prefix)):
                found.add(Milestone("deadline", day))
            if _RELEASE.search(prefix) and _REVISION.search(prefix):
                found.add(Milestone("revision", day))
        return found

    candidates = find(source.get("text", ""))
    if len(candidates) != 1:
        return None
    if draft is not None:
        cited = set()
        for paragraph in draft.get("paragraphs", ()):
            if source.get("id") in paragraph.get("source_ids", ()):
                cited.update(find(paragraph["text"]))
        candidates &= cited
    return next(iter(candidates)) if len(candidates) == 1 else None


def _event_day(value):
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        return timestamp(value).astimezone(HELSINKI).date()
    except (TypeError, ValueError):
        return None


def event_key(packet):
    """Never use an issuer, fetch day or a shared place alone as event identity."""
    source = (packet.get("sources") or [{}])[0]
    incident = incident_key(source)
    if incident:
        return incident
    title = source.get("title", "")
    text = source.get("text", "")
    subject = continuations.subject(packet, {"title": title})
    places = subject.places
    if isinstance(packet.get("place"), str) and packet["place"].strip():
        places = {packet["place"].strip()}
    issue = packet.get("issue_id")
    day = _event_day(packet.get("effective_date") or source.get("effective_date"))
    published = _event_day(source.get("published_at"))
    if _BUS.search(title) and _PIT.search(title):
        issue = "bus-worksite-pit"
        if not day and published:
            dates = {d for d, _ in _dates(title, published)}
            if not dates:
                dates = {d for d, _ in _dates(text[:360], published)}
            if len(dates) == 1:
                day = dates.pop()
            elif not dates:
                # A past-tense report that names the incident weekday, e.g.
                # the second Vantaa report on Saturday. Never use an undated
                # report's publication day as an unconditional event date.
                weekdays = ("maanantaina", "tiistaina", "keskiviikkona", "torstaina",
                            "perjantaina", "lauantaina", "sunnuntaina")
                when = [i for i, word in enumerate(weekdays) if word in text[:360].casefold()]
                if len(when) == 1 and re.search(r"suistui|ajautui|putosi", title, re.I):
                    delta = (published.weekday() - when[0]) % 7
                    if delta <= 2:
                        day = published - timedelta(days=delta)
    elif "inflation" in subject.issues and not issue:
        period = re.search(r"\b(" + "|".join(_MONTHS) + r")kuu(?:ssa|n)?\s+(20\d\d)\b", title, re.I)
        if period:
            issue = "consumer-price-index"
            places = {"Suomi"}
            day = date(int(period[2]), _MONTHS.index(period[1].casefold()) + 1, 1)
    elif not issue:
        for name, pattern in (("urban-park-survey", r"kaupunkipuisto\w*.*kysely|kysely.*kaupunkipuisto"),
                              ("municipal-tax", r"kunnallisvero|kuntavero"),
                              ("school-transport", r"koulukuljetu"),
                              ("water-outage", r"vesikatko|vedenjakelu\w* keskey")):
            if re.search(pattern, title, re.I):
                issue = name
                break
    if issue and not day and published:
        step = milestone(source)
        dates = {d for d, _ in _dates(title, published)}
        if step and step.kind == "deadline":
            day = step.day
        elif len(dates) == 1:
            day = dates.pop()
    if not isinstance(issue, str) or not issue.strip() or len(places) != 1 or not day:
        return None
    return (next(iter(places)).casefold(), issue.strip().casefold(), day.isoformat())


def is_severe_fmi(source, packet=None):
    """Distinguish orange/red (Severe/Extreme) FMI warnings from routine yellow advisories."""
    story_key = str((packet or {}).get("story_key") or
                    ((packet or {}).get("publication_basis") or {}).get("story_key") or "")
    if story_key.endswith((":Severe", ":Extreme")):
        return True
    title = source.get("title", "")
    text = source.get("text", "")
    if _SEVERE_FMI_META.search(text):
        return True
    if _YELLOW_FMI_META.search(text):
        return False
    combined = title + "\n" + text
    if re.search(r"\bkeltai(?:nen|s\w*)\b", combined, re.I) and not re.search(
            r"\b(?:oranssi\w*|punai(?:nen|s\w*)|severe|extreme)\b", combined, re.I):
        return False
    return bool(_SEVERE_FMI_TEXT.search(combined))


def is_major_traffic(source):
    """Whole-road closure, halted traffic or multi-vehicle/major disruption."""
    combined = source.get("title", "") + "\n" + source.get("text", "")
    return bool(_MAJOR_TRAFFIC.search(combined))


def transport_timestamp(source, fallback=None):
    """Return latest known timestamp from explicit Finnish text times or published_at."""
    times = []
    for raw in _TRANSPORT_START_OR_VERSION.findall(source.get("text", "")):
        try:
            times.append(datetime.strptime(raw, "%d.%m.%Y klo %H.%M").replace(
                tzinfo=HELSINKI, fold=0).astimezone(timezone.utc))
        except ValueError:
            continue
    if source.get("published_at"):
        try:
            times.append(timestamp(source["published_at"]).astimezone(timezone.utc))
        except (TypeError, ValueError):
            pass
    return max(times) if times else fallback


def _future_deadlines(source, now):
    """Upcoming registration, application or survey dates for assess(); allows multi-date windows."""
    local_day = now.astimezone(HELSINKI).date()
    try:
        published = timestamp(source.get("published_at")).astimezone(HELSINKI).date()
    except (TypeError, ValueError):
        published = local_day
    text = source.get("title", "") + "\n" + source.get("text", "")
    candidates = list(_dates(text, published))
    for match in _SHORT_DATE.finditer(text):
        if re.search(r"\bklo\s*$", text[max(0, match.start() - 10):match.start()], re.I):
            continue
        day_num, month_num = int(match.group(1)), int(match.group(2))
        year = published.year
        if month_num < published.month and (month_num + 12 - published.month) <= 4:
            year += 1
        try:
            candidates.append((date(year, month_num, day_num), match))
        except ValueError:
            continue
    for match in _DATE.finditer(text):
        day_str, month_str, year_str, name, long_year = match.groups()
        if year_str or long_year or not name:
            continue
        month_num = 1 + _MONTHS.index(name.casefold())
        if month_num < published.month and (month_num + 12 - published.month) <= 4:
            try:
                candidates.append((date(published.year + 1, month_num, int(day_str)), match))
            except ValueError:
                continue
    found = set()
    for day, match in candidates:
        if day < local_day:
            continue
        before = text[max(0, match.start() - 160):match.start()]
        after = text[match.end():match.end() + 60]
        prefix = re.split(r"[\n!?]|\.(?=\s+[A-ZÅÄÖ])", before)[-1]
        suffix = re.split(r"[\n.!?]", after)[0]
        window = prefix + " " + suffix
        if _DEADLINE_EXTRA.search(window) and (
            _LIMIT.search(window)
            or re.search(r"\d{1,2}\.(?:\d{1,2}\.(?:20\d\d)?)?\s*[–-]\s*$", prefix)
            or re.search(r"^\s*[–-]\s*\d{1,2}\.", suffix)
            or re.search(r"\b(?:avoinna|auki|alkaa|käynnissä|aikana|välisenä aikana)\b", window, re.I)
        ):
            found.add(day)
    return sorted(found)


def _has_concrete_schedule(text):
    has_date = bool(
        _DATE.search(text)
        or re.search(r"(?<!klo\s)(?<![\d.])\d{1,2}\.(?:\s*[–-]\s*\d{1,2}\.)?\d{1,2}\.(?!\d)", text, re.I))
    has_hours = bool(re.search(r"\bklo\s+\d{1,2}|aukioloa|avoinna|suljett|poikkeus|poikkeav|palvelee", text, re.I))
    return has_date and has_hours


def _has_concrete_plan(body):
    if len(body.strip()) < 60:
        return False
    has_timing = bool(
        _DATE.search(body)
        or re.search(r"\b(?:alkuvuodesta|keväällä|kesällä|syksyllä|loppuvuodesta|"
                     r"tammi|helmi|maalis|huhti|touko|kesä|heinä|elo|syys|loka|marras|joulu)kuu\w*\s+20\d\d\b|"
                     r"\b(?:keväällä|kesällä|syksyllä|talvella|alkuvuonna|loppuvuonna)\s+20\d\d\b",
                     body, re.I))
    if _QUANTIFIED_PUBLIC.search(body) and (has_timing or re.search(r"\b20\d\d\b", body)):
        return True
    return bool(_DATE.search(body) and re.search(
        r"\b(?:voimaan|alkaa|valmistu\w*|avataan|otetaan käyttöön|käynnist\w*)\b", body, re.I))


def preview(recipe):
    """Order the bounded feed pool before collection. Ties keep provider rotation."""
    if recipe.get("_wire_rank"):
        return recipe["_wire_rank"]
    title = recipe.get("_headline") or recipe.get("title") or unquote(
        urlsplit(recipe["url"]).path).replace("-", " ")
    provider = recipe.get("provider")
    story_key = str(recipe.get("story_key") or "")
    if is_police(provider):
        return {"grave": 5, "event": 4}.get(police_event(title), 0)
    if _STATE_INCIDENT.search(title) and not _STATE_BACKGROUND.search(title):
        return 5
    if (_COST.search(title) or _DEADLINE.search(title) or _DECISION.search(title)
            or _LOCAL_DECISION.search(title) or _BREACH.search(title) or public_danger(title)):
        return 4
    if provider == "fmi-warnings":
        if story_key.endswith((":Severe", ":Extreme")) or re.search(r"\b(?:oranssi|punai)", title, re.I):
            return 4
        return 3
    if provider in ("stat", "weekly-economy", "earnings") or _SERVICE.search(title):
        return 3
    if provider == "fintraffic-traffic":
        return 2
    return 0 if recipe.get("family") == "nasa-modis" else 1


@dataclass(frozen=True)
class Decision:
    audience: tuple[int, str]
    pressure: tuple[int, str]
    addition: tuple[int, str]
    action: tuple[int, str]
    consequence: str
    follow_up: str
    event: tuple | None
    rejection: str = ""

    @property
    def total(self):
        return sum(item[0] for item in (self.audience, self.pressure, self.addition, self.action))

    @property
    def eligible(self):
        return not self.rejection and bool(self.consequence and self.addition[0] and self.total >= 5)


def evidence(packet):
    """Collector and ingest still enforce full freshness, source and reuse policy."""
    from .source_policy import check_sources
    try:
        check_sources(packet)
        basis = packet.get("publication_basis") or {}
        policy = basis.get("policy")
        if packet.get("fixture") is not False or packet.get("private_only") or not basis.get("source_sha256"):
            return False
        if policy == "explainer-sources-v2":
            return packet.get("kind") == "explainer" and packet["sources"][0].get("primary_type") == "official_document"
        if policy not in ("official-text-v1", "earnings-text-v1", "weekly-economy-text-v1"):
            return False
        source = packet["sources"] if policy == "weekly-economy-text-v1" else packet["sources"][0]
        return basis.get("source_fields_sha256") == digest(source)
    except (TypeError, ValueError, KeyError, IndexError):
        return False


def assess(packet, now, events=()):
    """Reasons are private commissioning notes. Evidence may only come from A."""
    primary = (packet.get("sources") or [{}])[0]
    basis = packet.get("publication_basis") or {}
    title = primary.get("title", "")
    body = primary.get("text", "")
    text = title + "\n" + body
    key = event_key(packet)
    step = milestone(primary)
    local_day = now.astimezone(HELSINKI).date()
    delay = (step.day - local_day).days if step else None
    deadline = step and step.kind == "deadline"
    police = police_event(title, body) if is_police(basis.get("provider")) else ""
    # Structured notices, sports and police have their own rules; a newsroom is never a primary.
    hazard = ("" if police or is_police(basis.get("provider"))
              or basis.get("provider") in ("fmi-warnings", "fintraffic-traffic", "stat", "earnings", "weekly-economy")
              else public_danger(title, body))
    danger = ("" if police else hold(basis.get("topic_title", ""))
              or (_danger_hold(text) if hazard else _breach_hold(text) if breach_story(packet) else hold(text)))
    if key and key in events:
        danger = "duplicate-event"
    elif packet.get("kind") == "explainer" and (
            not primary.get("published_at") or now - timestamp(primary["published_at"]) > timedelta(hours=48)):
        danger = "no-new-primary-consequence"
    elif deadline and delay < 0:
        danger = "expired-deadline"
    elif not danger and not evidence(packet):
        danger = "unverified-primary"
    audience = (0, "No defined public audience")
    pressure = (0, "No dated change")
    addition = (0, "No supported comparison or service detail")
    action = (0, "No evidenced reader action")
    consequence = ""
    if not danger:
        provider = basis.get("provider")
        structured = provider in ("fmi-warnings", "fintraffic-traffic")
        money = _COST.search(title)
        comparison = bool(_COMPARISON.search(text)) and len(re.findall(
            r"\d+[,.]?\d*\s*(?:%|prosentt|euro|milj|mrd\b)", text, re.I)) >= 2
        deadlines = [] if deadline else _future_deadlines(primary, now)
        deadline_delay = delay if deadline else ((deadlines[0] - local_day).days if deadlines else None)
        from .selection import sports_packet
        from .official_additional import sports_news_rejection
        sports = sports_packet(packet)
        sports_rejection = sports_news_rejection(title, body) if sports else None
        breached = "" if sports or structured else breach(title, body)
        if sports_rejection:
            danger = sports_rejection
        elif sports:
            audience = (2, 'National competitive sports audience')
            pressure = (1, 'New completed result or federation decision')
            addition = (2, 'Attribute the verified result, selection or decision and its scope')
            consequence = 'A national competitive result or federation decision changes'
        elif structured:
            if provider == "fmi-warnings" and is_severe_fmi(primary, packet):
                audience = (2, "Travellers and residents in the warned areas")
                pressure = (2, "Active or approaching severe weather warning")
                addition = (2, "Pair affected area with the effective interval")
                action = (1, "Check the affected area and warning time")
            elif provider == "fintraffic-traffic" and is_major_traffic(primary):
                audience = (2, "Travellers in the affected areas")
                pressure = (2, "Active major traffic disruption")
                addition = (2, "Pair affected road with the active disruption")
                action = (1, "Check the affected route or detour")
            elif provider == "fmi-warnings":
                audience = (2, "Travellers in the affected areas")
                pressure = (1, "Advisory-level weather warning")
                addition = (1, "Pair affected area with the effective interval")
                action = (1, "Check the affected route or time")
            else:
                audience = (1, "Motorists on the affected road section")
                pressure = (1, "Localized lane disruption")
                addition = (2, "Pair affected road section with the active disruption")
                action = (1, "Check the affected route or lane")
            consequence = "Travel conditions or access change"
            if expired_transport(primary, now):
                danger = "expired-disruption"
        elif provider in ("valtioneuvosto", "sttinfo", "epressi") and state_incident(title, body):
            audience = (2, "Everyone in Finland")
            pressure = (2, "National security incident under investigation")
            addition = (2, "State what is confirmed, by whom, when and where, and what is not yet known")
            action = (2, "Follow the authorities' instructions in the area")
            consequence = "The state reports an airspace or territorial incident"
        elif police:
            appeal = bool(_POLICE_APPEAL.search(text))
            audience = (2, "Residents of the named town or district")
            pressure = (2, "Serious new event") if police == "grave" or appeal else (1, "New local event")
            addition = (2, "State what police confirm, where and when, and what is still open; identify nobody")
            if appeal:
                action = (1, "Contact the police or avoid the area")
            consequence = "Police report a serious event in a named place"
        elif provider == "sttinfo" and court_ruling(primary.get("publisher", ""), title):
            audience = (2, "Everyone in the same position as the parties, or in the affected area")
            pressure = (1, "New court ruling")
            addition = (2, "State what the court decided, why, what follows and whether it can be appealed")
            consequence = "A court settles a question that reaches beyond its parties"
        elif hazard:
            water = hazard != "emergency"
            over = hazard == "water-over"
            audience = (2, "Everyone who lives or works in the affected area")
            pressure = (1, "The restriction ends") if over else (2, "Danger or restriction now")
            addition = (2, "State the exact area, what to do, since when and when the next notice comes")
            action = ((1, "Normal use again; follow any flushing advice") if over else
                      (2, "Boil or fetch water as told") if water else (0, "No evidenced reader action"))
            consequence = ("Tap water in a named area is unsafe or safe again" if water else
                           "A fire, collapse or accident closes or empties a named place")
        elif breached == "exposed":
            audience = (2, "People or companies whose data may be in the wrong hands")
            pressure = (2, "Data already exposed")
            addition = (2, "State whose data, what data and what is still being investigated")
            action = (1, "Watch for misuse of the exposed data")
            consequence = "Data held by a public body has been exposed"
        elif breached == "reported":
            audience = (1, "Users, customers or partners of the public body")
            pressure = (2, "Security breach under investigation")
            addition = (2, "State which system, since when, what is ruled out and what is still unknown")
            consequence = "A public body reports a security breach in its own or a supplier's system"
        elif breached:
            audience = (1, "Payees, customers or partners of the public body")
            pressure = (2, "Service interrupted")
            addition = (2, "State which service is down, since when and what is still unknown")
            consequence = "A security breach interrupts a public body's service"
        elif deadline_delay is not None and _ACTION.search(body):
            audience = (1, "Eligible applicants or local participants")
            pressure = (2 if deadline_delay <= 3 else 1, "Dated closing window")
            addition = (2, "Put the verified action route beside the closing date")
            action = (2, "Respond or apply using the primary source")
            consequence = "A participation or application window closes"
        elif packet.get("weekly_economy") or (packet.get("earnings_baseline") or {}).get("available"):
            audience = (1, "Readers of the economy series")
            pressure = (1, "New reporting period")
            addition = (2, "Show the reproducible change against the historical baseline")
            action = (1, "Compare periods and assumptions")
            consequence = "A new period changes the measured comparison"
        elif (comparison or basis.get("primary_data")) and (_CHANGE.search(text) or money):
            audience = (2, "Households or national series") if money or provider == "stat" else (1, "Local comparison")
            pressure = (1, "New measured change")
            addition = (2, "Compare like units and separate periods or coverage boundaries")
            if money:
                action = (1, "Compare the affected costs")
            consequence = "A measured cost or public indicator changes"
        elif _SERVICE.search(title) and _CHANGE.search(title):
            interrupted = bool(re.search(r"katko|häiriö|poissa käytöstä|suljettu", title, re.I))
            audience = (1, "Users of the named service")
            pressure = (2, "Service interrupted") if interrupted else (1, "Service access changes")
            if _ACTION.search(body):
                addition = (1, "Explain what users can do at the changed service")
                action = (2, "Use the specified service or alternative")
            elif _has_concrete_schedule(text):
                addition = (2, "Detail the affected service dates and opening hours")
                action = (1, "Plan visits or service use around the changed schedule")
            elif _has_concrete_plan(body):
                audience = (2, "Residents affected by the named municipal service or project")
                addition = (2, "Tie the named service or project to verified dates and scope")
            consequence = "A local service changes access"
        elif _LOCAL_DECISION.search(text) and _DATE.search(text) and (
                _QUANTIFIED_PUBLIC.search(body)
                or re.search(r"voimaan|kunnallisvero|kuntavero|talousarvio|budjet", text, re.I)):
            audience = (2, "Residents affected by the adopted municipal decision or budget")
            pressure = (1, "Adopted municipal measure")
            addition = (2, "Pair the adopted decision with its effective date and public scope")
            if money:
                action = (1, "Check the affected municipal rates or services")
            consequence = "Adopted municipal budget or public decision takes effect"
        elif _DECISION.search(text) and re.search(r"voimaan", text, re.I) and _DATE.search(text):
            audience = (2, "National decision with a legal consequence")
            pressure = (1, "Adopted measure")
            addition = (2, "Separate adoption and commencement for the affected group")
            consequence = "National public-interest decision, no immediate personal action required"
    follow_up = (f"{step.kind} {step.day.isoformat()}" if step else
                 "No unambiguous primary-source deadline or scheduled revision")
    return Decision(audience, pressure, addition, action, consequence, follow_up, key, danger)


def expired_transport(source, now):
    """Use collector's explicit Finnish times; expire open-ended traffic notices after 4h."""
    text = source.get("text", "")
    ends = re.findall(r"(?:Ilmoitettu päättymisaika: |–)(\d+\.\d+\.20\d\d klo \d\d\.\d\d) \(Suomen aika\)",
                      text)
    if ends:
        try:
            return all(datetime.strptime(end, "%d.%m.%Y klo %H.%M").replace(
                tzinfo=HELSINKI, fold=0).astimezone(timezone.utc) <= now for end in ends)
        except ValueError:
            return True
    is_traffic = (
        bool(_TRAFFIC_NOTICE.search(text))
        or "tie.digitraffic.fi/" in str(source.get("url") or "")
        or "fintraffic" in str(source.get("publisher") or "").casefold()
        or (bool(re.search(r"\bfintraffic\b", text, re.I)) and bool(
            re.search(r"liikennetiedote|liikennevaikutu|ajokaista|ajorata|tie\s+\d+",
                      source.get("title", "") + "\n" + text, re.I)))
    )
    if not is_traffic or _MULTIDAY_CLOSURE.search(text):
        return False
    latest = transport_timestamp(source)
    if latest is None:
        return True
    return now - latest > _OPEN_TRAFFIC_TTL
