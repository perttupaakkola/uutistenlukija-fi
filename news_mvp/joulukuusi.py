"""Christmas tree collection January 2027 by municipality, from the waste companies' own pages.

Every area below was read from the linked company page on CHECKED. `dated` is true only when
the page itself (or the company's own dated release, then named in the text) covers this season; otherwise it is the company's standing instruction and the
guide says so. Municipality lists: KIVO member list and the companies' own pages.
"""
import csv
import html
import io
import unicodedata

UPDATED = '2026-12-31'
CHECKED = '22.–31.12.2026'
CSV_NAME = 'joulukuusen-kerays-2027.csv'
KIVO = 'https://kivo.fi/tietoa-meista/jasenisto'

PJHOY_PRICES = {
    'Hämeenkyrö': '8,12', 'Ikaalinen': '9,61', 'Juupajoki': '7,14', 'Kangasala': '7,10', 'Lempäälä': '7,10',
    'Mänttä-Vilppula': '7,82', 'Nokia': '7,10', 'Orivesi': '7,10', 'Parkano': '9,84', 'Pirkkala': '7,10',
    'Pälkäne': '7,99', 'Ruovesi': '8,57', 'Sastamala': '8,52', 'Tampere': '7,10', 'Vesilahti': '7,63',
    'Virrat': '9,65', 'Ylöjärvi': '7,28',
}


def _area(name, towns, how, price, detail, source, dated, label=None):
    return dict(name=name, towns=tuple(towns.split(', ')), how=how, price=price, detail=detail,
                source=source, dated=dated, label=label or name)


