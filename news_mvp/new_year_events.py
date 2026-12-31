"""New Year dances, concerts and family events (31.12.2026 and the first days of January).

Every row was checked 23.12.2026 on the linked organiser, venue, performer or municipal page.
Fireworks have their own reviewed data in data/uusivuosi_2026.json. A row with no confirmed clock
says so; the regional event calendars show shifted clocks to servers, so times come from the text.
"""
from . import boxing_day

P, D, C, K = 'lapset', 'tanssit', 'konsertit', 'kirkot'
ROWS = [
(P,'Espoo','Tapiola','klo 17–20 lastenohjelmaa Espoon kulttuurikeskuksessa ja klo 18–22 valoteoksia kävelykeskuksessa. Lavalla klo 18 Windows95Man. Vapaa pääsy.',[('https://www.espoo.fi/uusivuosi', 'Espoon kaupunki')]),
(P,'Espoo','Museo Leikki, Tapiola','klo 10–17 koko perheen ysäribileet: disco, työpajoja, tietovisa ja glittertatuointeja. Sisältyy museon pääsylippuun.',[('https://www.espoo.fi/fi/tapahtumat/espooevents:agrjf4pf7u', 'Espoon kaupunki')]),
(P,'Helsinki','Kansalaistori','klo 17–18 koko perheen konsertti, esiintyjänä Hevisaurus. Maksuton.',[('https://helsinginuusivuosi.fi/lasten_uusivuosi', 'Helsingin uusivuosi')]),
(P,'Helsinki','Kanneltalo','klo 17–19 uudenvuoden disco päiväkoti- ja alakouluikäisille perheineen (Klaneettitie 5), osa Lux Helsinkiä.',[('https://tapahtumat.hel.fi/en/events/kulke%3A70233', 'Helsingin tapahtumakalenteri')]),
(P,'Helsinki','Tapanilan nuorisotalo','klo 18–00.30 maksuton juhla 13–17-vuotiaille: karaoke, disco ja tietovisa. Mukaan tarvitaan nuorisotalojen jäsenkortti.',[('https://tapahtumat.hel.fi/fi/events/helsinki:agrb2jld6m', 'Helsingin tapahtumakalenteri')]),
(P,'Imatra','Koskenparras','klo 19 kaupungin uudenvuoden vastaanotto kävelykadulla, klo 20 koskinäytös ja ilotulitus. Maksuton.',[('https://tapahtumat.ekarjala.fi/fi-FI/page/6af45d429dc0f300077ed467/Uudenvuoden%20vastaanotto%20Imatralla', 'Imatran kaupunki')]),
(P,'Jyväskylä','Mäki-Matin perhepuisto','klo 14–17 lapsiperheiden uusivuosi: Mimi ja Kuku, Lastenteatteri Loihun hahmoja ja uudenvuoden ennustuksia (Oikokatu 7). Maksuton ulkotapahtuma.',[('https://jyvaskyla.fi/uutinen/2026-11-12_joulukyla-jyvaskyla-tarjoaa-monenlaista-ohjelmaa-eri-puolilla-keskustaa-joulunavausta-juhlitaan', 'Jyväskylän kaupunki')]),
(P,'Jyväskylä','Veturitallit','klo 18–23 maksuton ja päihteetön ilta 13–20-vuotiaille: pakopelejä, työpajoja, dj ja nuorten bändejä.',[('https://www.jyvaskyla.fi/uutiset/2026-12-18_nuorille-toimintaa-joulun-ja-uudenvuoden-valipaivina-jyvaskylassa', 'Jyväskylän kaupunki')]),
(P,'Kajaani','rauniolinnan ympäristö','klo 18 koko kaupungin uusivuosi: tulitaidetta noin puoli tuntia, katsottavissa Kajaaninjoen rannoilta.',[('https://www.kajaani375.fi/koko-kaupungin-uusivuosi', 'Kajaani375')]),
(P,'Kemijärvi','VPK:n talo','klo 13–15 uudenvuoden disco lapsiperheille (Luusuantie 10). Vapaa pääsy.',[('https://kemijarvi.fi/tapahtumat/uudenvuoden-disco-lapsiperheille/', 'Kemijärven kaupunki')]),
(P,'Kokkola','kauppatori','klo 19–19.30 lasten ja perheiden uuden vuoden vastaanotto: tervehdykset, musiikkia ja pieni valoesitys. Vapaa pääsy.',[('https://www.kokkola.fi/tiedotteet/lasten-ja-perheiden-uuden-vuoden-vastaanotto/', 'Kokkolan kaupunki')]),
(P,'Kouvola','kauppakeskus Veturi','klo 15 alkaen Lastentaikuri JiiPee ja Sakke Saukkosen disko, klo 18.15 ilotulitus. Maksuton.',[('https://www.kymenlaaksonyt.fi/fi-FI/page/6b1807f443e2174f5d58cda9', 'KymenlaaksoNyt, Veturi')]),
(P,'Kuhmo','Kuhmo-talo','klo 18.30–19.15 Tapio Salomaan koko perheen taikashow, klo 19.50 kaupungin tervehdys ja klo 20 ilotulitus. Vapaa pääsy, narikka 2 €.',[('https://www.kuhmo.fi/uusivuosi-kuhmossa-nain-vuosi-2027-otetaan-vastaan/', 'Kuhmon kaupunki')]),
(P,'Kuusamo','Käylän kylä','klo 15–23 perinteiset jäälyhdyt palavat Käylänkosken varrella (Sallantie 53).',[('https://ruka.fi/fi/tapahtumat/kaylan-jaalyhdyt-uudenvuoden-aattona', 'Ruka')]),
(P,'Lohja','tori','klo 16–20 uudenvuoden karkelot: Kristian Meurman klo 16.15–18, lasten Tenavat Torilla klo 18–20 (Mölyapinat, Taikuri Jari ja disko). Maksuton.',[('https://www.lohja.fi/muut-uutiset/uudenvuoden-karkelot-lohjan-torilla-to-31-12-2026/', 'Lohjan kaupunki')]),
(P,'Mikkeli','Konserttitalo Mikaeli','klo 16.30 Lasten uusi vuosi, esiintyjänä lastenorkesteri Orffit. Kesto noin 45 minuuttia, liput ennakkoon tai ovelta.',[('https://mikaeli.fi/event/lasten-uusi-vuosi-lastenmusiikkiyhtye-orffit', 'Mikaeli')]),
(P,'Muonio','Kilpisjärventie 137','klo 17–19 maksuton uudenvuoden tapahtuma koko perheelle.',[('https://www.muonio.fi/tapahtumat/uudenvuoden-tapahtuma-muoniossa.html', 'Muonion kunta')]),
(P,'Oulu','Rotuaari','klo 19–20 Lasten uusivuosi: sirkusta, vatsastapuhuja, klovneja ja lopuksi tuli- ja pyroshow klo 19.50. Musiikkia klo 18.30 alkaen.',[('https://www.ouka.fi/uusivuosi', 'Oulun kaupunki')]),
(P,'Oulu','OuluZone','klo 12 alkaen rakettivapaa uusivuosi lemmikeille ja omistajille (Kuusamontie 3250): grilli klo 15–23 ja bingo klo 22. Majoittuminen ja pysäköinti 15 €/vrk.',[('https://tapahtumat.munoulu.fi/fi-FI/page/6b12653e7867264c6ca5315d', 'Oulun tapahtumakalenteri')]),
(P,'Paimio','OP-Areena','klo 11–15 jäädisco, jäällä klo 12–14 (Vistantie 55b). Liput 2 € tai perhe 5 €; lapsilla pitää olla kypärä.',[('https://www.paimio.fi/event/jaadisco-uudenvuodenaattona/', 'Paimion kaupunki')]),
(P,'Parikkala','Kummunkorkea koulu, Uukuniemi','klo 20–01 kylän uudenvuodenvastaanotto: kuivan kuusen heittokisa ja buffetruokailu (Kummun koulutie 19).',[('https://tapahtumat.ekarjala.fi/fi-FI/page/69fcb363a98da1000780236c/Uudenvuodenvastaanotto%20Uukuniemell%C3%A4%20%22Kuusenkaristajaiset%22', 'Etelä-Karjalan tapahtumakalenteri')]),
(P,'Pori','Asema44','klo 16–21 koko perheen juhla: Bollywoodia, latinomusiikkia ja salsaa (Itsenäisyydenkatu 44). Aikuiset 2 €, lapset ilmaiseksi.',[('https://tapahtumat.pori.fi/tapahtuma/systemhazfgtagk9', 'Porin tapahtumakalenteri')]),
(P,'Pudasjärvi','Siuruan kylätalo','klo 18–22 kylän uudenvuodenilta: kahvit, raketteja klo 19 ja karaokea (Konttilantie 332).',[('https://www.pudasjarvi.fi/tapahtumat/uuden-vuoden-tapahtuma-siurualla/', 'Pudasjärven kaupunki')]),
(P,'Puumala','Veeranranta','klo 19 ja 23 Vesiseinä-näytös: valoa ja kuvia vesipintaan, teemana Uusivuosi ja lumentaika.',[('https://puumala.fi/uusi-vuosi-2027-vesiseina-naytos/', 'Puumalan kunta')]),
(P,'Puumala','Sahanlahti Resort','koko perheen ulkoilupäivä rakettivapaalla alueella, pizzaa ja lohikeittoa klo 13–18. Saunapäivä klo 14–19 vaatii lipun.',[('https://www.sahanlahtiresort.fi/tapahtumakalenteri-/tapahtumakalenteri/sahanlahden-uusivuosi', 'Sahanlahti Resort')]),
(P,'Raisio','Playa del Raisio, Hahdenniemi','klo 19 alkaen mehua sadalle ensimmäiselle, klo 19.30 tulishow Kuumotus. Maksuton bussi kaupungintalolta klo 18.30, paluu klo 20.15.',[('https://kalenteri.turku.fi/fi-FI/page/6b05793e200dfc4d42e6fdf2', 'Turun seudun tapahtumakalenteri')]),
(P,'Rautalampi','seurakuntatalo','klo 15–16.30 uudenvuodenaaton olohuone: tarjoilua ja yhdessäoloa, sen jälkeen hartaus.',[('https://www.rautalampi.fi/tapahtumat/uuden-vuoden-aaton-olohuone-seurakuntatalolla/', 'Rautalammin kunta')]),
(P,'Rovaniemi','Lappia-talon edusta','klo 17–18.30 koko perheen uudenvuoden vastaanotto, isäntinä lumiukot.',[('https://www.visitrovaniemi.fi/fi/tapahtuma/uudenvuoden-vastaanotto', 'Visit Rovaniemi')]),
(P,'Savitaipale','Olkkolan Hovi','klo 20 ja 22 laser- ja valoshow perinteisen ilotulituksen sijaan (Olkkolantie 2). Maksullinen buffet klo 16–20.',[('https://tapahtumat.ekarjala.fi/fi-FI/page/6b19f7ca704f80000776f21e/Uuden%20vuoden%20laser-%20ja%20valoshow', 'Etelä-Karjalan tapahtumakalenteri')]),
(P,'Taivalkoski','Taivalvaaran hiihtokeskus','klo 19–21.10 moottorikelkkanäytöksiä, poroajelua, pulkkamäki ja ilotulitus.',[('https://taivalkoski.fi/tapahtumat/taivalvaaran-uusivuosi-2/', 'Taivalkosken kunta')]),
(P,'Turku','Kupittaa','klo 15–17.30 Lasten liikunnan ihmemaa 1–9-vuotiaille aikuisen kanssa (Tahkonkuja 5), sisään klo 17 asti. Vapaa pääsy.',[('https://kalenteri.turku.fi/fi-FI/page/6af4063487d68b5342e758e7', 'Turun tapahtumakalenteri')]),
(P,'Uurainen','nuorisotalo','klo 16–22 uudenvuodenilta 6.-luokkalaisille ja sitä vanhemmille nuorille.',[('https://uurainen.fi/ajankohtaiset/nuokkarin-vuodenvaihde/', 'Uuraisten kunta')]),
(P,'Virrat','jäähalli','<strong>ke 30.12.</strong> klo 18.15–20 jäädisco koko perheelle. Maksuton.',[('https://www.virrat.fi/tapahtumakalenteri?eventid=2748', 'Virtain kaupunki')]),
(P,'Ylöjärvi','liikuntakeskus ja jäähalli','klo 16–20 liikuntaa ja musiikkia, lavalla lastenyhtye Sähköankerias. Klo 20 ilotulitus.',[('https://www.ylojarvi.fi/uudenvuodenaattona-liikuntaa-musiikkia-ja-ilotulitus-ylojarvella/', 'Ylöjärven kaupunki')]),
(D,'Asikkala','Hotelli Tallukka, Vääksy','iltapäivällä Harri Nuutinen duo ja illalla Kari Hirvonen &amp; Onnentähti. Tarkista kellonaika tanssipaikalta.',[('https://tallukka.fi/paivatanssit', 'Hotelli Tallukka')]),
(D,'Hankasalmi','Revontuli Resort','klo 20–23.30 Hannu Pietiläinen ja Oldfarts sekä karaokea.',[('https://keskisuomi.fi/tapahtuma/uudenvuoden-aaton-livemusiikki-ja-karaokeilta', 'Keski-Suomi')]),
(D,'Harjavalta','V2 – Viihteen Valtatie','Pekkaniskan Pojat, 23 €. Tarkista kellonaika tanssipaikalta.',[('https://v-2.fi', 'V2 – Viihteen Valtatie')]),
(D,'Helsinki','Musiikkitalo','aulatanssit klo 15–17 Kyösti Mäkimattila ja klo 21–24 Sonja Lumme. Vapaa pääsy.',[('https://musiikkitalo.fi/konsertit-ja-tapahtumat/vuodenvaihteen-aulatanssit-31-12-2026', 'Musiikkitalo')]),
(D,'Helsinki','Kulttuuritehdas Korjaamo','We Love Helsingin uudenvuodentanssit: neljä tanssilattiaa ja yhteislaulukaraoke (Töölönkatu 51). Tarkista kellonaika lipunmyynnistä.',[('https://tapahtumat.hel.fi/fi/tapahtumat/helsinki%3Aagq3dfxnmq', 'Helsingin tapahtumakalenteri')]),
(D,'Helsinki','Kulttuuritalo','klo 21–04 Kultsan uudenvuoden disko, ennakkoliput 25 € ja toimitusmaksut. Ikäraja 18.',[('https://kulttuuritalo.fi/tapahtuma/2026-12-31/kultsan-uudenvuoden-disko-3/', 'Kulttuuritalo')]),
(D,'Hyvinkää','Järjestötalo','Helminauha. Tarkista kellonaika tanssipaikalta.',[('https://magnumlive.fi/keikkakalenteri/', 'MagnumLive, keikkakalenteri')]),
(D,'Imatra','Imatran Kylpylä','klo 21–02 Keijo Hietikko &amp; LAKIA, 10 €.',[('https://imatrankylpyla.fi/kaikki-tapahtumat/uudenvuodenaaton-tanssit-', 'Imatran Kylpylä')]),
(D,'Imatra','Imatran Valtionhotelli','klo 21–02 uudenvuoden disco kellarissa, DJ Marco, 15 € ovelta. Ikäraja 18.',[('https://tapahtumat.ekarjala.fi/fi-FI/page/6b23cbe9d10cb90007102a84/Uudenvuoden%20disco%20%7C%20DJ%20Marco', 'Etelä-Karjalan tapahtumakalenteri')]),
(D,'Joensuu','Joku-talo','klo 19–23 Jaska Mäkynen &amp; Nelostie, tanssikurssi klo 18. Liput ovelta 22 €, 16–21-vuotiaat ja opiskelijat 15 €.',[('https://tapahtumat.pohjois-karjala.fi/fi-FI/page/6afec04f9a8d5900070bf0b3', 'Pohjois-Karjalan tapahtumakalenteri')]),
(D,'Joensuu','Sokos Hotel Kimmel','klo 18 alkaen uuden vuoden vastaanotto: cocktailpöytä, stand upia ja Juliana &amp; Dancing Monkeys, 38 €. Ikäraja 18.',[('https://www.raflaamo.fi/en/news/12232-uudenvuoden-vastaanotto-kimmelissa', 'Raflaamo')]),
(D,'Joensuu','Kerubin Kellari','klo 23–04 Uudenvuoden Superdisko, DJ Fykth. Liput 4 € ennakkoon, 6 € ovelta.',[('https://tapahtumat.joensuu.fi/fi-FI/page/6b2a4a70ed64af0007a03619', 'Joensuun tapahtumakalenteri')]),
(D,'Juuka','Työppäri, Puu-Juuka','klo 18–22 Anna-Liisa Räsänen &amp; Onnenkulkijat, 12 € (vain käteinen).',[('https://www.pohjoiskarjala.com/kunnat/juuka/tapahtumat/1002417-uuden-vuoden-tanssit-juuan-tyopparilla', 'Pohjoiskarjala.com'), ('https://tapahtumat.pohjois-karjala.fi/fi-FI/page/6a87a6f1a2959eeb6bdd0455', 'Pohjois-Karjalan tapahtumakalenteri')]),
(D,'Kauhajoki','Aronkeidas','tangokuningatar Raija Mäntyniemi. Tarkista kellonaika tanssipaikalta.',[('https://gramofoni.fi/artistit/raija-mantyniemi/', 'Gramofoni')]),
(D,'Kemi','Sataman Krouwi','buffet klo 16–20 (17 €) ja A-Crew Acoustic klo 21.30 (15 €).',[('https://www.kemi.fi/tapahtumat/new-year-party-a-crew-krouwissa-31-12-2026', 'Kemin kaupunki')]),
(D,'Kemijärvi','VPK:n talo','klo 18–21 Duuriseiska, kaupungin uudenvuodenpuhe klo 18.30. Vapaa pääsy, ikäraja 18.',[('https://kemijarvi.fi/tapahtumat/uudenvuoden-tanssit/', 'Kemijärven kaupunki')]),
(D,'Keuruu','Keurusselkä Resort','klo 20–24 Oskar Lehtinen &amp; Kajo. Ennakkoon 19 € ja toimitusmaksu, ovelta 22 €.',[('https://keuruu.fi/tapahtumat/keurusselka-resortin-uusi-vuosi/', 'Keuruun kaupunki')]),
(D,'Kitee','Pajarinhovi','klo 20–00.30 Pasi Kivimäki &amp; N.Y.T., ravintolan puolella karaoke.',[('https://pajarinhovi.fi/tanssiohjelma', 'Pajarinhovi')]),
(D,'Kouvola','Hotelli Sommelo','ovet klo 21, DJ Vesku klo 21.30–01.30, 10–12 €.',[('https://www.kymenlaaksonyt.fi/fi-FI/page/6b056140831a864c59332019', 'KymenlaaksoNyt')]),
(D,'Kristiinankaupunki','Hans-Inn, Lapväärtti','klo 18.30 alkaen, noutopöytä klo 18.30–21 (15 €, lapset 10 €), baari auki klo 01.30 asti.',[('https://www.vaasa.fi/tapahtumat/uudenvuoden-ilta-hans-innissa', 'Vaasan tapahtumakalenteri')]),
(D,'Kuopio','Kylpylähotelli Rauhalahti','Mikko Mäkeläinen &amp; Myrskylyhty, 19 €. Lipunmyynti ilmoittaa alkamisajaksi klo 20 ja Hello Kuopio klo 21, joten tarkista aika.',[('https://rauhalahti.seat4.me/', 'Rauhalahden lipunmyynti'), ('https://hellokuopio.fi/tapahtuma/uudenvuodenaatto-bilebandi-jupiter', 'Hello Kuopio')]),
(D,'Kuopio','Sokos Hotel Puijonsarvi','klo 20–24 Puikkarin uuden vuoden bileet.',[('https://hellokuopio.fi/tapahtuma/legendaariset-uuden-vuoden-bileet', 'Hello Kuopio')]),
(D,'Laukaa','Peurunka','ilotulitus rannassa klo 21, bilebändi Gepardi ravintolassa klo 22, 15 €. Ikäraja 18.',[('https://keskisuomi.fi/tapahtuma/uusi-vuosi-peurungassa', 'Keski-Suomi')]),
(D,'Lieksa','Grill it! Koli','klo 22.30 bilebändi Turusen Pyssy, vapaa pääsy.',[('https://raflaamo.fi/fi/tapahtuma/2469/vuosi-vaihtuu-kolilla-bilebandi-turusen-pyssy-31122026', 'Raflaamo')]),
(D,'Liperi','Yhteisötalo','klo 18–22 perinteiset uuden vuoden tanssit (Opintie 2), enintään 10 €, vain käteinen.',[('https://tapahtumat.pohjois-karjala.fi/fi-FI/page/6af181051732c1000749980a', 'Pohjois-Karjalan tapahtumakalenteri')]),
(D,'Lohja','Tanhuhovi','klo 19–00.30 Hanna Hirvonen ja Norolan Pojat sekä J. Eskelinen ja Legenda, 23 € ovelta.',[('https://www.tanhuhovi.fi/', 'Tanhuhovi')]),
(D,'Lohja','Lohja Spa, Karjalohja','dj klo 21, Turmion Kätilöt ja Ruoska noin klo 22.30 alkaen, 49 €.',[('https://lohjaspa.fi/tapahtumat/keikkakalenteri', 'Lohja Spa &amp; Resort')]),
(D,'Mikkeli','Kulttuuritalo Tempo','Weranta. Tarkista kellonaika tanssipaikalta.',[('https://magnumlive.fi/keikkakalenteri/', 'MagnumLive, keikkakalenteri')]),
(D,'Nakkila','Nakkilan Verstas','klo 19–02 kieltolakiteemaiset bileet, 10-henkinen SlowGang.',[('https://nakkila.fi/tapahtuma/uudenvuodenbileet-teemana-kieltolaki/', 'Nakkilan kunta')]),
(D,'Nurmijärvi','Ruusulinna','klo 19–01 Saija Tuupanen &amp; eXmiehet, Tiuku &amp; SuomiBros ja MiSiO, 25 €.',[('https://ruusulinna.net/ohjelma', 'Ruusulinna')]),
(D,'Orivesi','Taiston talo','klo 15 Kalle Jussila.',[('https://www.viihdeohjelmat.fi/kalle-jussila', 'Viihdeohjelmat')]),
(D,'Pieksämäki','Kari Tapio Paalupaikka, Veturitallit','klo 20–24 Keiski &amp; ENO, 25 €.',[('https://www.pieksamaki.fi/tapahtumat/keiski-eno-kari-tapio-paalupaikalla/', 'Pieksämäen kaupunki')]),
(D,'Pori','Punainen Kukko (PK)','klo 22–04 Pauliina Puurila Band, 15 €. Ikäraja 20.',[('https://tapahtumat.pori.fi/tapahtuma/systemtal7xhyqdc', 'Porin tapahtumakalenteri')]),
(D,'Rantasalmi','Rinssi-Eversti','Kopernikus soittaa suomirokkia, 15 €. Tarkista kellonaika ravintolasta.',[('https://tapahtumat.savonlinna.fi/fi-FI/page/6af6ab80d866e9000719710e', 'Savonlinnan tapahtumakalenteri')]),
(D,'Rovaniemi','Saarenkylän nuorisoseura','klo 19–23 uudenvuoden tanssit (Napapiirintie 10), 20 €, alle 25-vuotiaat puoleen hintaan.',[('https://www.visitrovaniemi.fi/wp-content/uploads/thisweek_suomi53_26.pdf', 'Rovaniemen matkailuneuvonta')]),
(D,'Sievi','Urjanlinna','Marita Taavitsainen, 22 €. Tarkista kellonaika tanssipaikalta.',[('https://urjanlinna.net/tanssikalenteri', 'Urjanlinna')]),
(D,'Siilinjärvi','Kunnonpaikka','klo 21–00.30 Anitta Mattila &amp; Bonita, 19 €. Ilotulitus rannassa klo 20.',[('https://kunnonpaikka.com/tiedotteet/uudenvuoden-ohjelma-2026', 'Kunnonpaikka')]),
(D,'Tampere','Hepokatti','Pirttijoki. Tarkista kellonaika tanssipaikalta.',[('https://magnumlive.fi/keikkakalenteri/', 'MagnumLive, keikkakalenteri')]),
(D,'Tampere','Keinupuistokeskus','klo 13 uuden vuoden tanssit, Jari Grek (Orivedenkatu 28).',[('https://sointusenioripalvelut.fi/tapahtumat/tapahtuma/uuden-vuoden-tanssit-2', 'Sointu Senioripalvelut')]),
(D,'Turku','VPK:n talo (Brankulla)','klo 19–23.45 Jarkko Salmi &amp; Sunset ja Tsuubiduu, 25 € (Eskelinkatu 5).',[('https://kalenteri.turku.fi/fi-FI/page/6b182652831a864c59576923', 'Turun tapahtumakalenteri')]),
(D,'Turku','Radisson Blu Marina Palace','ovet klo 18: Heartbeat, Show DJ Miika &amp; Sax ja klo 22 Kakkupojat. Ennakkoon 22 € ja kulut, ovelta 30 €. Ikäraja 20.',[('https://www.raflaamo.fi/fi/tapahtuma/6244/marinan-saihkyvat-uudenvuodenjuhlat-31122026', 'Raflaamo')]),
(D,'Utajärvi','Rokua','klo 20.45 alkaen Aallonharja, 17 €.',[('https://www.rokua.com/tapahtumat/rokuan-uusivuosi/', 'Rokua Health &amp; Spa')]),
(D,'Vaala','Pirates Bay, Happy Beach','Ässät. Tarkista kellonaika ravintolasta.',[('https://assat-orkesteri.net/keikka/camping-happy-beach-torstai', 'Ässät')]),
(D,'Vaasa','Ravintola Waskia','klo 21–01 Carisma, 25 €.',[('https://scandichotels.com/fi/hotellit/scandic-waskia/tapahtumat-ja-esiintyjat-ravintola-waskia', 'Scandic Waskia')]),
(D,'Kauhajoki','Aronkeidas','<strong>pe 1.1.</strong> klo 19.30–23.30 Saija Tuupanen &amp; eXmiehet sekä Leif Mäntyniemi &amp; Humppaveijot, 25 €.',[('https://tanssi.net/cal/events/2027/01/01/', 'Tanssi.net'), ('https://magnumlive.fi/keikkakalenteri/', 'MagnumLive, keikkakalenteri')]),
(D,'Nokia','Kerhola','<strong>pe 1.1.</strong> klo 17–22 uudenvuodenpäivän juhlapäivätanssit, Weranta.',[('https://www.tanssiin.fi/tanssilavat/kerhola', 'Tanssiin.fi'), ('https://magnumlive.fi/keikkakalenteri/', 'MagnumLive, keikkakalenteri')]),
(D,'Pieksämäki','Kari Tapio Paalupaikka','<strong>la 2.1.</strong> klo 19–23 Saija Tuupanen &amp; eXmiehet, 25 €.',[('https://www.pieksamaki.fi/tapahtumat/uusi-vuosi-kera-saija-tuupanen-exmiehet-kari-tapio-paalupaikalla/', 'Pieksämäen kaupunki')]),
(D,'Salo','Halikon nuorisoseura','<strong>pe 1.1.</strong> klo 18–20.45 Taina Laiho, Katriina Rainio ja Timo Rautala, 15 €.',[('https://www.tanssiin.fi/tanssilavat/halikon-nuorisoseura/', 'Tanssiin.fi')]),
(D,'Sastamala','Häijään Krouvi','<strong>pe 1.1.</strong> klo 20–24 Keiski &amp; ENO, 25 €.',[('https://gramofoni.fi/tanssipaikat/haijaan-krouvi', 'Gramofoni')]),
(D,'Somero','Teeriharju','<strong>pe 1.1.</strong> klo 19 Energia, 20 €.',[('https://teeriharju.fi/', 'Teeriharju')]),
(C,'Helsinki','Musiikkitalo','klo 19 Helsingin Barokkiorkesterin uudenvuoden juhlakonsertti, 15–65 €.',[('https://musiikkitalo.fi/konsertit-ja-tapahtumat/hebo-uudenvuoden-juhlakonsertti-31-12-2026', 'Musiikkitalo')]),
(C,'Helsinki','Tuomiokirkko','klo 19 Helsingin filharmonisen kuoron uudenvuoden konsertti, 38 €, kesto puolitoista tuntia.',[('https://www.netticket.fi/uudenvuoden-konsertti', 'NetTicket')]),
(C,'Helsinki','Temppeliaukion kirkko','<strong>pe 1.1.</strong> klo 18–19.30 Uuden Vuoden Konsertti 2027. Maksuton, käsiohjelma 10 €.',[('https://sivistysrahasto.fi/uuden-vuoden-konsertti-2027', 'Kansan Sivistysrahasto')]),
(C,'Helsinki','Kulttuuritalo','<strong>la 9.1.</strong> klo 19 Uudenvuoden Wieniläiskonsertti, Schönbrunnin Linnanorkesteri, alkaen 74,50 €.',[('https://kulttuuritalo.fi/tapahtuma/uudenvuoden-wienilaiskonsertti', 'Kulttuuritalo')]),
(C,'Hyvinkää','Hyvinkääsali','klo 18 Hyvinkään Orkesterin uudenvuoden konsertti, viulusolistina Lilja Haatainen. Liput 40, 35 ja 20 €.',[('https://www.hyvinkaanorkesteri.fi/konsertit', 'Hyvinkään Orkesteri')]),
(C,'Imatra','Kulttuuritalo Virta','<strong>pe 1.1.</strong> klo 18 Imatran Uudenvuoden Gaala: Angelika Klas, Maria Lund ja Tero Harjunniemi, alkaen 45,50 €. Toinen esitys la 2.1.',[('https://kulttuuritalovirta.fi/event/imatra-uudenvuoden-gaala-3', 'Kulttuuritalo Virta')]),
(C,'Imatra','Valtionhotellin puisto','klo 17 SounDome-jääsoitinkonsertti, myös pe 1.1. ja la 2.1. klo 17.',[('https://imatranvaltionhotelli.fi/soundome', 'Imatran Valtionhotelli')]),
(C,'Joensuu','Carelia-sali','klo 18 Joensuun kaupunginorkesterin uudenvuoden konsertti Johann Straussin sävelin, 40, 37 ja 28 €.',[('https://joensuunkaupunginorkesteri.fi/events/uudenvuoden-konsertti-2026', 'Joensuun kaupunginorkesteri')]),
(C,'Kajaani','kirkko','uudenvuodenaaton Urkufanfaari: urku- ja torvimusiikkia (Kirkkokatu 19). Maksuton. Tarkista kellonaika seurakunnasta.',[('https://www.tapahtumienkainuu.fi/fi-FI/page/6af55cec1732c100074a052f', 'Kainuun tapahtumakalenteri')]),
(C,'Kittilä','kirkko','<strong>su 3.1.</strong> klo 17 Särestön Kamarikonserttien uudenvuoden konsertti Joy to the World!',[('https://www.kittila.fi/tapahtumat/uudenvuoden-konsertti-joy-world-kittilan-kirkko-su-312027-klo-17', 'Kittilän kunta')]),
(C,'Kuhmo','Kuhmo-talo','<strong>pe 1.1.</strong> klo 18–19.30 Carvalacciduon uudenvuodenpäivän konsertti, 15 €.',[('https://www.kuhmo.fi/uusivuosi-kuhmossa-nain-vuosi-2027-otetaan-vastaan/', 'Kuhmon kaupunki'), ('https://www.tapahtumienkainuu.fi/fi-FI/page/6b06dfd0661ad3000734f9d0', 'Kainuun tapahtumakalenteri')]),
(C,'Naantali','Kristoffer-sali','klo 18 Sunny Side Swing Bandin Sävelten ilotulitus, noin kaksi tuntia, 25 €.',[('https://visitnaantali.com/tapahtumakalenteri/savelten-ilotulitus-saihkyva-paatos-vuodelle-2026', 'Visit Naantali')]),
(C,'Pori','Fiini','<strong>pe 1.1.</strong> klo 12.15 Wienin filharmonikkojen konsertti suorana salin isolta näytöltä. Maksuton, ei ennakkoilmoittautumista.',[('https://tapahtumat.pori.fi/tapahtuma/systemsmqk3s7kfk', 'Porin tapahtumakalenteri')]),
(C,'Rovaniemi','kirkko','klo 23 uuden vuoden ja urkujen juhlavuoden aattokonsertti. Vapaa pääsy.',[('https://www.visitrovaniemi.fi/wp-content/uploads/thisweek_suomi53_26.pdf', 'Rovaniemen matkailuneuvonta')]),
(C,'Savonlinna','Savonlinnasali','klo 19 Big Bang Big Band 80’s. Ennakkoon 40 €, ovelta 42,50 €, alle 18-vuotiaat ja opiskelijat 20 €.',[('https://www.savonlinnanorkesteri.fi/2026', 'Savonlinnan Orkesteri')]),
(C,'Tampere','Kaukaharjukeskus','klo 13.30 uuden vuoden konsertti, haitaristi Tauno Honkala (Keskisenkatu 13–15).',[('https://sointusenioripalvelut.fi/tapahtumat/tapahtuma/uuden-vuoden-konsertti-haitaristi-tauno-honkala', 'Sointu Senioripalvelut')]),
(C,'Tampere','Tampere-talo','<strong>pe 8.1.</strong> klo 19 Uudenvuoden Wieniläiskonsertti, 59,50–79,50 €. <strong>La 9.1.</strong> klo 15 Tampere Filharmonian uudenvuodenkonsertti: Beethoven 5.',[('https://www.tampere-talo.fi/tapahtuma/uudenvuoden-wienilaiskonsertti-schonnbrunnin-linnanorkesteri', 'Tampere-talo'), ('https://tamperefilharmonia.fi/tapahtuma?date=09.01.2027&amp;event-id=6abbaaa49633540007497f05&amp;time=15.00+-+16.45', 'Tampere Filharmonia')]),
(C,'Turku','Musiikkitalo Fuuga','klo 18 uudenvuoden konsertti: Laura Voutilainen, Maria Lund, Mikael Saari ja Teemu Roivainen, 60–70 €. Jatkot klo 20–23.30, pelkkä jatkolippu 20 €, ikäraja 18.',[('https://www.musiikkitalofuuga.fi/tapahtumat/uuden-vuoden-afterglow', 'Musiikkitalo Fuuga')]),
(C,'Vaasa','kaupungintalon edusta','klo 18–21.45 valo- ja musiikkishow, musiikista vastaa Janne Hyöty. Maksuton.',[('https://www.vaasa.fi/tapahtumat/uudenvuoden-valo-ja-musiikkishow', 'Vaasan kaupunki')]),
(K,'Helsinki','Kallion kirkko','klo 18 iltamessu.',[('https://helsinginseurakunnat.fi/artikkelit/joulukallionseurakunnassa', 'Kallion seurakunta')]),
(K,'Hämeenlinna','Rengon kirkko','klo 23 uudenvuoden aattohartaus.',[('https://hameenlinna-vanajanseurakunta.fi/tapahtumat/', 'Hämeenlinna-Vanajan seurakunta')]),
(K,'Juuka','kirkko','klo 23.30–24 yöhartaus, lopuksi kirkonkellot ja virsi kirkon portailla.',[('https://www.pohjoiskarjala.com/kunnat/juuka/tapahtumat/1002418-uudenvuodenaaton-yohartaus-juuan-kirkossa', 'Pohjoiskarjala.com')]),
(K,'Kitee','kirkko','klo 18 uuden vuoden aaton hartaus.',[('https://keskikarjalanseurakunta.fi/tapahtumahaku/uuden-vuoden-aaton-hartaus', 'Keski-Karjalan seurakunta')]),
(K,'Kivijärvi','Museoriihi','klo 15–15.20 vanhan vuoden kiitoshartaus.',[('https://www.kivijarvi.fi/tapahtumat/hartaus-museoriihessa', 'Kivijärven kunta')]),
(K,'Mäntsälä','kirkko','klo 18 uudenvuodenaaton musiikkihartaus.',[('https://mantsalanseurakunta.fi/joulu', 'Mäntsälän seurakunta')]),
(K,'Orimattila','kirkko','klo 18 rukoushetki.',[('https://orimattilanseurakunta.fi/osallistu/joulun-aika', 'Orimattilan seurakunta')]),
(K,'Oulu','Tuomiokirkko','klo 19 uudenvuodenaaton hartaus.',[('https://oulunseurakunnat.fi/tapahtumahaku/uudenvuodenaaton-hartaus', 'Oulun seurakunnat')]),
(K,'Pöytyä','Yläneen kirkko','klo 18 uudenvuoden aaton hartaus.',[('https://poytyanseurakunta.fi/tapahtumahaku/uudenvuodenaaton-kynttilahartaus-ylaneen-kirkossa', 'Pöytyän seurakunta')]),
(K,'Rauma','Kodisjoen kirkko','klo 18 uudenvuodenaaton hartaus.',[('https://raumanseurakunta.fi/tapahtumahaku/hartaushetki', 'Rauman seurakunta')]),
(K,'Uusikaupunki','Uusi kirkko','klo 18 uudenvuodenaaton hartaus.',[('https://visituusikaupunki.fi/fi/ajankohtaista/joulukuun-tapahtumavinkkeja-15122026-612027', 'Visit Uusikaupunki')]),
# ski resorts, hotels and spas, read on their own pages 24.12.2026
(P,'Hyrynsalmi','Ukkohalla','klo 15 lasten karkkibingo ja klo 16 limudisko Hello Halla Restaurantissa. Rinteet ovat auki klo 10–22.',[('https://ukkohalla.fi/tapahtumat/ukkohallan-uusivuosi-2026/', 'Ukkohalla')]),
(P,'Kemi','Sisäsatama','klo 15–18 jäälyhtytalkoot Rantabulevardilla: tuo oma lyhty, maksuttoman kynttilän saa Sataman Krouwista tai Ravintola Meritähdestä. Pulkkamäki on valaistu värivaloin.',[('https://www.kemi.fi/tiedotteet/tehdaan-yhdessa-kemin-sisasatamasta-uudenvuoden-tunnelmallisin-kavelykatu/', 'Kemin kaupunki')]),
(P,'Kolari','Ylläs','rinteissä saa laskea puoleenyöhön asti, ja ilotulitus on Ylläsjärven puolella noin klo 00.',[('https://ski.yllas.fi/tapahtumat/uuden-vuoden-aatto-yomaki-ja-ilotulitus-36241ef1', 'Ylläs Ski Resort')]),
(P,'Kuusamo','Ruka, eturinteet','klo 19.30 ja 00 hiihdonopettajien soihtulasku, musiikkia ja rinnevalaistus. Parhaat katselupaikat ovat Kaltiolammen ympärillä.',[('https://www.ruka.fi/fi/tapahtumat/uuden-vuoden-soihtulaskunaytos', 'Ruka')]),
(D,'Forssa','Ravintola Status','uudenvuoden bileet klo 22 alkaen (Wahreninkatu 4).',[('https://ravintolastatus.fi/tapahtuma/uudenvuoden-bileet/', 'Ravintola Status')]),
(D,'Hanko','Restaurant Segel','klo 17–24 uudenvuodenaaton illallinen, seitsemän ruokalajia 99 € (Satamakatu 9). Pöytä varataan ennakkoon.',[('https://hanko.fi/tapahtumat/uudenvuodenaatto-segelissa/', 'Hangon kaupunki')]),
(D,'Helsinki','Halo, Kamppi','klo 20–22 stand up -ilta: Fabe, Mebe, Minna Tuominen ja Jussi Lankoski, 28 € (Ruoholahdenkatu 21). Ikäraja 18.',[('https://www.nauramaan.com/uudenvuodenaaton-stand-up-show-helsinki-2026-12-31', 'Nauramaan.com')]),
(D,'Hollola','Messilä Camping','uudenvuodenaaton tanssit Vesijärven rannassa (Rantatie 5), ravintola avataan klo 14 ja kokko syttyy klo 22.',[('https://campingmessila.fi/', 'Messilä Camping')]),
(D,'Hyrynsalmi','Ukkohalla','klo 21–04 Domiviio klo 23.15 ja 00.30 sekä DJ Tiiro. Vapaa pääsy, ikäraja 18.',[('https://ukkohalla.fi/tapahtumat/uusivuosi-ukkohallassa/', 'Ukkohalla')]),
(D,'Ikaalinen','Ikaalinen Spa','ovet klo 21.30, LeeWings soittaa Leevi and the Leavingsiä klo 23. Ennakkoon 20 €, ovelta 25 €. Ikäraja 18.',[('https://ikaalinen.fi/tapahtumat/leewings', 'Ikaalisten kaupunki')]),
(D,'Jämsä','Himos Areena','kolme bileiltaa: to 31.12. Korelon, pe 1.1. Playa ja la 2.1. Dog Hustlers, yhteislippu 60 €. Tarkista kellonaika järjestäjältä.',[('https://himosravintolat.fi/himosareena/uusivuosi/', 'Himos ravintolat')]),
(D,'Karkkila','Tehtaan Hotelli, Klubin ravintola','klo 18–22 illallinen ja musiikkia: Soile Närhi, harmonikka, ja Riikka Lehtonen, laulu, 69 €. Pöytä varataan ennakkoon.',[('https://www.tehtaanhotelli.fi/uudenvuodenaaton-illallinen-31-12-2026/', 'Tehtaan Hotelli')]),
(D,'Kittilä','Hullu Poro Areena, Levi','klo 21 alkaen, louna0nline noin klo 23 ja Tungevaag noin klo 00.05. Ennakkoon 33 €, ovelta 38 €. Ikäraja 18.',[('https://www.levi.fi/tapahtumat/tungevaag-ja-ouna0nline/', 'Visit Levi')]),
(D,'Kolari','Taiga, Äkäslompolo','klo 22–04 Tuomo Pee klo 00.30 ja DJ Lexington. Ei pääsymaksua.',[('https://yllas.fi/tapahtumat/taigan-uusi-vuosi-31-12-2026-tuomo-pee-ja-dj-lexington', 'Ylläs')]),
(D,'Kuhmo','Hotelli Kalevala','klo 18–21 gaalaillallinen, 54 € (varaa ennakkoon), ja klo 21.30–00.30 karaoke.',[('https://hotellikalevala.fi/uudenvuoden-juhlaillallinen/', 'Hotelli Kalevala')]),
(D,'Kuusamo','Ravintola Piste, Ruka','klo 22–04 Dog Hustlers ja Titi’s Magic Dancers, show klo 00. Ennakkoon 20 €.',[('https://www.ruka.fi/fi/tapahtumat/new-year-31122026-piste', 'Ruka')]),
(D,'Kuusamo','Ravintola Zone, Ruka','klo 23 alkaen, Faija klo 00.15. Ennakkoon 15 €, ovelta 17 €.',[('https://www.ruka.fi/fi/tapahtumat/faija-zonessa', 'Ruka')]),
(D,'Salla','Papana Pupi, Sallatunturi','klo 22.30–03 Gimme ABBA! -show, esitys klo 23. Liput ovelta (Hangasjärventie 1).',[('https://www.visitsalla.fi/tapahtumat/gimme-abba-show-papana-pupi/', 'Visit Salla')]),
(C,'Kittilä','Marian kappeli, Levi','<strong>pe 1.1.</strong> klo 19 Hyvää uuttavuotta! -konsertti. Vapaa pääsy.',[('https://www.levi.fi/tapahtumat/hyvaa-uuttavuotta-konsertti/', 'Visit Levi')]),
(P,'Parainen','Nauvo, Strandstigen','klo 17–18 lasten uusivuosi Barnens Nyår: valotikkuja, kasvomaalausta ja kuplivaa juotavaa. Maksuton, lapset aikuisen seurassa. Järjestäjä ei ammu raketteja.',[('https://tapahtumat.visitparainen.fi/sv-FI/page/6964ebdb2131e429755d8cd1', 'Folkhälsan i Nagu')]),
(D,'Helsinki','Tavastia','ovet klo 20, Erika Vikman klo 21.30 (Urho Kekkosen katu 4–6). Ovelta 45 €. Ikäraja 18.',[('https://tavastiaklubi.fi/events/120581', 'Tavastia')]),
(D,'Helsinki','On the Rocks','ovet klo 21, Kormus klo 21.30 ja Shiraz Lane klo 22.45 (Mikonkatu 15). Ennakkoon 25 €, ovelta 28 €. Ikäraja 18.',[('https://www.rocks.fi/tapahtumat/new-years-eve-with-shiraz-lane-special-guest-kormus/', 'On the Rocks')]),
(D,'Helsinki','Storyville','klo 21 The Great Gatsby Celebration: Hymy Orkesteri sekä Vallu Lukka &amp; Groove President (Museokatu 8). Ikäraja 18.',[('https://www.tiketti.fi/the-great-gatsby-celebration-hymy-orkesteri-ja-vallu-lukka-lippuja/120864', 'Tiketti')]),
(D,'Kuopio','Piazza, Tahko','klo 22–04 uudenvuoden bileet, esiintyjänä Cledos (Tahkonrinteenkatu 9). Loppuunmyyty.',[('https://events.liveto.io/events/cledos-3112', 'Piazza Tahko')]),
(D,'Lahti','Torvi ja Tirra','klo 19.30–03 Uuden vuoden Täpinät kahdessa kerroksessa (Loviisankatu 8): Pietarin Spektaakkeli, Amuri, Hellänelli, Anis Kiitu ja Miika Leivo &amp; Band. Ennakkoon 14 €, ovelta 17 €. Ikäraja 18.',[('https://ravintolatorvi.fi/tapahtumat/uuden-vuoden-tapinat-2026/', 'Ravintola Torvi')]),
(D,'Pieksämäki','Blancco Night Club','Juno klo 23.55 (Keskuskatu 16). Ikäraja 18.',[('https://www.lippu.fi/event/juno-blancco-night-club-k-18-blancco-night-club-21962700/', 'Lippu.fi')]),
(D,'Pori','Kehräämö','ovet klo 19, esiintyjänä EVE (Pohjoisranta 11). Ennakkoon 43,50 €, ovelta 45 €. Ikäraja 18.',[('https://www.tiketti.fi/eve-uudenvuoden-etkot-kehraamo-pori-lippuja/120028', 'Tiketti')]),
(D,'Porvoo','Runo Hotel','illallinen ja livemusiikkia, kattaukset klo 18 ja 20.30, 55 €. Baarissa dj koko illan.',[('https://www.runohotel.com/tapahtumat', 'Runo Hotel')]),
(D,'Rautalampi','Ravintola Nuapuri','Bilerumpali klo 24 (Rautalammintie 4). Liput 10–15 €.',[('https://www.rautalampi.fi/tapahtumat/bilerumpali/', 'Rautalammin kunta')]),
(D,'Tampere','Paja Bar','klo 21 trubaduuri Mika Peltonen. Vapaa pääsy.',[('https://www.raflaamo.fi/fi/tapahtuma/12/paja-bar-livemusaa-viikonloppuisin', 'Paja Bar')]),
(D,'Vantaa','Shamrock, Tikkurila','klo 21–04, Nättinassut klo 22 ja sen jälkeen Millenium Disco (Peltolantie 2). Liput alkaen 16,50 €.',[('https://app.cluby.com/shamrock-tikkurila/events/uuden-vuoden-bileet/89zvp6w', 'Shamrock')]),
(D,'Vantaa','Tulisuudelma, Tikkurila','Pasi &amp; Anssi, liput alkaen 14 €. Tarkista kellonaika tanssipaikalta.',[('https://tulisuudelma.fi/tapahtumat', 'Tulisuudelma')]),
(C,'Helsinki','Savoy-teatteri','klo 19 Savoyn uusivuosi, esiintyjänä Vilma Jää (Kasarmikatu 46–48).',[('https://myhelsinki.fi/fi/events/savoyn-uusi-vuosi-vilma-jaa-lipunmyynti-alkaa-viikolla-42-lippu-fi', 'MyHelsinki')]),
(K,'Parainen','kellotapuli kirkon vieressä','klo 18.15 uudenvuodenhartaus ulkona. Kirkkoesplanadi on suljettu autoilta klo 18–19.',[('https://parainen.oncloudos.com/vhp/202676704.PDF', 'Paraisten kaupunki')]),
# New Year's Day, read on the organisers' own pages 31.12.2026
(D,'Jyväskylä','Keljon Tapiola','<strong>pe 1.1.</strong> klo 13–16.30 uudenvuodenpäivän päivätanssit, Pepe Niilahti (Keljonkankaantie 10). 15 €, sisältää pullakahvit.',[('https://kalenteri.jyvaskyla.fi/tapahtuma/49d22794-808e-4cb6-8a53-f5b7945b6ed0', 'Jyväskylän tapahtumakalenteri')]),
(D,'Kauhava','Härmän Kylpylä','<strong>pe 1.1.</strong> klo 20.30–00.30 Petri Forsman &amp; Kari Kynnysmaa, 12 €. Ikäraja 18.',[('https://harmankylpyla.seat4.me/tapahtuma/harman-kylpyla/petri-forsman-kari-kynnysmaa-2027', 'Härmän Kylpylän lipunmyynti')]),
(D,'Lahti','Ahtialan seurantalo','<strong>pe 1.1.</strong> klo 13–16 päivätanssit, Timo Lahtimo &amp; Väriloisto (Ahtialantie 137). 12 €, vain käteinen.',[('https://www.ahtialannuorisoseura.fi/tapahtumat/', 'Ahtialan nuorisoseura')]),
(D,'Lapinlahti','Alapitkän nuorisoseurantalo','<strong>pe 1.1.</strong> klo 15–19 Henri Jokinen &amp; Desirée (Räsäläntie 3), 20 €, 15–20-vuotiaat 15 €.',[('https://lapinlahti.net/lapinlahti/tapahtumia.php', 'Lapinlahti.net, tapahtumat')]),
(C,'Helsinki','Musiikkitalo','<strong>pe 1.1.</strong> klo 16–18 Uruilla uuteen vuoteen: urkuri Thomas Ospital, 12,50–59 €.',[('https://musiikkitalo.fi/konsertit-ja-tapahtumat/uruilla-uuteen-vuoteen-thomas-ospital-1-1-2027', 'Musiikkitalo')]),
(C,'Kolari','Pyhän Laurin kappeli, Äkäslompolo','<strong>pe 1.1.</strong> klo 20–21.15 Matalataajuuksia: Miikka Kallio ja Jakke Saarinen. Lisäkonserttikin on loppuunmyyty, eikä ovelta myydä lippuja.',[('https://biletti.fi/e/matalataajuuksia-miikka-kallio-jakke-saarinen-lisakonsertti-akaslompolo', 'Biletti')]),
(P,'Nokia','Nokian jäähalli','<strong>pe 1.1.</strong> klo 13–14.45 yleisöluistelu hallissa 1 ja klo 15–17 mailavuoro.',[('https://nokianjaahalli.fi/yleisoluistelut/', 'Nokian Jäähalli')]),
(P,'Raisio','Kerttulan liikuntahalli','<strong>pe 1.1.</strong> klo 13–15.30 uudenvuodenpäivän kävely Pähkinämäkeen. Yhteislähtö klo 13 hallin edestä (Kisakatu 4), majalla pientä tarjoilua.',[('https://www.suomenlatu.fi/tapahtumat/uudenvuodenkavely/', 'Suomen Latu, Raision Rinkka')]),
(P,'Turku','arkkipiispantalo','<strong>pe 1.1.</strong> klo 14–16 arkkipiispan uudenvuodenpäivän vastaanotto: musiikkia, kahvit ja tutustumista taloon (Piispankatu 9). Avoin kaikille.',[('https://www.arkkipiispa.fi/tapahtumat/arkkipiispan-uudenvuodenpaivan-vastaanotto/', 'Turun arkkipiispa')]),
]

