"""Who may supply news through ePressi when the publisher's name does not say it is a public body.

31 Dec 2026: Etelä-Hämeen työllisyysalue warned people who had applied for two fake jobs in its own
listings, and the release was refused as "unknown publisher". The name rule knows the endings somebody
had listed. The newsroom directory would not have helped: the employment areas are not in it.

So an unlisted name is judged by who answers for the release: an office whose contact addresses belong
to a municipality is that municipality's office. A refusal is remembered only while the rules stand.
What is still unknown but was filed by its sender under public bodies is named for the monitor.
"""
import re

# The municipalities' own mail domains, "name.fi". All 308 were looked up on 31 Dec 2026; the ones that
# do not receive mail are left out (nokia.fi is not the town), and Swedish forms in use are included.
MUNICIPAL_DOMAINS = frozenset(name if '.' in name else name + '.fi' for name in """
aanekoski ahtari akaa alajarvi alavieska alavus asikkala askola aura brando eckero enonkoski enontekio
espoo eura eurajoki evijarvi forssa geta haapajarvi haapavesi hailuoto halsua hameenkyro hameenlinna
hamina hankasalmi hanko harjavalta hartola hattula hausjarvi heinavesi heinola helsinki hirvensalmi
hollola huittinen humppila hyrynsalmi hyvinkaa ii iisalmi iitti ikaalinen ilmajoki ilomantsi imatra inari
inkoo isojoki isokyro jakobstad jamijarvi jamsa janakkala jarvenpaa joensuu jokioinen joroinen joutsa
juuka juupajoki juva jyvaskyla kaarina kaavi kajaani kalajoki kangasala kangasniemi kankaanpaa
kannonkoski kannus karijoki karkkila karkola karsamaki karstula karvia kaskinen kauhajoki kauhava
kauniainen kaustinen keitele kemi kemijarvi keminmaa kemionsaari kempele kerava keuruu kihnio kinnula
kirkkonummi kitee kittila kiuruvesi kivijarvi kokar kokemaki kokkola kolari konnevesi kontiolahti
korsholm korsnas koski kotka kouvola kristiinankaupunki kristinestad krs kuhmo kuhmoinen kuopio kuortane
kurikka kustavi kuusamo kyyjarvi lahti laihia laitila lapinjarvi lapinlahti lappajarvi lappeenranta lapua
larsmo laukaa lemi lemland lempaala leppavirta lestijarvi lieksa lieto liminka liperi lohja loimaa loppi
loviisa luhanka lumijoki luumaki mantsala mantta-vilppula mantyharju mariehamn.ax marttila masku
merijarvi merikarvia miehikkala mikkeli muhos multia muonio mustasaari muurame mynamaki myrskyla naantali
nakkila narpes nivala nokiankaupunki nousiainen nurmes nurmijarvi orimattila oripaa orivesi oulainen oulu
outokumpu padasjoki paimio palkane paltamo parainen pargas parikkala parkano pedersore pelkosenniemi
pello perho petajavesi pieksamaki pielavesi pietarsaari pihtipudas pirkkala polvijarvi pomarkku pori
pornainen porvoo posio poytya pudasjarvi pukkila punkalaidun puolanka puumala pyhajarvi pyhajoki pyhanta
pyharanta pyhtaa raahe raakkyla raasepori raisio rantasalmi ranua raseborg rauma rautalampi rautavaara
rautjarvi reisjarvi riihimaki ristijarvi rovaniemi ruokolahti ruovesi rusko saarijarvi sakyla salla salo
sastamala sauvo savitaipale savonlinna savukoski seinajoki sibbo sievi siikainen siikajoki siikalatva
siilinjarvi simo sipoo siuntio sodankyla soini somero sonkajarvi sotkamo sulkava suomussalmi suonenjoki
sysma taipalsaari taivalkoski taivassalo tammela tampere tervo tervola teuva tohmajarvi toholampi
toivakka tornio turku tuusniemi tuusula tyrnava ulvila urjala utajarvi utsjoki uurainen uusikaarlepyy
uusikaupunki vaala vaasa valkeakoski vantaa varkaus vehmaa vesanto vesilahti veteli vierema vihti
viitasaari vimpeli virolahti virrat voyri ylitornio ylivieska ylojarvi ypaja
""".split())

# Public bodies in the ePressi directory (913 newsrooms read on 31 Dec 2026) that the name rule misses.
# Same line as the STT Info review: no municipal companies, no state enterprises that sell.
REVIEWED = frozenset((
    "Elintarvikemarkkinavaltuutetun toimisto",
    "Geologian tutkimuskeskus GTK | Geologiska forskningscentralen GTK",
    "Kansallisarkisto",
    "Lahden seudun liikenne",
    "Mäntsälän kunnan uutishuone",
    "Oikeuspalveluvirasto / Rättstjänstverket",
    "Saamelaiskäräjät - Sámediggi - Sämitigge - Sääʹmteʹǧǧ",
    "Suomen Akatemia",
    "Suomen metsäkeskus - Finlands skogscentral",
    "Tampereen seudun joukkoliikenne",
    "Tietosuojavaltuutetun toimisto",
    "Valtion tieto- ja viestintätekniikkakeskus Valtori",
    "Varsinais-Suomen pelastuslaitos / Egentliga Finlands räddningsverk",
))

# Read and declined. The first three end like an authority ("-keskus") and used to pass as one.
HELD = frozenset((
    "Huoneistokeskus",  # estate agent
    "Autoalan Tiedotuskeskus",  # car trade association
    "Yhteiskunnallisten yritysten osaamiskeskus",  # project of associations
    "Jätekukko",  # municipal company
    "Lounais-Suomen Jätehuolto",  # municipal company
    "Metsähallitus",  # state enterprise
))

PUBLIC_TOPICS = ("kaupungit ja kunnat", "hallitus ja valtio")
FILED = " (filed under public bodies)"


def municipal_office(text):
    """More than half of the different addresses in the release belong to municipalities."""
    people = {a.casefold() for a in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text or "")}
    ours = [a for a in people if any(re.search(r"[@.]" + re.escape(m) + "$", a) for m in MUNICIPAL_DOMAINS)]
    return 2 * len(ours) > len(people)


def unknown(name, topics):
    """The refusal text. A sender that says it is a public body is marked, once, for a decision."""
    filed = any(" ".join(t.casefold().split()) in PUBLIC_TOPICS for t in topics)
    return "unknown publisher: " + name + (FILED if filed and name not in HELD else "")


def still_refused(error, allowed):
    """False when a remembered "unknown publisher" has since been listed: the release may be read again."""
    match = re.search(r"unknown publisher: (.+)$", error)
    return not (match and allowed(match.group(1).removesuffix(FILED)))