# how/price = the short table cells; detail = the section text.
AREAS = (
    _area('HSY (pääkaupunkiseutu)', 'Espoo, Helsinki, Kauniainen, Kirkkonummi, Vantaa',
          'Haetaan pihasta 7.1. alkaen, ulos viimeistään 6.1.', '0 €',
          'HSY aloittaa keräyksen torstaina 7.1.2027 ja jatkaa helmikuun loppuun. Vie kuusi viimeistään loppiaisena 6.1. '
          'näkyvälle paikalle jätekatoksen tai -astioiden lähelle, ei katoksen sisälle eikä kulkuväylälle. Vähintään viiden '
          'asunnon taloista kuuset haetaan erillisellä autolla, pienemmistä sekajäteastian tyhjennyksen yhteydessä. '
          'Putkikeräysalueilla on omat keräyspisteet, katso alempaa Jätkäsaari, Kalasatama ja Kruunuvuorenranta. Yksittäisen kuusen saa viedä maksutta Sortti-asemalle '
          'tammi–helmikuussa.',
          'https://www.hsy.fi/hsy/ajankohtaista/tiedotteet/hsy-aloittaa-joulukuusien-kerayksen-7.1.2027/', True),
    _area('Pirkanmaan Jätehuolto', ', '.join(PJHOY_PRICES),
          'Haetaan jäteastian viereltä tammikuussa', None,
          'Keräys alkaa tammikuussa 2027 ja on maksullinen; hinta riippuu kunnasta (7,10–9,84 € kuuselta). Sastamalan hinta '
          'koskee Mouhijärveä ja Suodenniemeä. Vie kuusi sekajäteastian vierelle viimeistään tammikuun aikana, ei astioiden eteen eikä '
          'jätekatoksen sisälle. Maksutta kuusen voi viedä itse Nokian Koukkujärven tai Tampereen Tarastenjärven '
          'lajittelukeskukseen. Tampereen Ranta-Tampellassa on omat kuusipisteet, katso alempaa.',
          'https://pjhoy.fi/hinnat/joulukuusien-kerayksen-hinnat/', True),
    _area('Lounais-Suomen Jätehuolto',
          'Aura, Kaarina, Kemiönsaari, Lieto, Marttila, Masku, Mynämäki, Naantali, Nousiainen, Paimio, Parainen, Pöytyä, '
          'Raisio, Rusko, Salo, Sauvo, Turku, Uusikaupunki',
          'Vie itse lajitteluasemalle', '0 €',
          'Joulukuuset otetaan vastaan maksutta risujätteenä lajitteluasemilla. Osa taloyhtiöistä järjestää kuusille oman '
          'keräyksen, joten kysy ensin isännöitsijältä. Asemat ovat kiinni 24.–26.12., 1.1. ja 6.1.',
          'https://lsjh.fi/mita-haluat-lajitella/joulun-jatteiden-abc', True),
    _area('Mustankorkea', 'Jyväskylä, Laukaa, Muurame, Toivakka',
          'Vie keräyspaikalle viimeistään 6.1.', '0 €, myöhemmin 8,13 €',
          'Maksuton, jos kuusi on keräyspaikalla viimeistään loppiaisena 6.1.2027; keräys alkaa torstaina 7.1. Vähintään '
          'viiden asunnon taloyhtiöissä kuusi viedään jätekatoksen viereen, omakoti- ja paritaloista lähimmälle '
          'hyötykeräyspisteelle. Jätä kuusi pystyyn nojalleen, ettei se jää lumen alle. Myöhästynyt tai oman sekajäteastian '
          'viereen jätetty kuusi laskutetaan, 8,13 € kuuselta myös vuonna 2027. Jos loppiainen meni ohi, kuusen voi viedä itse '
          'Mustankorkean jätekeskukseen tai Laukaan pienjäteasemalle: puutarhajätteen, kuten risujen, tuonti on niissä maksutonta '
          'vuoden 2027 alusta.',
          'https://www.mustankorkea.fi/ajankohtaista/joulukuuset/', True),
    _area('Kiertokaari', 'Hailuoto, Ii, Kempele, Lumijoki, Oulu, Pudasjärvi, Siikajoki, Simo',
          'Vie itse Ruskon jätekeskukseen', '0 €',
          'Kotipihoilta ei ole yleistä keräystä: kuusen hävittäminen on kodin tai taloyhtiön vastuulla. Älä jätä kuusta '
          'jätekatokseen, ellei taloyhtiö ole sopinut yhteiskeräyksestä. Ruskon jätekeskuksen Oivapisteellä Oulussa on joulun '
          'jälkeen lava luonnonkuusille.',
          'https://kiertokaari.fi/jate/joulukuusi/', False),
    _area('Jätekukko',
          'Juuka, Kaavi, Konnevesi, Kuopio, Lieksa, Nurmes, Outokumpu, Pieksämäki, Rautalampi, Rautavaara, Siilinjärvi, '
          'Suonenjoki, Tervo, Tuusniemi, Vesanto',
          'Haetaan jäteastian viereltä joulun jälkeen', '0 €',
          'Jätekukko kerää kuuset maksutta koko alueellaan joulun jälkeen vaiheittain, sekajätteen keräyksen yhteydessä. '
          'Jätä kuusi oman jäteastian tai taloyhtiön jätetilan viereen. Älä pakkaa sitä säkkiin, katkaise yli 150 cm:n kuusi '
          'ja pidä huoli, ettei se peity lumen alle. Yksittäisen kuusen voi viedä maksutta myös lajitteluasemalle. '
          'Yhtiö tiedotti tämän talven keräyksestä 22.12.2026.',
          'https://www.jatekukko.fi/lajittelu-ja-neuvonta/lajittelu/juhlapyhien-jatteiden-lajittelu.html', True),
    _area('Salpakierto', 'Asikkala, Heinola, Hollola, Kärkölä, Lahti, Myrskylä, Orimattila, Padasjoki, Pukkila',
          'Haetaan jäteastian viereltä tai vie itse', '14,09 € noudettuna, 0 € asemalla',
          'Kuusen voi jättää jäteastian tai -katoksen viereen, jolloin se viedään maksullisena lisäjätteenä (14,09 €). '
          'Lajitteluasemilla aito kuusi otetaan vastaan maksutta. Lahdessa sekajätteen kuljetus siirtyy Salpakierrolle vasta '
          '1.3.2027, joten lahtelaiset sopivat kuusen noudosta nykyisen jätekuljetusyrityksensä kanssa.',
          'https://salpakierto.fi/jateastioiden-tyhjennyspaivat-joulukaudella/', True),
    _area('Kiertokapula',
          'Hattula, Hausjärvi, Hyvinkää, Hämeenlinna, Janakkala, Järvenpää, Kerava, Loppi, Mäntsälä, Nurmijärvi, Riihimäki, '
          'Tuusula, Valkeakoski',
          'Haetaan jäteastian viereltä alkuvuonna', '0 €',
          'Jäteauto ottaa kuusen maksutta sitä mukaa kuin kuormaan mahtuu. Jätä kuusi kokonaisena, ei pilkottuna eikä säkissä, '
          'jäteastian viereen tai katoksen lähelle ja pidä se näkyvissä, jos sataa lunta.',
          'https://kiertokapula.fi/kiinteiston-jatehuolto/joulukuusien-kerays', False),
    _area('Kymenlaakson Jäte', 'Hamina, Iitti, Kotka, Kouvola',
          'Tuo keräysautolle 4., 5. tai 7.1.', '0 €',
          'Keräysauto kiertää kolmena iltana, 15 minuuttia pysäkillä. Pysäkit ja kellonajat ovat alempana. Kuusen saa tuoda '
          'vain, kun auto on paikalla. Jäteasemille kuusen voi viedä maksutta. Älä jätä kuusta kotitalon tai taloyhtiön '
          'jäteastian viereen: jäteauto ei ota sitä mukaan, eikä noutopalvelua ole.',
          'https://www.kymenlaaksonjate.fi/palvelut/kiertavat-keraykset/joulukuusien-kerayskierrokset/', True),
    _area('Kymenlaakson Jäte: Lapinjärvi, Miehikkälä ja Mäntyharju', 'Lapinjärvi, Miehikkälä, Mäntyharju',
          'Vie itse jäteasemalle', '0 €',
          'Keräysauto ei käy näissä kunnissa, mutta kuusen voi viedä maksutta Kymenlaakson Jätteen jäteasemalle sen '
          'aukioloaikana.',
          'https://www.kymenlaaksonjate.fi/palvelut/kiertavat-keraykset/joulukuusien-kerayskierrokset/', True,
          'Kymenlaakson Jäte'),
    _area('Lakeuden Etappi', 'Alavus, Ilmajoki, Kihniö, Kuortane, Kurikka, Lapua, Seinäjoki, Ähtäri',
          'Haetaan jäteastian viereltä helmikuun loppuun', '0 €',
          'Etappi noutaa kuusen ilman erillistä maksua jäteastian tyhjennyksen yhteydessä helmikuun loppuun asti. Jätä kuusi '
          'kokonaisena ja pakkaamatta astian viereen tai katokseen.',
          'https://www.etappi.com/jateneuvonta/lajitteluohjeet/joulun-jatteet/', False),
    _area('Vestia',
          'Alavieska, Haapajärvi, Haapavesi, Kalajoki, Kannus, Kärsämäki, Merijärvi, Nivala, Oulainen, Pyhäjoki, Pyhäjärvi, '
          'Pyhäntä, Sievi, Siikalatva, Toholampi, Ylivieska',
          'Haetaan jäteastian viereltä tammikuun ajan', '0 €',
          'Vestia kerää kuuset maksutta jäteastian vierestä koko tammikuun 2027.',
          'https://vestia.fi/ajankohtaista/isannoitsijan-uutiskirje-joulukuu-2026', True),
    _area('Napapiirin Residuum', 'Rovaniemi',
          'Vie keräyspaikalle 22.12.–17.1.', '0 €',
          'Rovaniemellä on 20 keräyspaikkaa 22.12.2026–17.1.2027. Paikan tunnistaa kyltistä, jonka viereen kuusi jätetään. '
          'Kuusen voi viedä myös Kierrätyspuisto Residuumiin aukioloaikoina.',
          'https://residuum.fi/palvelut/kerayskierrokset/', True),
    _area('Napapiirin Residuum: Ranua ja Pello', 'Pello, Ranua',
          'Vie itse kierrätysasemalle', '0 €',
          'Kuuset otetaan vastaan maksutta Ranuan ja Pellon kierrätysasemilla niiden aukioloaikoina.',
          'https://residuum.fi/palvelut/kerayskierrokset/', True),
    _area('Keräämö ja Porin kaupunki', 'Pori',
          'Vie lavalle 28.12. alkaen, varmimmin 6.1. mennessä', '0 €',
          'Porissa kuusista tehdään suojaa Yyterin dyyneille. Lavat ovat Antinkadun 5–7 hiekkaparkkipaikalla ja Tiiliruukin '
          'lajitteluasemalla (Savipajakatu 8). Kuusen pitää olla kokonainen. Tiedotteessa mainitaan päättymispäiväksi sekä '
          'loppiainen että 10.1.2027, joten vie kuusi varmuuden vuoksi viimeistään 6.1.',
          'https://keraamo.fi/joulun-jalkeen-takaisin-luontoon/', True),
    _area('Loimi-Hämeen Jätehuolto',
          'Akaa, Eura, Forssa, Huittinen, Humppila, Jokioinen, Koski Tl, Loimaa, Oripää, Punkalaidun, Somero, Säkylä, '
          'Tammela, Urjala, Ypäjä',
          'Vie itse jäteasemalle tammikuussa', '0 €',
          'Aidon kuusen voi tuoda tammikuun ajan maksutta jäteasemille. Biojäteastiaan kuusta ei saa laittaa.',
          'https://lhj.fi/lajittele-joulunajan-jatteet/', True),
    _area("Rosk'n Roll",
          'Askola, Hanko, Inkoo, Karkkila, Lohja, Loviisa, Pornainen, Porvoo, Raasepori, Sipoo, Siuntio, Vihti',
          'Vie itse jäteasemalle', '0 €',
          'Aidot kuuset otetaan jäteasemilla vastaan maksutta risujen kanssa. Taloyhtiössä kuusen voi jättää katoksen viereen '
          'vain, jos taloyhtiö sallii sen; nouto laskutetaan taloyhtiöltä lisäjätteenä. Jäteasemat ovat kiinni 24.–26.12., '
          '1.1. ja 6.1.',
          'https://rosknroll.fi/loppuvuoden-pyhat-tuovat-muutoksia-jatehuoltoon/', True),
    _area('Metsäsairila', 'Mikkeli',
          'Taloyhtiöstä haetaan, omakotitaloon tilataan', '3,77 € omakotitalosta, 0 € asemalla',
          'Taloyhtiöiden katosten ja astioiden viereen jätetyt kuuset kerätään sekajätteen tyhjennyksen yhteydessä. '
          'Omakotitalosta nouto tilataan erikseen, 3,77 € kuuselta (puh. 044 722 2300). Maksutta kuusia otetaan vastaan '
          'Kiepissä sekä Ristiinan ja Haukivuoren lajitteluasemilla.',
          'https://www.metsasairila.fi/uutiset-ja-tiedotteet/joulumuistio.html', True),
    _area('Puhas: Joensuu', 'Joensuu',
          'Vie kantakaupungin ekopisteelle 17.1. mennessä', '0 €',
          'Kuusen voi viedä sunnuntaihin 17.1.2027 asti näille kantakaupungin ekopisteille: Kettuvaarantie 28, '
          'Lasipuhaltajantie 3, Linjatie 2, Lonikintie 16, Marjalantie 2 ja 18, Mintunkatu 2, Niinivaarantie 74, '
          'Nurmeksentie 69, Pataluodonkatu 1, Rantakatu 34, Suvikatu 16, Sädekuja 2, Uimarintie 1, Vanamokatu 26 ja '
          'Voimatie 2. Maksutta kuusi käy myös Kontiokaaren itsepalveluaseman alakentälle ma–ke klo 13–19 ja to–pe klo '
          '9–15. Poltettavan jätteen astian viereen jätetty kuusi viedään maksullisena.',
          'https://www.puhas.fi/lajittelu-ja-neuvonta/lajittelu/juhlapyhien-jatteiden-lajittelu.html', True, 'Puhas'),
    _area('Puhas: Ilomantsi, Kontiolahti, Liperi ja Polvijärvi', 'Ilomantsi, Kontiolahti, Liperi, Polvijärvi',
          'Vie itse Kontiokaaren asemalle', '0 € asemalla, nouto maksullinen',
          'Kuusen voi viedä maksutta Kontiokaaren itsepalveluaseman alakentälle ma–ke klo 13–19 ja to–pe klo 9–15. Astian '
          'viereen kokonaisena jätetty kuusi viedään maksullisena poltettavan jätteen tyhjennyksen yhteydessä.',
          'https://www.puhas.fi/lajittelu-ja-neuvonta/lajittelu/juhlapyhien-jatteiden-lajittelu.html', True, 'Puhas'),
    _area('Etelä-Karjalan Jätehuolto',
          'Imatra, Lappeenranta, Lemi, Luumäki, Parikkala, Rautjärvi, Ruokolahti, Savitaipale, Taipalsaari',
          'Haetaan jäteastian viereltä', 'Taksan mukaan',
          'Kuusen voi jättää jäteastian viereen, jolloin se viedään taksan mukaisella hinnalla. Puutarhajätteen '
          'vastaanottopisteistä osa on talvella kiinni; silloin kuusi viedään miehitetylle Hyödyksi-asemalle, joka on '
          'maksullinen.',
          'https://ekjh.fi/glossary/joulukuusi/', False),
    _area('Ekokymppi',
          'Hyrynsalmi, Kajaani, Kuhmo, Paltamo, Puolanka, Ristijärvi, Sotkamo, Suomussalmi, Vaala',
          'Vie itse vastaanottopaikalle', '0 €',
          'Aidot kuuset otetaan maksutta vastaan puutarhajätteen vastaanottopaikoilla, Kajaanissa lajitteluasemalla '
          'käsittelemättömän puun keräyksessä. Risu-Mattilan ja Vuolijoki–Otanmäen paikat ovat talvella kiinni.',
          'https://www.ekokymppi.fi/uutiset/ekokympin-joulumuistio-2026.html?p57=2', True),
    _area('Ylä-Savon Jätehuolto', 'Iisalmi, Keitele, Kiuruvesi, Lapinlahti, Pielavesi, Sonkajärvi, Vieremä',
          'Vie itse jätekeskukseen', '0 €',
          'Kuusen voi viedä maksutta Ylä-Savon jätekeskukseen Iisalmeen tai risujätteen keräyspaikoille. Jätekeskus on kiinni '
          '24.–25.12., 1.1. ja 6.1.',
          'https://www.ylasavonjatehuolto.fi/lajittelu-ja-neuvonta/lajittelun-abc/joulukuusi.html', False),
    _area('Stormossen', 'Isokyrö, Korsnäs, Maalahti, Mustasaari, Vaasa, Vöyri',
          'Vie itse hyötykäyttöasemalle', '0 €',
          'Kuusi on puutarhajätettä, ja sen voi viedä hyötykäyttöasemille. Vaasan Sammonkadun hyötykäyttöasema ei ota '
          'kuusia vastaan, ja Vaasan puutarhajäteasema on auki vain 31.12.2026 asti. Vaasassa kuusen voi viedä myös '
          'Onkilahden rantaan ahventen kutupaikaksi, katso alempaa.',
          'https://www.stormossen.fi/lajitteluohjeet/joulun-lajittelu/', True),
    _area('Ekorosk',
          'Evijärvi, Kauhava, Kaustinen, Kokkola, Kruunupyy, Luoto, Pedersöre, Pietarsaari, Uusikaarlepyy, Veteli',
          'Vie itse puutarhajätteen keräyspaikalle', '0 €',
          'Kuusi viedään hyötykäyttöasemalle tai oman kunnan puutarhajätteen keräyspaikalle. Puutarhajätteen vienti on '
          'kotitalouksille maksutonta. Tarkista paikan osoite ja aukiolo Ekoroskin sivulta.',
          'https://www.ekorosk.fi/fi/wastes/joulukuusi/', False),
    _area('Sammakkokangas',
          'Hankasalmi, Kannonkoski, Karstula, Kinnula, Kivijärvi, Multia, Petäjävesi, Pihtipudas, Saarijärvi, Uurainen, '
          'Viitasaari, Äänekoski',
          'Haetaan jäteastian viereltä yhtiön ilmoittamana aikana', '0 € (yksi kuusi)',
          'Vuoden 2026 taksan mukaan yksi kuusi taloutta kohti haetaan maksutta, kun se on jäteastian tai katoksen vieressä '
          'yhtiön ilmoittamana keräysaikana. Keräys alkaa vuosittain loppiaisen jälkeisellä viikolla. Tammikuun 2027 tarkkaa '
          'aikaa ei ollut julkaistu 31.12.2026. Kuusen voi viedä myös lajitteluaseman risukeräykseen.',
          'https://www.sammakkokangas.fi/media/jatetaksa-2026.pdf', False),
    _area('Lapeco',
          'Enontekiö, Inari, Kemijärvi, Kittilä, Muonio, Pelkosenniemi, Salla, Savukoski, Sodankylä',
          'Vie itse jäteasemalle', '0 € asemalla, nouto maksullinen',
          'Kuuset otetaan jäteasemilla vastaan maksutta ympäri vuoden. Nouto jäteastian viereltä on maksullinen, joten kysy '
          'taloyhtiöltä lupa ennen kuin jätät kuusen katoksen viereen.',
          'https://lapeco.fi/2026/11/24/sujuvaa-jatehuoltoa-taloyhtioissa-jouluna-ja-vuoden-vaihteessa/', True),
    _area('Keski-Savon Jätehuolto', 'Heinävesi, Joroinen, Juva, Leppävirta, Varkaus',
          'Vie itse risujen vastaanottopaikalle', 'Ei ilmoitettu',
          'Kuusi viedään haketettavien risujen joukkoon: Varkaudessa Akonlahteen (Satamakatu), Leppävirralla Savonniementie '
          '129:ään, Joroisissa Palviaisten bioterminaaliin (Kuopiontie 928), Juvalla lajitteluasemalle (Varastotie 2) ja '
          'Heinävedellä Karpalotien haketusalueelle, jonka avaimen saa kunnan teknisestä toimistosta.',
          'https://www.keskisavonjatehuolto.fi/infopankki/oppaat/puutarhajate/', False),
    _area('Keräämö: Harjavalta, Kokemäki, Merikarvia, Nakkila, Pomarkku, Siikainen ja Ulvila',
          'Harjavalta, Kokemäki, Merikarvia, Nakkila, Pomarkku, Siikainen, Ulvila',
          'Vie Poriin keräyslavalle 28.12. alkaen', '0 €',
          'Keräämön ohje on sama kuin Porissa: aidot kuuset kerätään Yyterin dyynien suojaksi kahdelle lavalle Poriin, '
          'Tiiliruukin lajitteluasemalle (Savipajakatu 8) ja Antinkadun 5–7 hiekkaparkkipaikalle. Omassa kunnassa ei ole '
          'ilmoitettu omaa keräyspaikkaa. Päättymispäiväksi mainitaan sekä loppiainen että 10.1.2027, joten vie kuusi '
          'viimeistään 6.1. Runkoa voi myös polttaa tulisijassa ja oksat hakettaa kompostiin.',
          'https://keraamo.fi/lajittelu-ja-neuvonta/lajitteluohjeet/joulunajanjatteet', True, 'Keräämö'),
    _area('Kierrätysyhtiö Rippee', 'Savonlinna',
          'Vie itse Nousialan itsepalveluasemalle', 'Ei ilmoitettu',
          'Kuusen voi viedä joulun jälkeen Rippeen itsepalveluasemalle Nousialaan (Moinsalmentie 613). Erillistä noutoa voi '
          'kysyä omalta jätteenkuljetusyhtiöltä. Rungon voi polttaa kuivana tulisijassa.',
          'https://www.savonlinna.fi/ymparistoystavallinen-joulu-syntyy-pienista-teoista/', True, 'Savonlinnan kaupunki'),
    _area('Kitee', 'Kitee',
          'Vie itse Sopensuolle tai Kesälahdelle', 'Ei ilmoitettu',
          'Tarkista ensin taloyhtiön ohje. Muuten kuusi viedään pyhien jälkeen Sopensuolle (Sumpputie 1) tai Kesälahden '
          'hyötyjätepisteelle. Muovikuusi on Kiteellä sekajätettä.',
          'https://www.kitee.fi/2026/12/joulun-ja-vuodenvaihteen-aukioloajat-jatteiden-vastaanottopisteilla/', True,
          'Kiteen kaupunki'),
    _area('Botniarosk', 'Isojoki, Karijoki, Kaskinen, Kauhajoki, Kristiinankaupunki, Närpiö, Teuva',
          'Vie itse hyötykäyttöasemalle', 'Ei ilmoitettu',
          'Aidot kuuset otetaan hyötykäyttöasemilla vastaan risujätteenä ja muovikuuset metallina. Asemien talviajat: Isojoki '
          'pe klo 14–18, Karijoki to klo 14–18, Kaskinen ke klo 14–18, Kauhajoki ti ja to klo 12–18, Kristiinankaupunki ma klo '
          '12–18 ja to klo 13–18, Närpiö ti ja pe klo 13–18 sekä Teuva ke klo 12–18. Kaikki asemat ovat kiinni 24.–26.12., 1.1. '
          'ja 6.1., ja uudenvuodenaattona ne sulkeutuvat klo 16.',
          'https://www.botniarosk.fi/uutiset/joulun-ja-uudenvuoden-lajitteluohjeet', False),
    _area('Jämsä', 'Jämsä',
          'Haetaan taajamissa jäteastian viereltä', 'Ei ilmoitettu',
          'Taajama-alueilla kuuset kerätään erilliskeräyksenä omien jäteastioiden vierestä. Hyötyjäte- tai '
          'aluekeräyspisteisiin kuusia ei saa viedä. Kaupungin ohje on viime talvelta, eikä tammikuun 2027 keräyspäiviä ollut '
          'julkaistu 31.12.2026.',
          'https://jamsa.fi/ajankohtaista/tiedotteet/nain-lajittelet-ja-kierratat-joulunajan-jatteet', False,
          'Jämsän kaupunki'),
    _area('Rauma', 'Rauma', 'Vie itse Hevossuon jäteasemalle', '0 €',
          'Kuusen voi viedä pyhien jälkeen maksutta Hevossuon jäteasemalle.',
          'https://www.rauma.fi/ajankohtaista/jouluna-syntyy-paljon-jatetta-tutustu-lajitteluohjeisiin/', False,
          'Rauman kaupunki'),
    _area('Kankaanpää', 'Kankaanpää',
          'Vie puujätteen vastaanottoon, ei jätepisteelle', 'Ei ilmoitettu',
          'Kuivuneen kuusen voi polttaa puuna, hakettaa kompostiin tai viedä puujätteen vastaanottoon. Kuusta ei saa laittaa '
          'jäteastiaan, jättää jätepisteelle eikä viedä haravointijätteen keräykseen. Kaupunki kertoo, että joinain vuosina '
          'kuusille on ollut oma keräys loppiaisena; tälle talvelle sellaista ei ole ilmoitettu.',
          'https://kankaanpaa.fi/wp-content/uploads/2026/12/2026_Joulun-lajitteluvinkkeja_paivitys.pdf', True,
          'Kankaanpään kaupunki'),
    _area('Lakeuden EKO', 'Liminka, Muhos, Tyrnävä, Utajärvi',
          'Vie itse risujätteen vastaanottoon', 'Risut 0 €',
          'Lakeuden EKO ei anna kuuselle omaa ohjetta. Kotitalouksien risut ja oksat otetaan kierrätysasemilla vastaan '
          'maksutta, enintään peräkärryllinen kerralla. Muhos (Heinäläntie 13) on auki ke ja pe klo 14–18, Tyrnävä '
          '(Mestarintie 12) to klo 14–18 ja Utajärvi (Mustikkakankaantie 40) ti klo 14–18. Limingan lajitteluasema Tupoksessa '
          '(Ratahaka 8a) on auki arkisin klo 14–18. Tarkista pyhien aukiolo ennen lähtöä.',
          'https://lakeudeneko.fi/jatepisteet/', False),
    _area('Raahe', 'Raahe', 'Vie itse jäteasemalle', '0 €',
          'Raahen jäteasema (Kiiluntie 167) ottaa joulukuuset vastaan haketettavaksi. Risujätteen vastaanotto on toistaiseksi '
          'maksutonta.',
          'https://www.raahe.fi/jatehuolto/jateasema', False, 'Raahen kaupunki'),
)