TITLE = 'Uudenvuoden tanssit, konsertit ja lasten juhlat paikkakunnittain 2026–2027'
ANCHOR = 'uudenvuoden-tapahtumat'
SHOWN_FROM = '2026-12-24T00:30:00+02:00'
GROUPS = (
    (P, 'Lasten uusivuosi ja koko perheen tapahtumat 31.12.2026'),
    (D, 'Uudenvuoden tanssit ja bileet 31.12.2026'),
    (C, 'Uudenvuoden konsertit'),
    (K, 'Uudenvuodenaaton hartauksia ja kirkkoja'),
)


def section():
    towns = len({row[1] for row in ROWS})
    return (f'<p>Tähän on koottu {len(ROWS)} yleisölle avointa uudenvuoden tapahtumaa {towns} paikkakunnalta: lasten '
            'juhlia, tansseja, konsertteja ja hartauksia. Tapahtumat ovat torstaina 31.12.2026, ellei kohdassa ole '
            'muuta päivää. Tiedot on tarkistettu järjestäjien, kuntien, tapahtumapaikkojen ja esiintyjien sivuilta '
            '23.–31.12.2026. Lista ei ole täydellinen, ja liput voivat loppua, joten tarkista tilanne järjestäjältä ennen '
            'lähtöä. Ilotulitusten ajat ovat yllä olevassa taulukossa.</p>' + boxing_day.town_lists(ROWS, GROUPS))


