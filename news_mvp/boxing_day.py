"""Boxing Day (26.12.2026) town list for the Christmas guide.

Every row was checked 23.12.2026 on the linked organiser, venue or municipal page.
"""
import html
O, D, C = 'ulkoilu', 'tanssit', 'laulu'
ROWS = [
# horses, races, outdoors, family
(O,'Helsinki','Seurasaari','klo 12–16 tapaninpäivän rekiajelua hevosen kyydissä, kelin mukaan reellä tai kärryillä, ja poniratsastusta. Lähtö Juhlakentältä, ajelu 7 €/henkilö; ajelut perutaan, jos pakkasta on yli 15 astetta. Kioski auki klo 11–16.',[('https://www.seurasaarisaatio.fi/wp/tapahtumat/tapaninpaivan-rekiajelua-5/','Seurasaarisäätiö')]),
(O,'Espoo','Vermo','klo 13–17 Tapaninajot ja koko perheen ravilauantai, ilmainen sisäänpääsy. Ravintolan brunssibuffet on maksullinen.',[('https://vermo.fi/?action=getcontent&amp;eventid=246&amp;type=viewevent','Vermo Areena')]),
(O,'Oulu','Hietasaaren Ponipiha','klo 13–15 koko perheen perinteinen tapaninpäivän tapahtuma (Vaaskiventie 12): talutusratsastusta, pieniä esityksiä, yhteislaulua ja hevosenkengän heittoa. Vapaa pääsy, osa ohjelmasta maksullista.',[('https://tapahtumat.munoulu.fi/fi-FI/page/6b27b11fafd67504d0532ac6','Oulun tapahtumakalenteri')]),
(O,'Joensuu','Kiihtelysvaara, Lummelampi','klo 15 perinteinen tapaninajelu ja glögitarjoilu, maksuton. Järjestäjinä Kiihtelyksen kyläyhdistys ja Vaara-Karjalan seurakunta.',[('https://tapahtumat.joensuu.fi/fi-FI/page/6aed9df39dc0f300077e0c15/tapaninajelu-lummelammella','Joensuun tapahtumakalenteri')]),
(O,'Pöytyä','Yläneen kirkko','klo 14 Kauneimmat Joululaulut ja tapaninpäivän rieha, kirkon pihamaalla rekiajelua (Kirkkokuja 1, Yläne).',[('https://poytyanseurakunta.fi/tapahtumahaku/kauneimmat-joululaulut-ja-tapaninpaivan-rieha-ylaneen-kirkossa-ja-pihapiirissa','Pöytyän seurakunta')]),
(O,'Lieksa','Kolin luontokeskus Ukko','klo 10–15 koko perheen Tapanina tapahtuu -päivä: päänäyttely ilmaiseksi, ulkotulet ja ohjelmaa pihalla klo 11 alkaen. Opastettu Huippujen kierros -perheretki klo 11–12 maksaa 25 €/perhe ja varataan ennakkoon.',[('https://ukko.retkipaikka.fi/fi_FI/ajankohtaista-kolilla/joulun-ajan-aktiviteetit-kolilla-2026','Kolin luontokeskus Ukko')]),
(O,'Turku','Ruissalo','klo 10–14 Turun Ladun perinteinen tapaninkävely telakalta (Hevoskarintie 23) Honkapirtille.',[('https://suomenlatu.fi/tapahtumat/tapaninkavely','Turun Latu, Suomen Latu')]),
(O,'Kokkola','Neristan','klo 15 opastettu kävelykierros vanhassakaupungissa, noin tunti. Lähtö Mannerheiminaukiolta, 10 € käteisellä tai MobilePaylla.',[('https://tapahtumat.kokkola.fi/fi-FI/page/6b0fe2b943e2174f5d49316b','Kokkolan tapahtumakalenteri')]),
(O,'Jyväskylä','Vanha hautausmaa','klo 16–17.30 opastettu kävelykierros kynttilöiden valossa: jouluperinteitä ja joululauluja. Lähtö Tourukadun puoleiselta portilta.',[('https://visitjyvaskyla.fi/tapahtuma/b3842453-78ef-4aae-893c-18056f3a7536','Visit Jyväskylä Region')]),
(O,'Forssa','jäähalli','klo 12–16 tapaninpäivän yleisöluistelut, maksuton. Mailallinen vuoro on harjoitushallissa, ja siellä on kypäräpakko.',[('https://www.forssa.fi/tapahtumakalenteri/?eventid=13692','Forssan kaupunki')]),
(O,'Kauhava','jäähalli','maksuttomat koko perheen luistelut: klo 11–13 ilman mailoja ja klo 13–15 mailojen kanssa. Kypärä on pakollinen.',[('https://kauhava.fi/tapahtuma/joulunajan-luistelut-2/','Kauhavan kaupunki')]),
(O,'Huittinen','jäähalli Telilä Areena','klo 16–18 jäädisco, 3 €.',[('https://www.huittinen.fi/tapahtumat/jaadisco-26-12-klo16-00-18-00/','Huittisten kaupunki')]),
(O,'Haapavesi','Kylpyläsaari','klo 11–14 kaikille avoin ja maksuton avantosauna (uimapuku päällä).',[('https://suomenlatu.fi/tapahtumat/avantosauna-2','Haapaveden Latu, Suomen Latu')]),
(O,'Pello','jäähalli','klo 14–17 Pellon Kiekon tapaninpäivän turnaus.',[('https://www.pello.fi/ajankohtaista/tapahtumat/pekin-tapaninpaivan-turnaus-jaahallilla.html','Pellon kunta')]),
(O,'Puolanka','liikuntahalli','klo 10–15 tapaninpäivän sählyturnaus.',[('https://puolanka.fi/tapahtuma/tapaninpaivan-sahlyturnaus/','Puolangan kunta')]),
(O,'Kolari','Ylläs','klo 11 alkaen Tapsanpäivän ulkoilut: vapaata salibandya Ylläs Express -hissin ala-aseman vieressä (Iso-Ylläksentie 44).',[('https://yllas.fi/tapahtumat/tapsanpaivan-ulkoilut/','Ylläs')]),
(O,'Ylivieska','Toimitalo Pietari','klo 12–21 maksuton lautapelitapahtuma pääasiassa yli 16-vuotiaille (Terveystie 11, B-ovi).',[('https://pohde.fi/tapahtumat/tapaninpaivan-lautapelailut/','Ylivieskan tapahtumakalenteri, Pohde')]),
(O,'Kemi','Galleria Meän Kulma','galleria auki klo 11–17, vapaa pääsy; kutistemuovityöpaja klo 12–16, materiaalit 15 € (Nahkurinkatu 9).',[('https://www.kemi.fi/tapahtumat/galleria-mean-kulman-jouluspesiaali-tapaninpaiva/','Kemin kaupunki')]),
(O,'Mänttä-Vilppula','Serlachius','museot auki klo 11–18, taidesaunan yleisövuorot klo 15–19 (varaa ennakkoon).',[('https://serlachius.fi/joulu','Serlachius')]),
(O,'Kerava','Taide- ja museokeskus Sinkka','vapaa pääsy 26.–31.12. (suljettu ma 28.12.).',[('https://sinkka.fi/uutiset/joulukuun-ja-vuodenvaihteen-aukioloajat','Sinkka')]),
(O,'Savonlinna','Riihisaari','museo auki klo 10–17, samoin joka päivä 6.1. asti.',[('https://www.savonlinna.fi/tekemista-riihisaaressa-vuodenvaihteessa/','Savonlinnan kaupunki')]),
(O,'Tampere','Sara Hildénin taidemuseo','auki klo 10–18.',[('https://sarahildenintaidemuseo.fi/etusivu/info/aukioloajat','Sara Hildénin taidemuseo')]),
(O,'Tampere','Nokia Arena','klo 17 jääkiekon Liigan ottelu Tappara–KooKoo.',[('https://www.tappara.fi/','Tappara')]),
# dances
(D,'Alavieska','Viri','klo 19–23 Heikki Koskelo yhtyeineen, 22 €.',[('https://gramofoni.fi/tanssipaikat/alavieskan-viri','Alavieskan Viri')]),
(D,'Aura','Auran Nuortentalo','klo 19–24 Komiat ja Albert Salminen Trio. Liput vain ennakkoon, 30 €.',[('https://aurannuortentalo.fi/tanssit','Auran Nuortentalo'),('https://gramofoni.fi/tapahtumat/albert-salminen-trio-aura-26-12-2026/','Gramofoni')]),
(D,'Haapavesi','Ainalin nuorisoseura','klo 16–19 Eläkeliiton kaikille avoimet tapaninpäivätanssit, Kalle Ylisirniö.',[('https://www.haapavesi.fi/tapahtumat/4323','Haapaveden kaupunki')]),
(D,'Haapavesi','Tuhannen Taalan Paikka','klo 19–22 tapaninpäivän kansanmusiikkijamit (Urheilutie 54).',[('https://www.haapavesi.fi/tapahtumat/4345','Haapaveden kaupunki')]),
(D,'Hanko','Milou','klo 15 Miloun tapanintanssit (Satamakatu 2), vapaa pääsy.',[('https://hanko.fi/tapahtumat/miloun-tapanintanssit/','Hangon kaupunki')]),
(D,'Harjavalta','V2 – Viihteen Valtatie','Oskar Lehtinen &amp; Kajo ja Törmälä Bros. Tarkista kellonaika tanssipaikalta.',[('https://v-2.fi','V2 – Viihteen Valtatie')]),
(D,'Ii','Kuivaniemen Nuorisoseura','klo 19–23 Ässät, 20 € (Kirkonkyläntie 17).',[('https://www.vkkmedia.fi/wp-content/uploads/2026/11/iisanomat-14-2026-ja-kuivalainen-joulu-2026-4.pdf','Kuivaniemen Seuran ilmoitus, IiSanomat'),('https://assat-orkesteri.net/keikka/kuivaniemi-lauantai/','Ässät')]),
(D,'Iisalmi','Työväentalo','klo 18–21.30 Eläkeliiton tapanintanssit, Minna Äikäs Band, 15 €.',[('https://iisalmi.elakeliitto.fi/tapahtumat/tapanintanssit-26-12-2026','Eläkeliiton Iisalmen yhdistys')]),
(D,'Ikaalinen','Ikaalinen Spa','klo 20 alkaen Tapaninpäivän Tähtitanssit, Nina Åkerman &amp; Mantra, 18–20 €.',[('https://ikaalinenspa.fi/tapahtumat-keikat/heikki-koskelo-and-helmi','Ikaalinen Spa &amp; Resort')]),
(D,'Joensuu','Joku-talo','klo 19–23 Nina ja Harri Piiroinen &amp; Virtuoosit, tanssikurssi klo 18. Liput 22 € ovelta.',[('https://tapahtumat.pohjois-karjala.fi/fi-FI/page/6af4c69ccd4b5000074c6309','Pohjois-Karjalan tapahtumakalenteri')]),
(D,'Karkkila','Pikkupässi','klo 19 Mika Antero &amp; Slipover.',[('https://www.karkkilalainen.fi/paikalliset/10054666','Karkkilalainen')]),
(D,'Kauhajoki','Aronkeidas','klo 19.30–00.30 Johanna Rantsi &amp; Mojova ja Ari Salo, 25 €.',[('https://www.aronkeidas.fi/','Aronkeidas')]),
(D,'Kauhava','Härmän Kylpylä','klo 20.30 tapaninpäivän tanssit, 12 €.',[('https://harmankylpyla.fi/wp-content/uploads/2026/11/Joulun-ohjelma-2026.pdf','Härmän Kylpylä')]),
(D,'Kemi','Cafe &amp; Bar Ankkuri','klo 19 alkaen Kaikkien aikojen keikka, mm. Ville Liimatainen &amp; Ajomiehet, 25 €.',[('https://www.kemi.fi/tapahtumat/kaikkien-aikojen-keikka/','Kemin kaupunki')]),
(D,'Kouvola','Elimäen-Vilppulan nuorisoseura','klo 15–18.30 Essi Leppäkoski ja Orkesteri, 15 €.',[('http://www.elimaenvilppulanns.com/tanssit.html','Elimäen-Vilppulan nuorisoseura')]),
(D,'Kuopio','Kylpylähotelli Rauhalahti','klo 20 Heidi Pakarinen, 19 € (Katiskaniementie 8).',[('https://www.hellokuopio.fi/tapahtuma/tapanintanssit-heidi-pakarinen/','Hello Kuopio')]),
(D,'Lahti','Uudenkylän seurantalo','klo 17–21 Sari Koivikko &amp; Kuunhopea (Sähkötie 2, Uusikylä).',[('https://www.uudenkylanseurantalo.fi/tapahtumat','Uudenkylän seurantalo'),('https://visitlahti.fi/etusivu/tapahtumat','Visit Lahti')]),
(D,'Lapua','Latosaari','klo 19 Tomi Markkola ja Joonas Erkkilä (Huhtalantie 94).',[('https://lapua.fi/tapahtumia/tapaninp%C3%A4iv%C3%A4n-tanssit/','Lapuan kaupunki')]),
(D,'Lohja','Tanhuhovi','klo 19–23.30 Sami Rosholm ja Sävel, 20 € ovelta (Raviradankatu 64).',[('https://tanhuhovi.fi','Tanhuhovi')]),
(D,'Mäntsälä','Seurojentalo','klo 15 päivätanssit, Saska Helmikallio &amp; Norolan pojat, 16 € (Huvitie 3).',[('https://tapahtumat.mantsala.fi/fi-FI/page/6ad8983111107a04a77cf94d','Mäntsälän tapahtumakalenteri')]),
(D,'Nurmijärvi','Ruusulinna','klo 19–24 Kari Hirvonen &amp; Onnentähti ja Pirita Niemenmaa &amp; MiSio, 23 €.',[('https://ruusulinna.net/ohjelma','Ruusulinna')]),
(D,'Pieksämäki','Kari Tapio Paalupaikka, Veturitallit','klo 19–23 Ari Lavu &amp; Wire.',[('https://www.pieksamaki.fi/tapahtumat/','Pieksämäen kaupunki')]),
(D,'Pielavesi','Suojala','klo 15–19 Sami Soininen &amp; Erkki Räsänen.',[('https://pielavesi.fi/tapahtumat','Pielaveden kunta')]),
(D,'Pori','Punainen Kukko (PK)','klo 22–04 Remix, 10 €, ikäraja 20.',[('https://tapahtumat.pori.fi/tapahtuma/system4qkyv0eqqz/','Porin tapahtumakalenteri')]),
(D,'Raahe','Kapteenin Kulma ja Paja','klo 18 alkaen Tapsan bileet: trubaduuri Overhouse klo 19 ja 21, Pajassa Ostbass klo 23.',[('https://raaheguide.fi/tapahtuma/tapsan-bileet-26-12/','Raahe Guide')]),
(D,'Salo','Lehmiranta','klo 19 Anitta Mattila duo.',[('https://lehmiranta.fi/tapahtumat/tapaninpaivan-tanssit-26-12-2026-anitta-mattila-duo/','Lehmiranta')]),
(D,'Sastamala','Kiikoisten seurantalo','klo 20–23 Sjömanin pojat ja karaoketanssit klo 01 asti, 10 €, ikäraja 18.',[('https://tapahtumat.tampere.fi/fi-FI/page/6b2828e9ed64af0007a007a5','Pirkanmaan tapahtumakalenteri')]),
(D,'Seinäjoki','Wanha Mestari','klo 19–22 Anneli Mattila (Keskuskatu 6).',[('https://www.seinajoki.fi/tapahtumat/tapaninpaivan-tanssit/','Seinäjoen kaupunki')]),
(D,'Somero','Teeriharju','klo 13–16.45 Focus &amp; Sakke Kotilainen, 15 € (Salontie 962).',[('https://teeriharju.fi/tanssit/focus-sakke-kotilainen-10','Teeriharju')]),
(D,'Sotkamo','Naapurinvaaran Huvikeskus, Vuokatti','ovet klo 19: Pirttijoki, Mika Lappalainen &amp; Onnentekijät ja karaoke, 22 €.',[('https://napis.fi/','Naapurinvaaran Huvikeskus')]),
(D,'Suomussalmi','Ämmänsaaren työväentalo','klo 20–23.45 Kyösti Allan, baarissa karaoke.',[('https://suomussalmi.fi/fi/ajankohtaista/kulttuuripalvelut/kulttuurikatsaus-joulukuuhun','Suomussalmen kunta')]),
(D,'Ulvila','Ulvilan Nuorisoseurantalo','Päivi Tuomi &amp; Petri Forsman, 16 €. Tarkista kellonaika järjestäjältä.',[('https://www.ulvilannuorisoseura.net/tanssit-talolla','Ulvilan Nuorisoseura')]),
(D,'Utajärvi','Rokua','klo 20.45 alkaen Merja Juutinen Duo, vapaa pääsy.',[('https://www.rokua.com/tapahtumat/merja-juutinen-duo','Rokua Health &amp; Spa')]),
(D,'Vaasa','Sky Bar &amp; Terrace','klo 20–04 Boxing Day -tapanintanssit, kahdeksan dj:tä, 8 €.',[('https://www.vaasa.fi/tapahtumat/boxing-day-tapanintanssit-26-12-2026/','Vaasan kaupunki')]),
(D,'Vantaa','Puistokulma','klo 16–20.30 Pekkaniskan Pojat, fuskukurssi klo 15 (Talkootie 4).',[('https://puistokulma.fi/sunnuntaitanssit','Puistokulma')]),
(D,'Vesanto','Simolan palvelukeskus','klo 13 Mauri ja Jonna (Simolantie 16).',[('https://vesanto.fi/tapahtuma/tapanintanssit-simolassa/','Vesannon kunta')]),
(D,'Virrat','Tarjanteen talo','klo 16–20 tapaninpäivän karaoketanssit (Virtaintie 35).',[('https://www.virrat.fi/tapahtumakalenteri?eventid=2749','Virtain kaupunki')]),
# songs, concerts, churches
(C,'Turku','Luostarinmäki','klo 15 Tapaninlaulajaiset: vanhat tapaninveisut kaikuvat museokorttelin kujilla. Sisältyy pääsylippuun; museo suosittelee ostamaan lipun ennakkoon.',[('https://kalenteri.turku.fi/fi-FI/page/6ac492f9f2e7ba04a39c3fb2','Turun tapahtumakalenteri')]),
(C,'Turku','Maarian kirkko','klo 10 tapaninpäivän joululaulukirkko.',[('https://turunseurakunnat.fi/tapahtumahaku/tapaninpaivan-joululaulukirkko/','Turun seurakunnat')]),
(C,'Ikaalinen','Luhalahden kirkko','klo 16 Waloa-kvartetin joulukonsertti, vapaa pääsy, ohjelma 10 €.',[('https://www.facebook.com/1526689567558703_1576589724651972','Ikaalisten kylät, Facebook')]),
(C,'Leppävirta','Leppävirran kirkko','klo 18 tapaninpäivän konsertti, ohjelma 10 €.',[('https://leppavirta.fi/tapahtuma/26-12-tapaninpaivan-konsertti/','Leppävirran kunta')]),
(C,'Lumijoki','kirkko','klo 12–14 tapaninpäivän maakirkko.',[('https://www.lumijoki.fi/event/tapaninpaivan-maakirkko/','Lumijoen kunta')]),
(C,'Mänttä-Vilppula','Kolhon rantateatteri','klo 15 kaikenikäisten luontokirkko ja joululauluja (Postitie 5).',[('https://mantta-vilppulanseurakunta.fi/tapahtumat/2026-12-26/tapaninpaivan-luontokirkko','Mänttä-Vilppulan seurakunta')]),
(C,'Paimio','Mikaelintalo','klo 18 Kauneimmat Joululaulut -messu.',[('https://paimionseurakunta.fi/tapahtumat/2026-12-26/kauneimmat-joululaulut-messu-mikaelintalon-kirkkotilassa','Paimion seurakunta')]),
(C,'Rovaniemi','kirkko','klo 15 tapaninpäivän messu, jossa lauletaan Kauneimpia Joululauluja (Yliopistonkatu 2).',[('https://www.visitrovaniemi.fi/events-around-christmas-time','Visit Rovaniemi')]),
(C,'Tampere','kirkot','joululaulumessut: Tuomiokirkko ja Viinikan kirkko klo 10, Hervannan ja Pispalan kirkko klo 11. Aleksanterin kirkossa Kauneimmat Joululaulut klo 17–18.',[('https://tampereenseurakunnat.fi/tapahtumat/joulunaika/tapaninpaiva','Tampereen seurakunnat')]),
(C,'Valkeakoski','Sääksmäen kirkko','klo 18–19.30 Ritvalan köörin joulukonsertti (Kirkkovainiontie 10).',[('https://www.valkeakoski.fi/tapahtumat/tapaninpaivan-konsertti/','Valkeakosken kaupunki')]),
]