KYMENLAAKSO = (
    ('Maanantai 4.1.2027: Myllykoski, vanha Kouvola ja Valkeala', (
        ('15.30–15.45', 'Myllykoski, K-Supermarket, Keskikoskentie 3'), ('16.00–16.15', 'Pappikallio, Nietoskatu 1'),
        ('16.25–16.40', 'Eskolanmäki, S-market, Tasankotie 13'), ('16.50–17.05', 'Kankaro, K-Supermarket, Kartanokatu 2–6'),
        ('17.45–18.00', 'Vahtero, K-Market, Kalliokatu 1'), ('18.10–18.25', 'Tornionmäki, K-Supermarket, Utinkatu 65'),
        ('18.35–18.50', 'Lehtomäki, S-market, Haukikuja 2'), ('19.05–19.20', 'Jokela, S-market, Kauniskankaantie 2'))),
    ('Tiistai 5.1.2027: Kausala, Jaala, Kuusankoski ja Koria', (
        ('14.45–15.00', 'Kausala, K-Market, Merrankuja'), ('15.45–16.00', 'Jaala, S-market, Jaalantie 117'),
        ('16.15–16.30', 'Voikkaa, Kuusaantie/Huoltamokuja'), ('16.40–16.55', 'Tähtee, Tähteentie 25'),
        ('17.05–17.20', 'Kuusankoski, Tokmanni, Kiltatie 10'),
        ('17.30–17.45', 'Kuusankosken keskusta, Lukionkuja/Pallokentäntie'),
        ('17.55–18.10', 'Rantakulma, Väkevänkuja 2'), ('18.15–18.30', 'Mäyränkorpi, Mäyränkorventie 1'),
        ('18.45–19.00', 'Koria, K-Market, Kyminasemantie 6'))),
    ('Torstai 7.1.2027: Hamina ja Kotka', (
        ('13.40–13.55', 'Haminan keskusta, ekopiste, Rautatienkatu/Kaivokatu'),
        ('14.00–14.15', 'Hamina, Itäväylä, ekopiste, Helsingintie 1 A'),
        ('15.00–15.15', 'Mussalo, ekopiste, Hevossaarentie/Vanhalantie'),
        ('15.30–15.45', 'Kotka, ekopiste, Tokmanni, Suursaarenkatu 3'), ('16.00–16.15', 'Kotkan kauppatori, Kustaankatu 2'),
        ('16.30–16.45', 'Metsolan veneranta, ekopiste, Tilhintie 27/Teerentie'),
        ('17.00–17.15', 'Korela, K-Market, ekopiste, Peurantie 5'), ('17.30–17.45', 'Koivula, ekopiste, Koivulantie'),
        ('18.00–18.15', 'Metsäkulma, K-Market, ekopiste, Pokakuja 1'),
        ('18.30–18.45', 'Ristinkallio, ekopiste, Lautakatontie/Rosokatu'))),
)


