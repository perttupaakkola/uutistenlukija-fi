"""Epiphany (loppiainen) 6.1.2027: the town list of events and the opening hours, a section of the Christmas guide.

It has no address of its own: on 26 Dec 2026 ChatGPT's search had not taken in one new page of ours in four days,
while it re-read this guide daily.

Every event row was read 25.12.2026 and again 31.12.2026 on the linked organiser, venue, parish or municipal page. Calendars on the
Localhub/Townbase platform show structured clocks several hours early to an automated reader, so a clock from them is
taken only from the organiser's own text. Opening hours: data/loppiainen_aukiolo_2027.json (engine/epiphany_hours.py).
Before a release run engine/epiphany_recheck.py and refresh the hours.
"""
import html
import json
import re
from pathlib import Path

from .boxing_day import _key

PAGE_TITLE = 'Loppiainen 6.1.2027: tapahtumat paikkakunnittain, kaupat auki ja bussit'
TITLE = 'Loppiaisen tapahtumat 6.1.2027 paikkakunnittain'
HOURS_TITLE = 'Kaupat auki loppiaisena 6.1.2027'
UPDATED = '2027-01-01'
ANCHOR = 'loppiainen'
SHOWN_FROM = '2026-12-27T00:00:00+02:00'
# New Year is over: this list leads the guide until the evening of the day itself.
LEAD_FROM = '2027-01-01T23:00:00+02:00'
OVER_FROM = '2027-01-06T23:00:00+02:00'
CHECKED = '31.12.2026'
HOURS = json.loads((Path(__file__).resolve().parent.parent / 'data/loppiainen_aukiolo_2027.json').read_text(encoding='utf-8'))
LEISURE = json.loads((Path(__file__).resolve().parent.parent / 'data/loppiainen_vapaa_2027.json').read_text(encoding='utf-8'))
POOLS_TITLE = 'Uimahallit auki loppiaisena 6.1.2027'
MUSEUMS_TITLE = 'Museot auki loppiaisena 6.1.2027'
ENGLISH_TITLE = 'In English: Epiphany in Finland, 6 January 2027'
ALKO = 'https://www.alko.fi/fi/palvelut/asiointi-myymalassa/aukioloajat'
HOK = 'https://hok-elanto.fi/artikkeli/joulun-ja-uuden-vuoden-aukioloajat-2026'
POSTI = 'https://www.posti.fi/ajankohtaista-postilla/postin-aukioloajat-jouluna-ja-loppuvuoden-pyhina-2026'
V, U, D, K, E = 'valot', 'ulkoilu', 'tanssit', 'konsertit', 'aatto'
ROWS = [
# lights and fires
(V, 'Aura', 'Aurajoen matkailutie', 'klo 17–20 Loppiaisvaloajelu. Sisupuistossa (Turuntie 2 B) jätkänkynttilöitä, tulitaiteilija ja kioski.', [('https://aurajoentie.fi/loppiaisvaloajelu27', 'Aurajoentie')]),
(V, 'Oripää', 'Mahdollisuuksien aukio', 'klo 17 tulitaiteilijan esitys, kahvia ja makkaraa klo 20 asti (Turuntie 1). Kirkossa klo 19 loppiaishartaus ja Kauneimpia Joululauluja.', [('https://aurajoentie.fi/loppiaisvaloajelu27', 'Aurajoentie')]),
(V, 'Pöytyä', 'Aurajoen matkailutie', 'klo 17–20 Loppiaisvaloajelu: valoteoksia Turuntien varrella, tulitaiteilija Haverissa noin klo 18.15 ja kirkossa loppiaiskonsertti klo 17.', [('https://aurajoentie.fi/loppiaisvaloajelu27', 'Aurajoentie')]),
(V, 'Lieto', 'Vilkkimäen Studio', 'Loppiaisvaloajelun kohde klo 17–20: valaistu meijeri, nuotioherkkuja ja ohjelmaa perheille (Vilkkimäentie 5).', [('https://aurajoentie.fi/loppiaisvaloajelu27', 'Aurajoentie')]),
(V, 'Marttila', 'Härkätie', 'klo 16–20 loppiaistulet. Ajosuunnaksi toivotaan Tarvasjoelta Koskelle.', [('https://marttila.fi/tapahtuma/harkatien-loppiaistulet/', 'Marttilan kunta')]),
(V, 'Somero', 'Hämeen Härkätie', 'loppiaistulet syttyvät tien varteen illan hämärtyessä: ulkotulia, jäälyhtyjä ja roihuja. Tarkista kellonaika kylien omista ilmoituksista.', [('https://www.somero.fi/tapahtumakalenteri/?eventid=1033', 'Someron kaupunki')]),
(V, 'Hattula', 'Hämeen Härkätie', 'klo 16 alkaen loppiaistulet: tienvarsi valaistaan sään salliessa ulkotulin ja jäälyhdyin.', [('https://hattula.fi/joulu/', 'Hattulan kunta')]),
(V, 'Hämeenlinna', 'Renko, Nummenkylä', 'klo 16–19 loppiaiskahvila Härkätien loppiaistulien palaessa (Hämeen Härkätie 4151).', [('https://visithame.fi/event/6b18f1acc0872e0007cfb823', 'Visit Häme'), ('https://www.hameenkylat.fi/avoimet-joulukylat/', 'Hämeen Kylät')]),
(V, 'Jokioinen', 'rantabulevardi, Nirpanpuisto', 'klo 18–20.30 Loppiaistulet, koko perheen ulkoiluilta: mehua, makkaraa ja lettuja.', [('https://www.jokioinen.fi/tapahtumakalenteri/?eventid=388', 'Jokioisten kunta')]),
(V, 'Forssa', 'Kalliomäki', 'klo 16–19 loppiaiskävely soihtujen ja jouluvalojen keskellä. Reitti kulkee 11 linjalla.', [('https://visithame.fi/event/6941441c1fc9c500075e384f', 'Visit Häme')]),
(V, 'Paimio', 'keskusta (Vista)', 'klo 17–18.30 juhlavalokulkue: valaistuja kuorma-autoja ja muita ajoneuvoja, päätepiste Jokipuisto.', [('https://www.paimio.fi/event/juhlavalokulkue/', 'Paimion kaupunki')]),
(V, 'Helsinki', 'keskusta', 'klo 17–22 Lux Helsingin viimeinen ilta. Teokset ovat Rautatientorin, Kaisaniemenpuiston, Senaatintorin ja Kauppatorin välillä, vapaa pääsy.', [('https://luxhelsinki.fi/info/', 'Lux Helsinki')]),
(V, 'Helsinki', 'Havis Amandan aukio', 'klo 11–19 Mantan joulutorin ja luistinradan viimeinen päivä, vapaa pääsy.', [('https://mantanjoulutori.fi/', 'Mantan joulutori')]),
(V, 'Espoo', 'Tapiola', 'klo 16–22 Tapiolan valot -valopolun viimeinen ilta.', [('https://www.espoo.fi/fi/uutiset/2026/12/espoossa-juhlitaan-uuttavuotta-windows95manin-esityksella-ja-valoteoksilla', 'Espoon kaupunki')]),
(V, 'Vantaa', 'Myyrmäen kirkko', 'klo 16–22 valaistun joulumetsän viimeinen ilta, vapaa pääsy. Kerhopäädyn ikkunoissa on lasten jouluikkunat (Uomatie 1).', [('https://tapahtumat.vantaa.fi/fi-FI/page/6b1bef713f5cb004a6fea2a4', 'Vantaankosken seurakunta, Vantaan tapahtumakalenteri')]),
(V, 'Pori', 'keskusta', 'klo 18–22 VALON Porin viimeinen ilta: mm. Raatihuoneenpuisto, Keski-Porin kirkko ja Pohjoispuisto.', [('https://www.pori.fi/uutinen/valon-pori-kutsuu-keskustaan-uudenvuodenaatosta-loppiaiseen/21/12/2026/', 'Porin kaupunki')]),
(V, 'Tampere', 'keskusta', 'Valoviikkojen viimeinen päivä: valaistuja kohteita voi katsella loppiaiseen asti.', [('https://valoviikot.tampere.fi/', 'Tampereen kaupunki')]),
(V, 'Mynämäki', 'Asmandian laavu', 'klo 16 Hyvästit joululle: lauletaan pois jouluvalot, tarjoilua, ilmainen.', [('https://tapahtumat.mynamaki.fi/fi-FI/page/6ae9c750f172774729cec943', 'Mynämäen tapahtumakalenteri')]),
(V, 'Kuopio', 'Puijo', 'Puijon Joulupolun viimeinen päivä. Iltaisin polulle on pieni pääsymaksu.', [('https://www.puijopeak.fi/tiedotteet/puijon-joulupolku-aukeaa-11-12-2026-hienoimpana-kuin-koskaan/', 'Puijo Peak')]),
# outdoors, children, museums
(U, 'Turku', 'Parkin kenttä', 'klo 11–13.30 loppiaisluistelut: omatoimista luistelua, ohjelmaa ja glögiä, vapaa pääsy.', [('https://kalenteri.turku.fi/fi-FI/page/6af40044e180f84a7c5ad0e3', 'Turun kaupunki')]),
(U, 'Seinäjoki', 'jääurheilukeskus, iso tekojää', 'klo 14–16 maksuton Jääjuhla: taitoluistelua, temppurata, poniajelua ja kasvomaalausta. Pakkasraja −15 astetta.', [('https://www.seinajoki.fi/tapahtumat/jaajuhla-3', 'Seinäjoen kaupunki')]),
(U, 'Parkano', 'jäähalli', 'klo 14–18 loppiaisen jäädisko.', [('https://parkano.fi/tapahtuma/loppiaisen-jaadisco/', 'Parkanon kaupunki')]),
(U, 'Pori', 'iso tekojäärata', 'klo 16.30–19 Jääurheilupäivät: lajikokeiluja ja jäädisko, maksuton.', [('https://opiluistelemaan.fi/jaaurheilupaivat/osallistu/', 'Suomen Taitoluisteluliitto')]),
(U, 'Espoo', 'Matinkylän tekojää', 'klo 18–21 kuutamoluistelu, järjestäjänä Espoon Taitoluisteluklubi.', [('https://opiluistelemaan.fi/jaaurheilupaivat/osallistu/', 'Suomen Taitoluisteluliitto')]),
(U, 'Lieto', 'Tarvasjoen jäähalli', 'klo 17.45–18.30 maksuton luistelu- ja kiekkoiluvuoro.', [('https://www.lieto.fi/lieto/tapahtumat/luistelua-tarvasjoen-jaahallilla/', 'Lieto')]),
(U, 'Hyvinkää', 'Suomen Rautatiemuseo', 'klo 10–16 loppiaistapahtuma tavaraliikenteestä: opastukset klo 10.30, 11.30 ja 13.30, filmejä ja matkalaukkurata lapsille. Kuuluu museolippuun.', [('https://rautatiemuseo.fi/rtm-event/loppiainen', 'Suomen Rautatiemuseo')]),
(U, 'Riihimäki', 'Suomen Erä- ja metsästysmuseo', 'klo 10–14 Loppiaistulet: tuli kodassa, omat eväät mukaan.', [('https://visithame.fi/event/6b1144cd230f4c00072168a9', 'Visit Häme')]),
(U, 'Forssa', 'luontomuseo', 'klo 12–16 talviluontopäivä: lähiluontoretki klo 12, sisällä ohjelmaa lapsille.', [('https://luontomuseo.fi/tapahtuma/loppiaisen-talviluontopaiva-6-1-2027/', 'Forssan luontomuseo')]),
(U, 'Heinola', 'Aschanin talo', 'klo 12–15 loppiaiskahvit 1700-luvun tapaan, vapaa pääsy, kahvista kerätään maksu.', [('https://www.heinola.fi/tapahtumat/loppiaiskahvit-kivalterin-talolla/', 'Heinolan kaupunki')]),
(U, 'Rauma', 'Lönnströmin kotimuseo', 'klo 12–16 joulukattaus vielä esillä.', [('https://museot.fi/tapahtumat?museokortti=0&amp;topic_90=1', 'Museot.fi')]),
(U, 'Espoo', 'Museo Leikki, WeeGee', 'klo 11–12.30 Kuueläin-työpaja, klo 13.30–14.30 kurkkumopon ajokoulu ja klo 14.30–16 heijastinpaja. Pääsymaksu.', [('https://museoleikki.fi/fi/joululoma', 'Museo Leikki')]),
(U, 'Vantaa', 'Håkansbölen kartanomuseo', 'klo 11–18 kartanon joulun viimeinen päivä, opastus klo 17. Liput 16/8 €, alle 18-vuotiaat maksutta (Kartanontie 1).', [('https://tapahtumat.vantaa.fi/fi-FI/page/6ac506f6f2e7ba04a39d9138', 'Vantaan kaupunginmuseo')]),
(U, 'Helsinki', 'StepUp, Kaikukatu', 'klo 11–15 lasten loppiaisrieha: ilmaisia tanssin kokeilutunteja.', [('https://www.stepupschool.fi/', 'StepUp')]),
(U, 'Oulu', 'Tanssikeskus Citydance', 'klo 13 alkaen avoimet ovet: maksuttomia tanssitunteja lapsille, nuorille ja aikuisille (Tyrnäväntie 16 D).', [('https://citydance.fi/tapahtuma/avoimet-ovet-6-1-2027', 'Citydance')]),
(U, 'Lempäälä', 'Ideapark, Ilopark', 'klo 12–14 lasten disco, 5 €.', [('https://lempaala.ideapark.fi/tapahtumat/iloparkin-jouluohjelma-4/', 'Ideapark')]),
(U, 'Kirkkonummi', 'Masalan kirkko', 'klo 13.30–15 lasten loppiainen: askartelua, leikkiä ja kahvio, ehtoolliskirkkohetki klo 15. Maksuton.', [('https://tapahtumat.kirkkonummi.fi/fi-FI/page/6af5905e23508e000727e2b0', 'Kirkkonummen tapahtumakalenteri')]),
(U, 'Jämijärvi', 'Yliluoman kotieläinpiha', 'klo 10–12, 5 €. Kyläyhdistyksen grillikahvio paikalla (Yliluomantie 5).', [('https://jamijarvi.fi/tapahtumat/yliluoman-kotielainpiha-avoinna/', 'Jämijärven kunta')]),
(U, 'Paimio', 'hiihtotunneli Finnfoam Paippi', 'klo 9–11 maksuton hiihtovuoro paimiolaisille. Omat sukset mukaan.', [('https://www.paimio.fi/event/avoin-hiihtovuoro-paimiolaisille-finnfoam-paipissa-loppiaisena/', 'Paimion kaupunki')]),
(U, 'Naantali', 'kaupungintalon edusta', 'klo 13–15 kaikille avoin loppiaiskävely, ei ilmoittautumista.', [('https://www.suomenlatu.fi/tapahtumat/loppiaiskavely-6-1-2027/', 'Armonlaakson Vaeltajat, Suomen Latu')]),
(U, 'Nokia', 'Pyhäjärven ranta', 'klo 13–15 loppiaisen lintukävely, lähtö kylpylähotelli Edenin pysäköintipaikalta.', [('https://www.sll.fi/nokia/tapahtuma/loppiaisen-lintukavely/', 'Suomen luonnonsuojeluliitto')]),
(U, 'Nokia', 'uimahalli', 'peuhupäivä klo 12–15, halli auki klo 12–20.', [('https://nokiankaupunki.fi/tiedotteet/joulunajan-ohjelma-nokian-uimahallissa', 'Nokian kaupunki'), ('https://visitnokia.fi/tapahtumat/tapahtumakalenteri/', 'Visit Nokia')]),
(U, 'Vaasa', 'Onkilahti', 'klo 10–14 joulukuuset kututuroiksi: tuo aito kuusi upotettavaksi jään alle ahvenille.', [('https://www.vaasa.fi/tapahtumat/joulukuuset-kututuroiksi-tapahtuma-vaasassa-06-01-2027-klo-10-14/', 'Vaasan kaupunki')]),
(U, 'Pyhäjärvi', 'Emoniemen kalasatama', 'klo 10–14 suurahvenpilkki, aikuiset 15 €, nuoret ilmaiseksi. Järjestetään, jos jää kantaa.', [('https://www.pyhajarvi.fi/fi/tapahtumat/yleinen-suurahvenpilkki-opcup-13', 'Pyhäjärven kaupunki')]),
(U, 'Ylivieska', 'Huhmari', 'klo 11–15 Keski-Pohjanmaan hiihdon maakuntaviesti, joka hiihdetään jo 74. kerran (Huhmarintie 165).', [('https://pohde.fi/tapahtumat/maakuntaviesti-2027', 'Pohjois-Pohjanmaan hyvinvointialue')]),
(U, 'Siikalatva', 'Piippolan koulukeskus', 'kunnan elokuvapäivä, vapaa pääsy: klo 13 Elio (K7) ja klo 15 Humiseva harju (K16). Keskustie 29.', [('https://siikalatva.fi/tapahtuma/loppiaisen-elokuvanaytokset/', 'Siikalatvan kunta')]),
(U, 'Kemi', 'Satamakonttorin sauna', 'klo 16–21 loppiaissauna meren rannalla, 14 €, perhelippu 30 €.', [('https://www.kemi.fi/tapahtumat/loppiaissauna-satamakonttorilla', 'Kemin kaupunki')]),
(U, 'Tohmajärvi', 'Sivistyskeskus Ahjo', 'klo 10–15 kaikille avoin hyvinvointipäivä, vapaa pääsy.', [('https://vartsi.net/hyvinvointipaiva-loppiaisena-tohmajarvella-evaita-parempaan-arkeen-ja-pysyvaan-elamantapamuutokseen/', 'Värtsilän Kisa')]),
(U, 'Tampere', 'Nokia Arena', 'klo 17 jääkiekon Liigan ottelu Tappara–Ässät.', [('https://assat.com/ottelut', 'Porin Ässät')]),
(U, 'Helsinki', 'Veikkaus Arena', 'klo 15 jääkiekon Liigan ottelu Jokerit–Pelicans.', [('https://www.jokerit.fi/ottelut', 'Jokerit')]),
(U, 'Rauma', 'Äijänsuon jäähalli', 'klo 18.30 jääkiekon Liigan ottelu Lukko–JYP.', [('https://liiga.fi/fi/ohjelma?sarja=runkosarja&amp;kausi=2026-2027', 'Liiga')]),
(U, 'Turku', 'Gatorade Center', 'klo 18.30 jääkiekon Liigan ottelu TPS–Sport.', [('https://hc.tps.fi/fi-fi/article/uutiset/liigan-otteluohjelma-kaudelle-20262027-julkaistu/1814', 'HC TPS')]),
(U, 'Espoo', 'Vermon ravirata', 'loppiaisravit, ensimmäinen lähtö klo 13.30 (koelähtö klo 13), ilmainen sisäänpääsy.', [('https://vermo.fi/fi-fi/article/uutiset/hevari-winter-bonukseen-kolme-karsintaeraa-loppiaisravit-kayntiin-klo-13/1415/', 'Vermo')]),
(U, 'Oulu', 'Ouluhalli', 'klo 15.45 pesäpallon talvisarjan ottelu Lippo–Jokilaakson Pesäkuula.', [('https://events.liveto.io/organizers/oulun-lippo-naiset', 'Oulun Lippo Naiset')]),
(U, 'Kangasniemi', 'Kangasniemi-sali, kunnantalo', 'klo 15 koko perheen ilmaisnäytös: animaatioelokuva Ella Bella Bingo, ikäraja S (Otto Mannisen tie 2).', [('https://www.kangasniemi.fi/tapahtumat/ella-bella-bingo-kangasniemen-pelastakaa-lapset-ryn-paikallisyhdistyksen', 'Kangasniemen kunta')]),
(U, 'Urjala', 'jäähalli', 'klo 13–16 maksuton yleisöluistelu: ilman mailoja klo 13–14.30, mailat sallittu klo 14.30–16 (Vanhajärventie 25).', [('https://www.urjala.fi/tapahtumakalenteri/?eventid=1391', 'Urjalan kunta')]),
(U, 'Kemijärvi', 'Wirta-Areena', 'klo 10–21 jäähallin joululoman viimeinen aukiolopäivä: luistelua ja kiekkoilua. Tarkista yleisövuorot varauskalenterista.', [('https://kemijarvi.fi/tapahtumat/joululoman-jaaliikuntaa-wirta-areenalla-23-12-2026-6-1-2027/', 'Kemijärven kaupunki')]),
(U, 'Helsinki', 'Musiikkitalo', 'klo 10–16 konserttisalin avoimet ovet: omatoiminen kierros 20–30 minuuttia, vapaa pääsy.', [('https://musiikkitalo.fi/konsertit-ja-tapahtumat/konserttisalin-avoimet-ovet-6-1-2027/', 'Musiikkitalo')]),
(U, 'Keuruu', 'Kulttuuritalo Kimara', 'klo 14–15.30 musiikkinäytelmä Valheiden Kapakka Valhalla 2, liput ovelta 10 € (Koulutie 3 C).', [('https://keuruu.fi/tapahtumat/valheiden-kapakka-valhalla-2-4/', 'Keuruun kaupunki')]),
(U, 'Kiuruvesi', 'Hulluviiman huoneteatteri', 'klo 15 Hulluviiman lyhytnäytelmät, liput Lippu.fi:stä (Kirkkokatu 14).', [('https://lippu.fi/cityd/kiuruvesi-833', 'Lippu.fi')]),
(U, 'Valkeakoski', 'urheilutalo', 'klo 16 naisten Futsal-Liigan ottelu Mad Max–FC Seinäjoki (Apiankatu 7).', [('https://www.valkeakoski.fi/tapahtumat/naisten-futsal-liigan-ottelu-mad-max-fc-seinajoki/', 'Valkeakosken kaupunki')]),
# dances
(D, 'Hattula', 'Kouvalan maamiesseurantalo', 'klo 16–19 kaksi orkesteria: Next Monday ja Jaana Saaristo, 15 € (Hyrväläntie 771).', [('https://visithame.fi/event/6b034baa8e81bc0007edf1a4', 'Etelä-Hattulan maa- ja kotitalousseura, Visit Häme')]),
(D, 'Hollola', 'Hämeenkosken Seurala', 'klo 17–21 loppiaisiltamat: näytelmä Seitsemän sisarusta ja tanssit, 15 € käteisellä (Asikkalantie 1).', [('https://hollola.fi/tapahtumat/loppiaisiltamat/', 'Hollolan kunta')]),
(D, 'Hollola', 'Nuorisoseurantalo Kukko', 'klo 13–16 loppiaisiltamat: tanssi- ja musiikkiesityksiä, kahvit ja lopuksi tanssit, Liljankukat. Lippu 15 €, alle 16-vuotiaat 10 € (Vanha Tampereentie 124).', [('https://hollola.fi/tapahtumat/perinteiset-loppiaisilmat-kukossa/', 'Hollolan kunta')]),
(D, 'Ikaalinen', 'Ikaalinen Spa', 'klo 20.30–01 Hurma, osa Tanssistartti-viikkoa, 25 €.', [('https://tanssikurssit.fi/tapahtuma/tanssistartti', 'Tanssistartti'), ('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Kangasala', 'Nuorisoseuran Pirtti', 'klo 12–15.45 päivätanssit, Pepe Niilahden yhtye (Tapulintie 6).', [('https://kangasalan.elakkeensaajat.fi/tapahtumat/tanssit-56/', 'Kangasalan Eläkkeensaajat'), ('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Kouvola', 'Elimäen-Vilppulan nuorisoseura', 'klo 13–16.30 päivätanssit, Helena Lerkkanen ja Mika Heikkinen, 10 €.', [('http://www.elimaenvilppulanns.com/tanssit.html', 'Elimäen-Vilppulan nuorisoseura')]),
(D, 'Kouvola', 'Myllykosken Seuratalo', 'klo 19–23 Leif Lindeman &amp; Rosette, 22 €.', [('https://gramofoni.fi/tanssipaikat/', 'Gramofoni')]),
(D, 'Laihia', 'Kylänpää, Laihian ylipään nuorisoseura', 'klo 13–17 päivätanssit, Arvo Pienimäki ja Rami Loukola, 15 €.', [('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Liperi', 'Pärnätupa', 'ovet klo 17, musiikki klo 18: Jouni Laasonen &amp; Oscu, 15 €. Sisään vain ennakkolipulla, ikäraja 18.', [('https://parna.fi/tapahtumat/loppiaistanssit', 'Pärnätupa')]),
(D, 'Loimaa', 'ViihdeFarmi', 'klo 13–17 Tino Ahlgren ja Jere Toivonen, sitten karaokea, 15 € (Oripääntie 1120).', [('https://viihdefarmi.fi/', 'ViihdeFarmi')]),
(D, 'Mäntsälä', 'Seurojentalo', 'klo 13–16.30 Doris Taipale, 15 € käteisellä, sisältää kahvin (Huvitie 3).', [('https://tapahtumat.mantsala.fi/fi-FI/page/68f223ef4eca2e0585368119', 'Mäntsälän tapahtumakalenteri'), ('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Nokia', 'Kerhola', 'klo 17–22 Energia, 20 €.', [('https://www.tanssiin.fi/tanssilavat/kerhola/', 'Tanssiin.fi')]),
(D, 'Oulu', 'Oulunsuun Pirtti', 'klo 13–15.45 päivätanssit, Timo Jääskelä, 13 €.', [('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Sastamala', 'Häijään Krouvi', 'klo 17–21 Mouhijärven Eläkkeensaajien loppiaistanssit (Rieniläntie 1).', [('https://mouhijarven.elakkeensaajat.fi/tapahtumat/loppiaistanssit/', 'Mouhijärven Eläkkeensaajat')]),
(D, 'Somero', 'Teeriharju', 'klo 13–16.45 Tomi Markkola &amp; Kipinä, 15 €.', [('https://teeriharju.fi/', 'Teeriharju')]),
(D, 'Tampere', 'Ravintola Suoma', 'klo 16–19 Iloiset loppiaistanssit, 14 €, kahvitarjoilu.', [('https://ravintolasuoma.fi/product/iloiset-loppiaistanssit-2027', 'Ravintola Suoma')]),
(D, 'Ulvila', 'Nuorisoseurantalo', 'klo 17–21 Sami Rosholm ja Petri Forsman, 16 € (Välmäntie 6).', [('https://tanssi.net/cal/events/2027/01/06/', 'tanssi.net')]),
(D, 'Vantaa', 'Puistokulma', 'musiikki klo 16–20.30, Ari Lavu &amp; Wire, tanssikurssi klo 15. Lippu 20 €.', [('https://puistokulma.fi/sunnuntaitanssit', 'Puistokulma')]),
(D, 'Vaasa', 'tanssikoulu Kipinä', 'klo 15–19 Loppiaisen tanssimaraton: eri lajien tanssitunteja aikuisille, tunti 14 € tai koko päivä 35 €, ilmoittautuminen ennakkoon (Artellikuja 4).', [('https://www.vaasa.fi/tapahtumat/loppiaisen-tanssimaraton/', 'Vaasan kaupunki')]),
# concerts and churches
(K, 'Helsinki', 'Finlandia-talo', 'klo 14 Loppiaisen Strauss-konsertti, Lohjan kaupunginorkesteri (myös ti 5.1. klo 19).', [('http://tmgevents.fi/wp-content/uploads/TMG-Loppiaisen-Strauss-konsertit-2027.pdf', 'TMG Events')]),
(K, 'Helsinki', 'Mikael Agricolan kirkko', 'klo 18 Loppiaisen valoa: Maria Ylipää ja jouluorkesteri.', [('https://www.helsinginseurakunnat.fi/meilahdenseurakunta/tapahtumat/loppiaisenvaloa-konserttimikaelagricolankirkossa', 'Helsingin seurakunnat')]),
(K, 'Helsinki', 'Malmin kirkko', 'noin klo 15.15 Kauneimmat Joululaulut messun jälkeen.', [('https://www.helsinginseurakunnat.fi/tapahtumat/kauneimmatjoululaulutmalminkirkossa6.1.', 'Helsingin seurakunnat')]),
(K, 'Espoo', 'Tapiolan kirkko', 'klo 16 Loppiaisen Kauneimmat Joululaulut.', [('https://kauneimmatjoululaulut.fi/tapahtumat/loppiaisen-kauneimmat-joululaulut/', 'Kauneimmat Joululaulut')]),
(K, 'Kerava', 'kirkko', 'klo 16 orkesterikonsertti: Beethovenia ja Madetojaa, vapaa pääsy, ohjelma 15 €.', [('https://www.keravanseurakunta.fi/tapahtumat/2027-01-06/loppiaisen-orkesterikonsertti', 'Keravan seurakunta')]),
(K, 'Loppi', 'kirkko', 'klo 18 Valoa kohti: Encore ja Lopen Mieslaulajat.', [('https://lopenseurakunta.fi/tapahtumahaku/valoa-kohti-loppiaiskonsertti/', 'Lopen seurakunta')]),
(K, 'Raasepori', 'Tammisaaren kirkko', 'klo 18 Spira Ensemblen loppiaiskonsertti, ohjelma 25 €, lapset ja opiskelijat 15 €.', [('https://spiraensemble.fi/2026/11/spiras-traditionella-trettondagskonserter-2/', 'Spira Ensemble')]),
(K, 'Turku', 'Mikaelinkirkko', 'klo 17 loppiaisen iltamusiikki.', [('https://turunseurakunnat.fi/tapahtumahaku/loppiaisen-iltamusiikki/', 'Turun ja Kaarinan seurakunnat')]),
(K, 'Turku', 'Pyhän Henrikin taidekappeli', 'klo 18 Trio Usva: Kaamoskuvia.', [('https://www.taidekappeli.fi/events/pianotrio-usvan-loppiaiskonsertti/', 'Pyhän Henrikin Ekumeeninen Taidekappeli')]),
(K, 'Kaarina', 'kirkko', 'klo 18 Fourtune Cello Quartet ja valoteos, vapaa pääsy.', [('https://turunseurakunnat.fi/tapahtumahaku/fourtune-cello-quartetin-loppiaiskonsertti/', 'Turun ja Kaarinan seurakunnat')]),
(K, 'Raisio', 'kirkko', 'klo 15 loppiaisen urkukonsertti, Arttu Selonen, vapaa pääsy.', [('https://www.raisionseurakunta.fi/tapahtumat/2027-01-06/tietajat-tietaa-loppiaisen-urkukonsertti', 'Raision seurakunta')]),
(K, 'Sauvo', 'kirkko', 'klo 18 Sauvon musiikkijuhlien avajaiset: Monteverdiä, Kuninkaantien muusikot, 25 €.', [('http://sauvonmusiikkijuhlat.fi', 'Sauvon musiikkijuhlat')]),
(K, 'Salo', 'Perniön kirkko', 'klo 16 loppiaiskonsertti, Erja Lyytinen. Liput ennakkoon Lippu.fi:stä.', [('https://www.salonseurakunta.fi/tapahtumat/2027-01-06/loppiaiskonsertti-pernion-kirkossa', 'Salon seurakunta')]),
(K, 'Marttila', 'kirkko', 'klo 14.30 yhteislaulutilaisuus ennen loppiaistulien syttymistä.', [('https://www.salonseurakunta.fi/tapahtumat/2027-01-06/yhteislaulutilaisuus-loppiaisen-iloa-ja-valoa-uskon-toivon-ja-rakkauden-savelin', 'Salon seurakunta')]),
(K, 'Loimaa', 'Heimolinna', 'klo 15 loppiaiskonsertti, Kimpasa ja Metsämaan koulun Lucia-kuoro, 15 € käteisellä sisältää kahvin.', [('https://www.jaakolantaide.fi/yleinen/loppiaiskonsertti-6-1-2027-heimolinnassa/', 'Jaakolan Taide')]),
(K, 'Rauma', 'Unajan seurakuntakoti', 'klo 13 kauden viimeiset Kauneimmat Joululaulut (Unajantie 332).', [('https://raumanseurakunta.fi/kauneimmat-joululaulut-kutsuvat-joulun-aitoon-tunnelmaan-ympari-raumaa', 'Rauman seurakunta')]),
(K, 'Uusikaupunki', 'Pyhämaan seurakuntakoti', 'klo 16 Kauneimmat Joululaulut vielä kerran.', [('https://uudenkaupunginseurakunta.fi/tapahtumahaku/kauneimmat-joululaulut-viela-kerran-p', 'Uudenkaupungin seurakunta')]),
(K, 'Hämeenlinna', 'Lammin seurakunta', 'klo 13–14 loppiaiskonsertti, Aimo Pesonen ja Elvi-Maria Veijonen, maksuton. Tarkista paikka seurakunnalta.', [('https://visithame.fi/event/6b22af01ed64af00079f6178', 'Visit Häme')]),
(K, 'Tampere', 'Finlaysonin kirkko', 'klo 14 ja 15 koko perheen soiva joulukuvaelma, 20 minuuttia, vapaa pääsy.', [('https://tampereenseurakunnat.fi/tapahtumahaku/soiva-joulukuvaelma-kuka-han-on/1/', 'Tampereen seurakunnat')]),
(K, 'Tampere', 'Aleksanterin kirkko', 'klo 18 Harjun Kamarikuoro ja Pirkanmaan Barokki: Monteverdiä, 25/20 €.', [('https://tampereenseurakunnat.fi/tapahtumahaku/varhaisbarokin-juhlaa-loppiaiseen/', 'Tampereen seurakunnat')]),
(K, 'Tampere', 'Lielahden kartano, Hiedanranta', 'klo 18 loppiaisen iltasoitto kartanon parvekkeelta, Suistamon Sähkö, noin 10 minuuttia, maksuton. Avoimet ovet kartanossa klo 17–18.', [('https://tapahtumat.tampere.fi/fi-FI/page/6b225e55d10cb900070ff06c', 'Tampereen tapahtumakalenteri')]),
(K, 'Vesilahti', 'kirkko', 'klo 17–18.30 Kolmen kuninkaan näytelmä, vapaa pääsy.', [('https://vesilahti.fi/tapahtumat/kolmen-kuninkaan-naytelma-2', 'Vesilahden kunta')]),
(K, 'Vihti', 'Selki', 'klo 16 loppiaisen Kauneimmat Joululaulut Selin monitoimitalossa (Selintie 529).', [('https://www.selki.fi/', 'Selin kyläyhdistys')]),
(K, 'Ikaalinen', 'Luhalahden kirkko', 'klo 18 loppiaiskonsertti.', [('https://ikaalinen.fi/tapahtumat/loppiaiskonsertti-luhalahden-kirkossa', 'Ikaalisten kaupunki')]),
(K, 'Heinola', 'kirkko', 'klo 16 loppiainen lähetykselle: Sauli ja Jaana Ahvenjärvi, joululauluja.', [('https://heinolanseurakunta.fi/tapahtumahaku/loppiainen-lahetykselle-musiikki-ilta/', 'Heinolan seurakunta')]),
(K, 'Lahti', 'Mukkulan kirkko', 'klo 10 messu ja sen jälkeen lounas ja lähetystapahtuma (ti 5.1. klo 18 Eve &amp; Ossi).', [('https://kohtaamispaikka.info/loppiaistapahtuma/', 'Kohtaamispaikka')]),
(K, 'Kotka', 'Kymin kirkko', 'klo 16 loppiaiskonsertti.', [('https://kotka-kyminseurakunta.fi/toimintaa/musiikki/', 'Kotka-Kymin seurakunta')]),
(K, 'Lappeenranta', 'Lappeen Marian kirkko', 'klo 11 messu ja sen jälkeen seurakuntien yhteinen loppiaisjuhla, joulupuuroa ja -lauluja.', [('https://lappeenrannanseurakunnat.fi/tapahtumahaku/loppiaisjuhla/', 'Lappeenrannan seurakunnat')]),
(K, 'Jyväskylä', 'Villa Rana', 'klo 15–16 lastenmusiikkiorkesteri Loiskis esittelee soittimia (Seminaarinkatu 13).', [('https://events.liveto.io/events/suuri-soitinesittelykonsertti-2', 'Loiskis'), ('https://www.villarana.fi/tapahtumat/', 'Villa Rana')]),
(K, 'Jyväskylä', 'Paviljonki', 'klo 15 Jyväskylä Sinfonia: JAZZinfonia, 36 €.', [('https://www.paviljonki.fi/tapahtuma/jyvaskyla-sinfonia-jazzinfonia/', 'Paviljonki')]),
(K, 'Joensuu', 'kirkko', 'klo 18 Canzonetta-kuoro: Buxtehude, Bach ja Vivaldin Gloria, vapaa pääsy, ohjelma 15 €.', [('https://www.canzonetta.fi/', 'Canzonetta')]),
(K, 'Enonkoski', 'luostari', 'klo 11–14 loppiaisohjelmaa ja messu. Ota sisäkengät mukaan.', [('https://www.luostariyhteiso.fi/events/event/loppiaistapahtuma-ja-messu-luostarissa-6-1-2027/', 'Enonkosken luostariyhteisö')]),
(K, 'Kuopio', 'Männistön kirkko', 'klo 11 messu, jossa lauletaan Kauneimpia Joululauluja.', [('https://kuopionseurakunnat.fi/tapahtumahaku/loppiaisen-kauneimmat-joululaulut-messu/', 'Kuopion seurakunnat')]),
(K, 'Kokkola', 'Lohtajan kirkko', 'klo 18 Heli Huuki ja Teemu Santalo, vapaa pääsy, ohjelma 10 €.', [('https://www.lohtajanseurakunta.fi/tapahtumat/2027-01-06/loppiaiskonsertti', 'Lohtajan seurakunta')]),
(K, 'Vaasa', 'Luther-talo', 'klo 16 Wasa sångargille -seniorikuoron konsertti.', [('https://tapahtumat.sley.fi/74851', 'Sley')]),
(K, 'Kaskinen', 'Bladhin talo', 'klo 16–18 Rauhan tähti, So what -kuoron joulukonsertti.', [('https://visitkaskinen.fi/fi/rauhan-tahti', 'Visit Kaskinen')]),
(K, 'Närpiö', 'Norrnäsin rukoushuone', 'klo 18 Trettondagsfest: Göran Stenlund ja Gerbykvartetten (ruotsiksi).', [('https://slef.fi/evenemang/41937/', 'SLEF')]),
(K, 'Reisjärvi', 'kristillinen opisto', 'loppiaispäivät 5.–6.1.: loppiaisena perhepyhäkoulu klo 12 ja keskustelu klo 13.', [('https://www.rkropisto.fi/tapahtumat-ja-palvelut/loppiaispaivat/', 'Reisjärven kristillinen opisto')]),
(K, 'Oulu', 'Koskelan seurakuntakoti', 'klo 17 Kauneimmat Joululaulut (Mertatie 6).', [('https://oulunseurakunnat.fi/tapahtumahaku/kauneimmat-joululaulut-16', 'Oulun seurakunnat')]),
(K, 'Rovaniemi', 'Kulttuuritalo Korundi', 'klo 16 sopraano Barbara Hannigan ja pianisti Bertrand Chamayou.', [('https://korundi.fi/fi/kavijalle/tapahtumakalenteri/resitaali-barbara-hannigan-bertrand-chamayou', 'Korundi')]),
(K, 'Kittilä', 'Marian kappeli, Levi', 'klo 19 loppiaisen iltakirkko.', [('https://www.levi.fi/tapahtumat/loppiaisen-iltakirkko/', 'Levi')]),
(K, 'Pietarsaari', 'Svenska Gården', 'klo 18 Trettondagskonsert: Nykarleby Manskör ja vieraat, 20 €, väliajalla kahvitarjoilu (ruotsiksi).', [('https://events.osterbotten.fi/fi/tapahtumat/nayta/62393', 'Pohjanmaalla tapahtuu')]),
(K, 'Lohja', 'Pyhän Laurin kirkko', 'klo 18 Lohjan Laulupäivien perinteinen loppiaiskonsertti.', [('https://suomenkylat.fi/ajankohtaista/tapahtumat/avoimet-joulukylat/lohja-lohjan-laulupaivien-loppiaiskonsertti', 'Suomen Kylät')]),
(K, 'Mänttä-Vilppula', 'Mäntän kirkko', 'klo 18–19.20 Pekka Ruuskan konsertti Kai sä odotat mua vielä (Länsitorikatu 2).', [('https://manttavilppula.fi/tapahtuma/pekka-ruuskan-konsertti-kai-sa-odotat-mua-viela/', 'Mänttä-Vilppulan kaupunki')]),
(K, 'Kitee', 'kirkko', 'klo 17 Lavrenchukin perheen joulukonsertti: laulua, harmonikkaa, kanteletta ja viulua.', [('https://keskikarjalanseurakunta.fi/tapahtumahaku/lavrenchukin-perheen-joulukonsertti/', 'Keski-Karjalan seurakunta')]),
(K, 'Pihtipudas', 'pääkirkko', 'klo 14–15 suurkuoron joulukonsertti: Pihtiputaan ja Kinnulan kuorot sekä Vox Solenne, vapaa pääsy.', [('https://visitpihtipudas.fi/tapahtuma/suurkuoron-joulukonsertti/', 'Visit Pihtipudas')]),
(K, 'Akaa', 'Kylmäkosken seurakuntatalo', 'klo 14 Kauneimmat Joululaulut vielä kerran, kirkkokuoro mukana (Lehtitie 3).', [('https://akaa.fi/tapahtumat/kauneimmat-joululaulut-viela-kerran-2', 'Akaan kaupunki')]),
(K, 'Salo', 'Vaskion seurakuntakoti', 'klo 16 Kauneimmat Joululaulut vielä kerran, kahvitarjoilu (Puutaivaantie 23).', [('https://www.salonseurakunta.fi/tapahtumat/2027-01-06/kauneimmat-joululaulut-viela-kerran-vaskion-seurakuntakodissa', 'Salon seurakunta')]),
(K, 'Masku', 'kirkko', 'klo 10 messu, jossa lauletaan Kauneimpia Joululauluja.', [('https://maskunseurakunta.fi/tapahtumahaku/messu-8/', 'Maskun seurakunta')]),
(K, 'Ilmajoki', 'kirkko', 'klo 10 messu, jossa lauletaan Kauneimpia Joululauluja.', [('https://kauneimmatjoululaulut.fi/tapahtumat/kauneimmat-joululaulut-messu-27/', 'Kauneimmat Joululaulut')]),
(K, 'Askola', 'Juornaankylän rukoushuone', 'klo 13–14 jumalanpalvelus, jossa lauletaan Kauneimpia Joululauluja.', [('https://juornaankyla.fi/events/kauneimmat-joululaulut-jumalanpalvelus/', 'Juornaankylä')]),
(K, 'Helsinki', 'Huopalahden kirkko', 'klo 18–19 Kolme kuningasta -joulukonsertti, vapaa pääsy.', [('https://www.helsinginseurakunnat.fi/tapahtumat/kolmekuningasta-joulukonsertti', 'Helsingin seurakunnat')]),
(K, 'Espoo', 'Kauklahden kappeli', 'klo 18 Noe noe! -loppiaiskonsertti, Vokaaliyhtye Uoma, ohjelma 15 €.', [('https://cantiva.fi/fi/konsertit/2027-01-06-noenoeloppiaiskonsertti', 'Cantiva')]),
(K, 'Kuopio', 'Karttulan seurakuntakoti', 'klo 14–15 Kauneimmat Joululaulut.', [('https://kuopionseurakunnat.fi/tapahtumahaku/kauneimmat-joululaulut-21/', 'Kuopion seurakunnat')]),
# the evening before
(E, 'Finström', 'Breidablick', 'klo 19–23 Trettondagsaftonsdans, Musikmakarna, 20 €.', [('https://www.aland.com/evenemang/trettondagsaftonsdans-pa-breidablick', 'aland.com')]),
(E, 'Maarianhamina', 'Hotell Arkipelag', 'Trettondagsafton, Green Fish. Tarkista kellonaika hotellista.', [('https://www.aland.com/evenemang/trettondagsafton-med-green-fish-pa-arken', 'aland.com')]),
(E, 'Helsinki', 'Meilahden kirkko', 'klo 19 Spira Ensemblen loppiaiskonsertti.', [('https://spiraensemble.fi/2026/11/spiras-traditionella-trettondagskonserter-2/', 'Spira Ensemble')]),
(E, 'Helsinki', 'Saksalainen kirkko', 'klo 19 Loppiaisyö Pueblassa: barokkimusiikkia 1600-luvun Meksikosta, Utopia-kamarikuoro.', [('https://www.utopiachoir.net/concerts/epiphany-night-in-puebla-baroque-music-from-17th-century-mexico/', 'Utopia')]),
(E, 'Harjavalta', 'Viihteen Valtatie V2', 'klo 19–24 loppiaisen etkot, Henri Jokinen ja Desirée, 23 € ovelta.', [('https://tanssi.net/cal/events/2027/01/05/', 'tanssi.net')]),
(E, 'Paimio', 'OP-Areena', 'klo 14–16 avoin luisteluvuoro, ensimmäinen tunti ilman mailoja. Kypärä mukaan (Vistantie 55 b).', [('https://www.paimio.fi/event/avoin-luisteluvuoro-op-areenalla-loppiaisaattona/', 'Paimion kaupunki')]),
(E, 'Nurmijärvi', 'Ruusulinna', 'klo 20–01 Energia, 22 €.', [('https://tanssi.net/cal/events/2027/01/05/', 'tanssi.net')]),
(E, 'Tampere', 'Hepokatti', 'klo 19.30–23.30 Tarja Lunnas, Jarkko Salmi ja Sunset, 23 €.', [('https://tanssi.net/cal/events/2027/01/05/', 'tanssi.net')]),
]

# Which timetable runs on 6.1.2027, read 31.12.2026 on each operator's own page.
SUNDAY = (
    ('Helsingin seutu (HSL)', 'https://www.hsl.fi/hsl/uutiset/liikennetiedote/2026/11/joulun-ajan-ja-vuodenvaihteen-joukkoliikenne-2026'),
    ('Tampere (Nysse)', 'https://www.nysse.fi/ajankohtaista/liikennekalenteri.html'),
    ('Turku (Föli)', 'https://www.foli.fi/fi/aikataulut-ja-reitit/juhlapyh%C3%A4t-ja-lomap%C3%A4iv%C3%A4t'),
    ('Oulu', 'https://osl.fi/poikkeustiedotteet'),
    ('Jyväskylä', 'https://linkki.jyvaskyla.fi/uutiset/2026-12-17_vuodenvaihteen-pyhapaivien-linkki-palvelut'),
    ('Hämeenlinna', 'https://hameenlinnanjoukkoliikenne.fi/aikataulut-ja-reitit/poikkeavat-liikennointipaivat'),
    ('Joensuu', 'https://jojo.joensuu.fi/ajankohtaista/tiedotteet/vuoden-vaihtuminen-ja-loppiainen-tuovat-muutoksia-liikennointiin/'),
    ('Lahti', 'https://www.lsl.fi/ajankohtaista/joulun-ja-vuodenvaihteen-liikennointi-2026-2027/'),
    ('Kuopio', 'https://vilkku.kuopio.fi/ajankohtaista/2026/joulun-ja-vuodenvaihteen-2026-2027-poikkeukset-joukkoliikenteessa'),
    ('Kouvola', 'https://kouvola.fi/ajankohtaiset/kouvolan-joukkoliikenne-joulun-pyhina-2026'),
    ('Lappeenranta', 'https://lappeenranta.fi/fi/liikenne-ja-kaupunkiymparisto/joukkoliikenne/lappeenrannan-seudun-joukkoliikenne/juhlapyha-ja-poikkeusliikennointi'),
    ('Vaasa', 'https://vaasa.fi/liikenne-ja-kadut/joukkoliikenne/aikataulut-ja-reitit/poikkeusliikenne'),
    ('Rovaniemi', 'https://linkkari.fi/Reitit-ja-aikataulut/Poikkeuspaivat-ja-juhlapyhaliikenne'),
    ('Mikkeli', 'https://mikkeli.fi/wp-content/uploads/2026/09/Mikkelin_joulu_vuodenvaihde2026.pdf'),
    ('Kotka ja Hamina', 'https://jonnejaminne.fi/aikataulut-ja-reitit/juhlapyhat-ja-loma-ajat'),
    ('Nurmijärvi (Korsisaari)', 'https://www.nurmijarvi.fi/korsisaari-joulunpyhien-ja-vuodenvaihteen-muutokset-joukkoliikenteessa/'),
    ('Valkeakoski', 'https://www.valkeakoski.fi/uutiset/joulunajan-poikkeusaikataulut-valkeakosken-joukkoliikenteessa'),
)
BUSES = 'Kulkevatko bussit ja junat loppiaisena 6.1.2027?'
PORI = 'https://pjl.pori.fi/poikkeukset-liikenteessa-2'
# Cities whose own buses do not run on the day at all.
NO_BUSES = (
    ('Seinäjoki', 'https://harmanliikenne.fi/seinajoen-kaupunkiliikenne/info/poikkeuspaivat/', 'Härmän Liikenne'),
    ('Salo', 'https://tiedotteet.salo.fi/joulunajan-ja-vuodenvaihteen-vaikutukset-paikun-liikennointiin-seka-joukkoliikenteen-palvelupisteen-aukioloaikoihin/', 'Salon kaupunki'),
    ('Kajaani', 'https://kajaaninjoukkoliikenne.fi/tiedote/joulun-ja-vuodenvaihteen-2026-poikkeukset-joukkoliikenteessa/', 'Kajaanin joukkoliikenne'),
)
VR = 'https://www.vr.fi/ajankohtaista/2026/11/23/junaliikenteen-poikkeukset-joulun-ja-uudenvuoden-aikana'


def buses_section():
    cities = ', '.join(_link(url, name) for name, url in SUNDAY)
    none = ', '.join(f'{name} ({_link(url, label)})' for name, url, label in NO_BUSES)
    return ('<p>Kulkevat, mutta useimmissa kaupungeissa harvemmin eli sunnuntain aikataululla. Seinäjoella, Salossa ja Kajaanissa '
            'paikallisbussit eivät kulje lainkaan. Koulupäivien vuorot palaavat torstaina 7.1.</p><ul>'
            f'<li><strong>Sunnuntain tai pyhäpäivän aikataulu:</strong> {cities}.</li>'
            f'<li><strong>Pori:</strong> viikonlopun vuorot. Lähde: {_link(PORI, "Porin joukkoliikenne")}.</li>'
            f'<li><strong>Ei paikallisbusseja 6.1.:</strong> {none}.</li>'
            '<li><strong>Kaukojunat:</strong> pääosin tavalliset keskiviikon vuorot, mutta osa on peruttu. '
            f'<strong>Lähijunat:</strong> sunnuntain aikataulu. Lähde: {_link(VR, "VR")}.</li>'
            '<li><strong>Tiistaina 5.1.</strong> HSL ajaa perjantain aikataululla, lähibussit kuitenkin tavallisella tiistain '
            'aikataululla.</li></ul>')


def _link(url, label):
    return f'<a href="{url}" rel="noopener noreferrer">{html.escape(label)}</a>'


def towns():
    return {row[1] for row in ROWS}


def _when(row):
    clock = re.search(r'klo (\d{1,2}(?:\.\d\d)?(?:–\d{1,2}(?:\.\d\d)?)?)', row[3])
    return ('ti 5.1.' if row[0] == E else 'ke 6.1.') + (f' klo {clock[1]}' if clock else '')


def _item(row):
    _, town, venue, text, sources = row
    day = 'ti 5.1.2027' if row[0] == E else 'ke 6.1.2027'
    links = ', '.join(_link(url, html.unescape(label)) for url, label in sources)
    return f'<strong>{html.escape(town)}, {venue}</strong> ({day}): {text}<br>{"Lähteet:" if len(sources) > 1 else "Lähde:"} {links}'


def events():
    """One record per row, in town order; the guide module draws the table and the town sections from them."""
    return tuple({'town': row[1], 'name': f'{row[1]}, {html.unescape(row[2])}', 'place': html.unescape(row[2]),
                  'html': _item(row), 'date_label': _when(row),
                  'startDate': '2027-01-05' if row[0] == E else '2027-01-06'}
                 for row in sorted(ROWS, key=lambda row: (_key(row), row[0] == E)))


def event_section(anchor=None):
    """With `anchor`, the first row of each town can be linked to (the town shortcuts of 2.-6.1. do)."""
    seen, items = set(), []
    for event in events():
        mark = f' id="{anchor(event["town"])}"' if anchor and event['town'] not in seen else ''
        seen.add(event['town'])
        items.append(f'<li{mark}>{event["html"]}</li>')
    return '<ul>' + ''.join(items) + '</ul>'


def section(anchor=None, lookup=''):
    count = f'{len(ROWS)} tapahtumaa {len(towns())} paikkakunnalta'
    return (f'<p>Loppiainen on keskiviikkona 6.1.2027, ja se on yleinen vapaapäivä. Listalla on {count}: loppiaistulia, '
            f'valoajeluja, luistelua, tansseja ja konsertteja. Tiedot on luettu järjestäjien sivuilta {CHECKED}. Tarkista '
            'ulkotapahtuma järjestäjältä ennen lähtöä, koska sää voi perua sen.</p>'
            # While the list leads the page, the links under the headline already say this.
            + (lookup or '<p>Samassa oppaassa: <a href="#loppiainen-uimahallit">uimahallit</a>, <a href="#loppiainen-museot">museot</a>, <a href="#loppiainen-kaupat">kaupat auki loppiaisena</a> ja '
                         '<a href="#loppiainen-bussit">bussit ja junat loppiaisena</a>.</p>') + event_section(anchor)
            + f'<h3 id="loppiainen-uimahallit">{POOLS_TITLE}</h3>' + pools_section()
            + f'<h3 id="loppiainen-museot">{MUSEUMS_TITLE}</h3>' + museums_section()
            + f'<h3 id="loppiainen-bussit">{BUSES}</h3>' + buses_section()
            + f'<h3 id="loppiainen-kaupat">{HOURS_TITLE}</h3>' + hours_section()
            + f'<div lang="en"><h3 id="loppiainen-english">{ENGLISH_TITLE}</h3>' + english_section() + '</div>')


def answer():
    return ('Loppiainen on keskiviikkona 6.1.2027, ja se on yleinen vapaapäivä. Aurajoen matkailutiellä on valoajelu klo 17–20, '
            'Härkätiellä palavat loppiaistulet klo 16 alkaen, Helsingissä on Lux Helsingin viimeinen ilta klo 17–22 ja '
            'Seinäjoella maksuton Jääjuhla klo 14–16. Useimmat ruokakaupat ja kauppakeskukset ovat auki, ja bussit ajavat useimmissa '
            'kaupungeissa sunnuntain aikataululla. Uimahalli on auki monessa kaupungissa, mutta esimerkiksi Lahdessa, '
            'Seinäjoella ja Vaasassa kiinni.')


def description():
    return (f'Loppiaisen 6.1.2027 tapahtumat {len(towns())} paikkakunnalla: loppiaistulet, valoajelut, luistelut, tanssit ja '
            'konsertit. Lisäksi uimahallien, museoiden ja kauppojen aukioloajat ja bussit.')


def _by_town(rows):
    """Towns with most places first (the capital region leads), then A-Ö; one line per town."""
    towns_ = {}
    for town, name, url, hours in rows:
        towns_.setdefault(town, []).append(f'{_link(url, name)} {html.escape(hours)}')
    big = ('Helsinki', 'Espoo', 'Vantaa', 'Tampere', 'Turku', 'Oulu')
    order = [town for town in big if town in towns_] + sorted((t for t in towns_ if t not in big), key=lambda n: _key((None, n, '')))
    return '<ul>' + ''.join(
        # A town with several places gets one per line, so that a phone never splits an opening time.
        f'<li><strong>{html.escape(town)}:</strong>{"<br>" if len(towns_[town]) > 1 else " "}{"<br>".join(towns_[town])}</li>' for town in order) + '</ul>'


def pools_section():
    closed = ', '.join(_link(url, town) for town, url in LEISURE['closed'])
    return ('<p>Moni uimahalli on loppiaisena auki sunnuntain tapaan, mutta osassa kaupungeista halli on kiinni. Kassa ja altaat '
            'sulkeutuvat yleensä puolesta tunnista tuntiin ennen hallia. Ajat on luettu hallien ja kaupunkien omilta sivuilta '
            f'{LEISURE["checked"]}.</p>' + _by_town(LEISURE['pools']) +
            f'<p><strong>Uimahalli kiinni loppiaisena:</strong> {closed}.</p>'
            '<p><strong>Huomaa:</strong> Vantaan Myyrmäen ja Turun Impivaaran altaat ovat poissa käytöstä remontin vuoksi, vaikka '
            'hallien sivuilla on loppiaisen aukioloaika. Espoon Leppävaara ja Keski-Espoo sekä Helsingin Pirkkola eivät ole '
            'ilmoittaneet loppiaisesta erikseen, joten tarkista niiden ajat ennen lähtöä.</p>')


def museums_section():
    return (f'<p>Ajat on luettu museoiden omilta sivuilta {LEISURE["checked"]}. Lipunmyynti päättyy yleensä puoli tuntia ennen '
            'sulkemista. Helsingin kaupunginmuseoon on vapaa pääsy. Arkkitehtuuri- ja designmuseossa loppiainen on Pako '
            'Muumilaaksoon -näyttelyn viimeinen päivä. Kotkan Merikeskus Vellamo on huoltotauolla 4.–18.1.</p>' + _by_town(LEISURE['museums']))


def english_section():
    return ('<p>Epiphany (loppiainen) is a public holiday in Finland. In 2027 it is on Wednesday 6 January.</p><ul>'
            '<li><strong>Shops:</strong> most supermarkets and shopping centres are open, many with Sunday hours. '
            '<a href="#loppiainen-kaupat">Hours by town</a>. Alko shops are open only if they also open on Sundays. Banks and '
            'Posti’s own shops are closed.</li>'
            '<li><strong>Public transport:</strong> HSL in the Helsinki region and most other cities run a Sunday timetable. There are '
            'no city buses in Seinäjoki, Salo or Kajaani.</li>'
            '<li><strong>Swimming halls:</strong> you can swim in Helsinki, Espoo, Vantaa, Tampere, Turku and Oulu, though some halls are shut. All are closed in '
            'Lahti, Seinäjoki and Vaasa, among others. <a href="#loppiainen-uimahallit">Hours by town</a>.</li>'
            '<li><strong>Museums:</strong> Ateneum, Kiasma, Amos Rex, HAM and the free Helsinki City Museum are open, as is the Heureka '
            'science centre in Vantaa. <a href="#loppiainen-museot">Hours by museum</a>.</li>'
            '<li><strong>Free in the evening:</strong> the last night of the Lux Helsinki light festival, 17–22, between the Central '
            'Railway Station square, Senate Square and the Market Square. In Espoo, the Tapiola light path is open 16–22.</li></ul>')


def _centres():
    body = ''.join(f'<tr><th scope="row">{html.escape(town)}: {_link(url, name)}</th><td>{html.escape(hours)}</td></tr>'
                   for town, name, url, hours in HOURS['centres'])
    return ('<div class="guide-summary-table tree-table"><table><caption>Kauppakeskusten aukioloajat loppiaisena 6.1.2027</caption>'
            f'<thead><tr><th scope="col">Kauppakeskus</th><th scope="col">Auki 6.1.</th></tr></thead><tbody>{body}</tbody></table></div>')


def _shops():
    by_town = {}
    for town, name, url, hours in HOURS['shops']:
        by_town.setdefault(town, []).append(f'{_link(url, name)} {html.escape(hours)}')
    items = ''.join(f'<li><strong>{html.escape(town)}</strong>: {", ".join(by_town[town])}</li>'
                    for town in sorted(by_town, key=lambda name: _key((None, name, ''))))
    return f'<ul>{items}</ul>'


def hours_section():
    lidl = [row for row in HOURS['shops'] if row[1].startswith('Lidl')]
    shops = [row for row in HOURS['shops'] if not row[1].startswith('Lidl')]
    opened = sum(row[3] != 'suljettu' for row in shops)
    return ('<p>Loppiainen on arkipyhä, ja jokainen kauppa päättää aukiolonsa itse. Useimmat ruokakaupat ovat auki sunnuntain '
            'tapaan.</p><ul>'
            f'<li><strong>S-ryhmä:</strong> {len(shops)} Prismaa, S-markettia, Salea ja Alepaa on ilmoittanut loppiaisen ajan. '
            f'{"Ne kaikki" if opened == len(shops) else str(opened) + " niistä"} ovat auki. Luettelo on alempana.</li>'
            f'<li><strong>Lidl:</strong> {len(lidl)} myymälää on ilmoittanut loppiaisen ajan, ja {"kaikki ovat" if all(row[3] != "suljettu" for row in lidl) else "useimmat ovat"} auki. Ajat ovat samassa luettelossa.</li>'
            f'<li><strong>Sokos Helsinki</strong> on auki klo 11–19 ja <strong>Sokos Kaari</strong> klo 10–18. Lähde: {_link(HOK, "HOK-Elanto")}.</li>'
            f'<li><strong>Alko:</strong> auki ovat vain myymälät, jotka palvelevat myös sunnuntaisin, sunnuntain ajoin. Tiistaina 5.1. '
            f'on tavallinen aukiolo. Lähde: {_link(ALKO, "Alko")}.</li>'
            f'<li><strong>Posti:</strong> omat myymälät ovat kiinni. Kaupassa toimiva palvelupiste noudattaa kaupan aikoja. Lähde: {_link(POSTI, "Posti")}.</li>'
            '<li><strong>Pankit:</strong> loppiainen ei ole pankkipäivä, joten tavalliset tilisiirrot kulkevat vasta torstaina 7.1.</li></ul>'
            + _centres() + '<details class="guide-shop-hours"><summary>S-ryhmän kaupat ja Lidlit loppiaisena paikkakunnittain</summary>'
            '<p>Mukana ovat vain kaupat, jotka ovat itse merkinneet loppiaisen ajan. Muun kaupan sivulla voi näkyä tavallinen '
            f'keskiviikko. Ajat on luettu {HOURS["checked"]}.</p>{_shops()}</details>')