TITLE = 'Tapaninpäivän tapahtumat 26.12.2026 paikkakunnittain'
GROUPS = (
    (O, 'Tapaninajelut, ravit, ulkoilu ja perhetapahtumat'),
    (D, 'Tapanintanssit ja keikat 26.12.2026'),
    (C, 'Joululaulut, konsertit ja kirkot tapaninpäivänä'),
)
_ORDER = str.maketrans({'å': '{', 'ä': '|', 'ö': '}'})


def _key(row):
    return row[1].lower().translate(_ORDER), row[2].lower().translate(_ORDER)


def town_lists(rows, groups):
    """One heading and one alphabetical town list for each group of events."""
    parts = []
    for group, heading in groups:
        items = []
        for _, town, venue, text, sources in sorted((r for r in rows if r[0] == group), key=_key):
            links = ', '.join(f'<a href="{url}" rel="noopener noreferrer">{credit}</a>' for url, credit in sources)
            items.append(f'<li><strong>{html.escape(town)}</strong>, {venue}: {text} ({links})</li>')
        parts.append(f'<h3>{heading}</h3><ul>' + ''.join(items) + '</ul>')
    return ''.join(parts)


def section():
    towns = len({row[1] for row in ROWS})
    return (f'<p>Tapaninpäivä on lauantai 26.12.2026. Tähän on koottu {len(ROWS)} yleisölle avointa tapahtumaa '
            f'{towns} paikkakunnalta: hevosajeluja, tapanintansseja, luistelua, konsertteja ja kirkkoja. Tiedot on '
            'tarkistettu järjestäjien, kuntien ja tapahtumapaikkojen sivuilta 23.12.2026. Lista ei ole täydellinen, '
            'ja sää voi perua ulkotapahtuman, joten tarkista tilanne järjestäjältä ennen lähtöä.</p>'
            + town_lists(ROWS, GROUPS))