# The three districts with their own collection points; read from the pipe companies' notices of 3.-4.12.2026.
HELSINKI = (
    ('Jätkäsaari', 'Neljä pistettä tammikuun 2027 ajan.',
     ('Juutinraumankatu 10, kadun pää puiston reunassa', 'Hietasaarenkuja 14, Rööri-kontin takana', 'Madeiranaukio',
      'Länsisatamankadun ja Välimerenkadun risteys, Rööri-kontin vieressä'),
     'https://jatkasaarenroori.fi/2026/12/03/vanhojen-joulukuusten-kerays-joulun-jalkeen-tammikuussa-2027/',
     'Jätkäsaaren jätteen putkikeräys 3.12.2026'),
    ('Kalasatama', 'Viisi pistettä loppiaisesta tammikuun loppuun.',
     ('Pohjoinen Verkkosaari: Kalasatamankadun ja Jääkairankujan väli, lyhtypylvään vieressä',
      'Eteläinen Verkkosaari: Tukkutorinkuja 12:n edusta, viheraukion lyhtypylvään vieressä',
      'Redin alue: Leonkadun varsi, Kalasatamanpuiston pohjoispää roskiksen vieressä',
      'Sompasaari: Loviseholminkujan eteläpää', 'Nihti: Nihdinranta 2, kanavan puolella jätesäiliön vieressä'),
     'https://kalasatamanimu.fi/2026/12/04/vanhojen-joulukuusten-kerays-tammikuussa-2027/',
     'Kalasataman jätteen putkikeräys 4.12.2026'),
    ('Kruunuvuorenranta', 'Kahdeksan pistettä loppiaisesta tammikuun loppuun.',
     ('Kruunuparkkien 1–5 lajitteluhuoneiden ulkoseinustat', 'Turumankatu 15–17, jätteen syöttöaseman aidan edusta',
      'Horisontti 2:n sisäpiha, pyörätelineiden ja penkin väli', 'Ellidankuja 1, jätekonttirivistön vasen puoli'),
     'https://rode.fi/2026/12/04/vanhojen-joulukuusten-kerays-tammikuussa-2027/',
     'Kruunuvuorenrannan jätteen putkikeräys 4.12.2026'),
)


