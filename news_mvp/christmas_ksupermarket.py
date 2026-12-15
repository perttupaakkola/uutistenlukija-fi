"""K-Supermarket Christmas 2026 hours (24.-26.12.) from each store's own
K-Ruoka opening-hours page (section "Tulevat pyhä- ja poikkeusaukiolot"), read
11.-16.12.2026. Only stores that had already entered Christmas Eve hours are listed."""

KSUPERMARKET_CHECKED = '16.12.2026'

KSUPERMARKET_ROWS = (
    ('Nilsiä', 'K-Supermarket Artomarket', '7–16', 'suljettu', '9–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-artomarket/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Pori', 'K-Supermarket Dyyni', '7–18', '9–21', '9–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-dyyni/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Vantaa', 'K-Supermarket Hakunila', '7–18', '9–18', '8–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-hakunila/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Helsinki', 'K-Supermarket Itis', '7–16', 'suljettu', '9–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-itis/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Helsinki', 'K-Supermarket Jakomäki', '7–21', '9–21', '9–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-jakomaki/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Jokela', 'K-Supermarket Jokela', '9–16', '9–22', '9–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-jokela/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Joutsa', 'K-Supermarket Joutsa', '8–16', '10–17', '9–18', 'https://www.k-ruoka.fi/kauppa/k-supermarket-joutsa/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Helsinki', 'K-Supermarket Kaisaniemi', '10–18', 'suljettu', '10–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-kaisaniemi/aukioloajat', 'uudenvuodenaattona 6.30–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Kalajoki', 'K-Supermarket Kalajoki', '8–16', '9–22', '9–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-kalajoki/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Kittilä', 'K-Supermarket Kittilä', '7–18', 'ei tietoa', '8–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-kittila/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Turku', 'K-Supermarket Kivikukkaro', '8–15', 'suljettu', '10–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-kivikukkaro/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Oulu', 'K-Supermarket Knuutilankangas', '6–18', '9–23', '9–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-knuutilankangas/aukioloajat', 'uudenvuodenaattona 6–23, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Vantaa', 'K-Supermarket Martinlaakson Ostari', '8–15', '12–19', '10–18', 'https://www.k-ruoka.fi/kauppa/k-supermarket-martinlaakson-ostari/aukioloajat', 'uudenvuodenaattona 6.30–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Muhos', 'K-Supermarket Mimmi', '7–16', '10–21', '10–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-mimmi/aukioloajat', 'uudenvuodenaattona 7–19, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Helsinki', 'K-Supermarket Munkki', '6.30–18', '6.30–18', '9–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-munkki/aukioloajat', 'uudenvuodenaattona 6.30–23, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Oulainen', 'K-Supermarket Oulainen', '8–15', '10–20', '10–18', 'https://www.k-ruoka.fi/kauppa/k-supermarket-oulainen/aukioloajat', 'uudenvuodenaattona 7–20, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Rovaniemi', 'K-Supermarket Ounasvaara', '8–18', '12–19', '8–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-ounasvaara/aukioloajat', 'uudenvuodenaattona 6.30–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Järvenpää', 'K-Supermarket Pajala', '7–16', '9–23', '9–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-pajala/aukioloajat', 'uudenvuodenaattona 7–23, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Pälkäne', 'K-Supermarket Pälkäne', '8–14', '10–19', '10–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-palkane/aukioloajat', 'uudenvuodenaattona 7–19, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Järvenpää', 'K-Supermarket Peltola', '9–15', 'suljettu', '9–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-peltola/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Pudasjärvi', 'K-Supermarket Pudasjärvi', '8–18', '10–21', '10–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-pudasjarvi/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Joensuu', 'K-Supermarket Rantakylä', '7–22', '10–16', '10–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-rantakyla/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Parainen', 'K-Supermarket Reimari', '8–18', '8–18', '8–18', 'https://www.k-ruoka.fi/kauppa/k-supermarket-reimari/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Haukipudas', 'K-Supermarket Revontori', '7–18', '9–21', '9–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-revontori/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Oulu', 'K-Supermarket Ritaharju', '8–15', '10–22', '10–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-ritaharju/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Mikkeli', 'K-Supermarket Rokkala', '8–15', '10–17', '10–20', 'https://www.k-ruoka.fi/kauppa/k-supermarket-rokkala/aukioloajat', 'uudenvuodenaattona 7–19, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Suonenjoki', 'K-Supermarket Suonenjoki', '7–16', '10–18', '7–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-suonenjoki/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Suolahti', 'K-Supermarket Suosikki', '6.30–18', '9–22', '9–22', 'https://www.k-ruoka.fi/kauppa/k-supermarket-suosikki/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Espoo', 'K-Supermarket Suuris', '8–16', '12–20', '10–20', 'https://www.k-ruoka.fi/kauppa/k-supermarket-suuris/aukioloajat', 'uudenvuodenaattona 8–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Oulu', 'K-Supermarket Toppila', '8–18', '10–18', '10–23', 'https://www.k-ruoka.fi/kauppa/k-supermarket-toppila/aukioloajat', 'tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Sastamala', 'K-Supermarket Torikeskus', '7–15', 'suljettu', '10–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-torikeskus/aukioloajat', 'uudenvuodenaattona 7–19, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Iisalmi', 'K-Supermarket Torikulma', '8–15', 'suljettu', '10–20', 'https://www.k-ruoka.fi/kauppa/k-supermarket-torikulma/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Helsinki', 'K-Supermarket Torpparinmäki', '7–17', '10–20', '10–20', 'https://www.k-ruoka.fi/kauppa/k-supermarket-torpparinmaki/aukioloajat', 'uudenvuodenaattona 7–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Vaasa', 'K-Supermarket Wasa', '7–18', '9–21', '9–21', 'https://www.k-ruoka.fi/kauppa/k-supermarket-wasa/aukioloajat', 'uudenvuodenaattona 7–22, tarkistettu kaupan omalta sivulta 16.12.2026'),
    ('Ylitornio', 'K-Supermarket Ylitornio', '8–16', '10–19', '10–19', 'https://www.k-ruoka.fi/kauppa/k-supermarket-ylitornio/aukioloajat', 'uudenvuodenaattona 8–21, tarkistettu kaupan omalta sivulta 16.12.2026'),
)