# 1.1.: the fireworks are over, but the page is read all day. The same rows, one day only, first on the page.
DAY_TITLE = 'Uudenvuodenpäivän tapahtumat pe 1.1.2027 paikkakunnittain'
DAY_ANCHOR = 'uudenvuodenpaiva'
DAY_FROM, DAY_UNTIL = '2026-12-31T13:00:00+02:00', '2027-01-02T00:00:00+02:00'
DAY_GROUPS = ((C, 'Konsertit uudenvuodenpäivänä'), (D, 'Tanssit ja bileet uudenvuodenpäivänä'),
              (P, 'Luistelua, ulkoilua ja muuta ohjelmaa'))


def day_rows():
    return [(group, town, venue, text.replace('<strong>pe 1.1.</strong> ', ''), sources)
            for group, town, venue, text, sources in ROWS if 'pe 1.1.' in text]


def day_section():
    rows = day_rows()
    return (f'<p>Uudenvuodenpäivänä perjantaina 1.1.2027 on ainakin {len(rows)} yleisölle avointa tapahtumaa '
            f'{len({row[1] for row in rows})} paikkakunnalla. Päivä on yleinen vapaapäivä: useimmat ruokakaupat ovat auki, mutta '
            'moni museo ja kauppakeskus on kiinni. Tiedot on tarkistettu järjestäjien ja tapahtumapaikkojen '
            'sivuilta 23.–31.12.2026. Lista ei ole täydellinen, ja liput voivat loppua.</p>'
            + boxing_day.town_lists(rows, DAY_GROUPS)
            + '<p><a href="/oppaat/joulu-2026/#aukioloajat">Kauppojen aukioloajat uudenvuodenpäivänä</a></p>')