def _key(name):
    return name.lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _anchor(name):
    value = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return '-'.join(''.join(c if c.isalnum() else ' ' for c in value).split())


def rows():
    """One row per municipality, alphabetically. A town listed twice is a data error."""
    result = []
    for area in AREAS:
        for town in area['towns']:
            price = area['price'] or PJHOY_PRICES[town] + ' €'
            result.append(dict(kunta=town, tapa=area['how'], hinta=price, alue=area['name'], source=area['source'],
                               dated=area['dated']))
    if len({r['kunta'] for r in result}) != len(result):
        raise ValueError('Municipality listed twice')
    return sorted(result, key=lambda r: _key(r['kunta']))


def csv_data(data):
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'keraystapa', 'hinta', 'jateyhtio', 'ohje_koskee_talvea_2027', 'lahde'))
    for r in data:
        writer.writerow((r['kunta'], r['tapa'], r['hinta'], r['alue'], 'kyllä' if r['dated'] else 'pysyvä ohje', r['source']))
    return output.getvalue()


def _table(caption, headers, body):
    return ('<div class="guide-summary-table tree-table"><table><caption>' + html.escape(caption) + '</caption><thead><tr>' +
            ''.join(f'<th scope="col">{html.escape(h)}</th>' for h in headers) + '</tr></thead><tbody>' + body +
            '</tbody></table></div>')


def _municipalities(data, path):
    body = ''.join(
        f'<tr><th scope="row"><a href="#{_anchor(r["alue"])}">{html.escape(r["kunta"])}</a></th>'
        f'<td>{html.escape(r["tapa"])}</td><td>{html.escape(r["hinta"])}</td></tr>' for r in data)
    return ('<p>Kunnan nimestä pääset alueen tarkempaan ohjeeseen ja lähteeseen. '
            f'<a href="{path}{CSV_NAME}" download>Lataa taulukko (CSV)</a></p>' +
            _table('Joulukuusen keräys tammikuussa 2027 kunnittain', ('Kunta', 'Miten', 'Hinta kuuselta'), body))


def _areas():
    parts = []
    for area in AREAS:
        note = '' if area['dated'] else ' Ohje on yhtiön pysyvä ohje, ei erillinen tiedote talvelle 2027.'
        towns = 'Kunnat: ' + ', '.join(area['towns']) + '.' if len(area['towns']) > 1 else 'Kunta: ' + area['towns'][0] + '.'
        parts.append(f'<section><h3 id="{_anchor(area["name"])}">{html.escape(area["name"])}</h3>'
                     f'<p>{html.escape(area["detail"] + note)}</p>'
                     f'<p>{html.escape(towns)} <a href="{html.escape(area["source"])}" rel="noopener noreferrer">'
                     f'Lähde: {html.escape(area["label"])}</a>.</p></section>')
    return ''.join(parts)


def _kymenlaakso():
    return ('<p>Tuo kuusi vasta, kun auto on pysäkillä.</p>' + ''.join(
        _table(day, ('Kello', 'Pysäkki'), ''.join(
            f'<tr><th scope="row">{time}</th><td>{html.escape(stop)}</td></tr>' for time, stop in stops))
        for day, stops in KYMENLAAKSO))


def _helsinki():
    return ('<p>Putkikeräysalueilla kuusi viedään omalle keräyspisteelle, josta se haetaan 1–2 kertaa viikossa tammikuussa. '
            'Kuusta ei saa jättää jätteen syöttöpisteiden eteen eikä muoviin käärittynä.</p>' + ''.join(
                f'<h3>{html.escape(name)}</h3><p>{html.escape(when)}</p><ul>' +
                ''.join(f'<li>{html.escape(spot)}</li>' for spot in spots) +
                f'</ul><p><a href="{url}" rel="noopener noreferrer">Lähde: {html.escape(label)}</a></p>'
                for name, when, spots, url, label in HELSINKI))


# The same answer inside the Christmas guide. ChatGPT's search re-reads the pages it knows every day but
# had not opened one new address of ours in four days (26 Dec 2026), and people ask from 27 December on.
SECTION = 'Mihin joulukuusi joulun jälkeen? Keräys tammikuussa 2027'
SECTION_ANCHOR = 'joulukuusi'
SECTION_FROM = '2026-12-26T23:00:00+02:00'
SECTION_UNTIL = '2027-02-01T00:00:00+02:00'
CITIES = ('Espoo', 'Helsinki', 'Hyvinkää', 'Hämeenlinna', 'Joensuu', 'Jyväskylä', 'Järvenpää', 'Kajaani', 'Kokkola', 'Kotka',
          'Kouvola', 'Kuopio', 'Lahti', 'Lappeenranta', 'Lohja', 'Mikkeli', 'Oulu', 'Pori', 'Porvoo', 'Rovaniemi', 'Salo',
          'Seinäjoki', 'Tampere', 'Turku', 'Vaasa', 'Vantaa')


def section(path):
    data = {r['kunta']: r for r in rows()}
    body = ''.join(
        f'<tr><th scope="row"><a href="{path}#{_anchor(r["alue"])}">{html.escape(r["kunta"])}</a></th>'
        f'<td>{html.escape(r["tapa"])}</td><td>{html.escape(r["hinta"])}</td></tr>' for r in map(data.__getitem__, CITIES))
    return ('<p>Osassa kunnista kuusi haetaan pihasta, osassa se viedään itse. Pääkaupunkiseudulla ja Jyväskylässä kuusen pitää '
            'olla paikallaan viimeistään loppiaisena 6.1.2027. Ota koristeet pois.</p>'
            f'<p><a href="{path}">Joulukuusen keräys {len(data)} kunnassa: ohjeet ja lähteet</a></p>' +
            _table('Joulukuusen keräys suurissa kaupungeissa', ('Kaupunki', 'Miten', 'Hinta kuuselta'), body))


def guide(path, origin):
    data = rows()
    title = 'Joulukuusen keräys 2027 kunnittain: milloin kuusi haetaan ja mitä se maksaa'
    description = (f'Milloin joulukuusi haetaan ja mihin sen voi viedä tammikuussa 2027? Ohjeet {len(data)} kuntaan: '
                   'Helsinki, Espoo ja Vantaa 7.1. alkaen, Tampere 7,10 €, Turku lajitteluasemalle, Jyväskylä 6.1. mennessä, '
                   'Kuopio maksutta, Kouvola ja Kotka keräysautolle.')
    answer = ('Pääkaupunkiseudulla HSY hakee joulukuuset maksutta 7.1.2027 alkaen, kun kuusi on pihalla viimeistään loppiaisena '
              '6.1. Tampereella nouto jäteastian viereltä maksaa 7,10 €. Turussa ja Oulussa kuusi viedään itse maksutta '
              'jäteasemalle. Jyväskylässä keräys on maksuton, jos kuusi on keräyspaikalla 6.1. mennessä. Kuopiossa Jätekukko '
              'hakee kuuset maksutta jäteastian viereltä. Ota koristeet pois.')
    sections = (
        (f'Joulukuusen keräys {len(data)} kunnassa', _municipalities(data, path)),
        ('Ohjeet ja lähteet alueittain', _areas()),
        ('Kouvolan, Iitin, Haminan ja Kotkan keräysauton aikataulu', _kymenlaakso()),
        ('Helsinki: Jätkäsaaren, Kalasataman ja Kruunuvuorenrannan kuusipisteet', _helsinki()),
        ('Tampere: Ranta-Tampellan ja Vuoreksen kuusipisteet',
         '<p>Ranta-Tampellan putkikeräysalueella kuusi viedään lähikeräyspisteelle viimeistään keskiviikkona 13.1.2027. '
         'Pisteet kertoo <a href="https://pjhoy.fi/palvelut/kierratyspalvelut-kotipihaan/putkikerays/ranta-tampellan-putkikerays/'
         'lajitteluohjeet-ranta-tampellassa/rtpisteet/" rel="noopener noreferrer">Pirkanmaan Jätehuolto</a>:</p>'
         '<ul><li>Helmisenraitti 1</li><li>Horisontti-aukio, Ranta-Tampellan kadun ja Verstaankadun kulmaus</li>'
         '<li>Ranta-Tampellan katu 12</li><li>Oskari Helmisen aukio, Koelaitoksenkadun ja Aspinniemenkadun kulmaus</li></ul>'
         '<p>Vuoreksessa ei ole enää omia kuusipaikkoja. Entisellä putkikeräysalueella kuusi viedään lähikeräyspisteelle '
         'sekajäteastian lähelle niin, ettei se ole roskia tuovien tiellä. Näin ohjeistaa '
         '<a href="https://vuores.fi/2026/12/22/joulun-ajan-jatehuolto-ja-uudet-lahikerayspisteet/" rel="noopener noreferrer">'
         'Vuoreksen aluesivusto</a>.</p><p>Muualla Pirkanmaalla kuusi jätetään sekajäteastian viereen: '
         '<a href="https://pjhoy.fi/joulukuusi/" rel="noopener noreferrer">Pirkanmaan Jätehuollon tiedote 29.12.2026</a>.</p>'),
        ('Vaasassa kuusesta tulee ahvenen kutupaikka 6.1.',
         '<p>Vaasan Onkilahdella kuusia upotetaan jään alle ahventen kutupaikoiksi loppiaisena keskiviikkona 6.1.2027 klo 10–14, '
         'Palosaaren puoleisella kalastuslaiturilla. Vain aidot kuuset kelpaavat. Kuusen voi tuoda rannan keräyspaikkaan, '
         'vaikka jää ei kantaisi. (<a href="https://www.vaasa.fi/tapahtumat/joulukuuset-kututuroiksi-tapahtuma-vaasassa-06-01-2027-klo-10-14/" '
         'rel="noopener noreferrer">Vaasan kaupunki</a>)</p>'),
        ('Mihin muovikuusi laitetaan?',
         '<p>Tekokuusi ei kuulu kuusikeräykseen. HSY:n alueella rikkinäinen tekokuusi on sekajätettä. Lounais-Suomessa ja '
         'Oulussa pääosin metallinen kuusi viedään metallinkeräykseen. Jos kuusessa on kiinteät valot, se on sähkölaite. '
         'Tarkista oman alueesi ohje yllä olevista lähteistä.</p>'),
        ('Mitä jos oma kunta puuttuu?',
         f'<p>Tiedot on tarkistettu jäteyhtiöiden sivuilta {CHECKED}. Taulukossa ovat vain kunnat, joiden jäteyhtiön oma ohje '
         'löytyi. Taloyhtiössä voi olla oma käytäntönsä, joten katso myös porraskäytävän ilmoitus. Kuntien jäteyhtiöt on '
         f'koottu <a href="{KIVO}" rel="noopener noreferrer">Kiertovoima KIVOn jäsenluetteloon</a>.</p>'),
    )
    organisation = {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'}
    article = {'@context': 'https://schema.org', '@type': 'Article', 'headline': title, 'description': description,
               'inLanguage': 'fi', 'dateModified': UPDATED, 'mainEntityOfPage': origin + path, 'author': organisation}
    dataset = {'@context': 'https://schema.org', '@type': 'Dataset', 'name': 'Joulukuusen keräys kunnittain, tammikuu 2027',
               'description': description, 'url': origin + path, 'dateModified': UPDATED, 'inLanguage': 'fi',
               'creator': organisation, 'isBasedOn': sorted({a['source'] for a in AREAS}), 'temporalCoverage': '2026-12/2027-02',
               'spatialCoverage': 'Suomi',
               'distribution': {'@type': 'DataDownload', 'encodingFormat': 'text/csv', 'contentUrl': origin + path + CSV_NAME}}
    return dict(path=path, title=title, description=description, answer=answer,
                source=AREAS[0]['source'], source_label='HSY ja muut kuntien jäteyhtiöt; lähde jokaisen alueen kohdalla',
                sections=sections, downloads={CSV_NAME: csv_data(data)}, structured_data=(article, dataset),
                related=(('/oppaat/joulu-2026/', 'Joulu 2026: välipäivät, uusivuosi ja loppiainen'),
                         ('/oppaat/uudenvuoden-ilotulitukset-2026/', 'Uudenvuoden ilotulitukset 2026 kaupungeittain'),
                         ('/oppaat/pyhapaivat-2027/', 'Kalenteri 2027: pyhäpäivät'),
                         ('/categories/kotimaa/', 'Kotimaan uutiset')))
