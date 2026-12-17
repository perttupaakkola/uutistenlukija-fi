"""Finnish 2027 tax card reference guide and CSV projected from verified official rates."""
import csv
import html
import io
from decimal import Decimal, ROUND_HALF_UP

from . import kunnallisvero

UPDATED = '2026-12-17'
CSV_NAME = 'verokortti-2027.csv'

VERO_CARD_SOURCE = 'https://www.vero.fi/henkiloasiakkaat/verokortti-ja-veroilmoitus/verokortti/verokortti-vuodenvaihteessa/'
VERO_BASIS_SOURCE = 'https://www.vero.fi/henkiloasiakkaat/verokortti-ja-veroilmoitus/verokortti/veroprosentti-ja-tuloraja/veroperusteet/'
VERO_SCALE_2027_SOURCE = 'https://www.vero.fi/henkiloasiakkaat/verokortti-ja-veroilmoitus/tulot/ansiotulot/#tuloveroasteikko'
FINLEX_SCALE_2026_SOURCE = 'https://www.finlex.fi/fi/lainsaadanto/2025/1140'
VERO_SOCIAL_SOURCE = 'https://www.vero.fi/yritykset-ja-yhteisot/verot-ja-maksut/yritys_tyonantajana/sosiaalivakuutusmaksut/'
STM_UNEMPLOYMENT_SOURCE = 'https://valtioneuvosto.fi/-/1271139/tyottomyysvakuutusmaksut-laskevat-vuonna-2027'
STM_PENSION_SOURCE = 'https://valtioneuvosto.fi/-/1271139/tyoelakevakuutusmaksut-pysyvat-samoina-vuonna-2027'
VERO_COMMUTE_SOURCE = 'https://www.vero.fi/henkiloasiakkaat/vahennykset/matkakulut/asunnon-ja-tyopaikan-valiset-matkat/'
VERO_HOUSEHOLD_SOURCE = 'https://www.vero.fi/henkiloasiakkaat/vahennykset/kotitalousvahennys/'
VERO_ALLOWANCE_2027_SOURCE = 'https://www.vero.fi/syventavat-vero-ohjeet/paatokset/47405/verohallinnon-paatos-verovapaista-matkakustannusten-korvauksista-vuonna-2027/'

# Progressive state earned-income tax brackets: (lower_eur, upper_eur_or_None, base_tax_eur, marginal_pct)
BRACKETS_2026 = (
    (Decimal('0'), Decimal('22000'), Decimal('0.00'), Decimal('12.64')),
    (Decimal('22000'), Decimal('32600'), Decimal('2780.80'), Decimal('19.00')),
    (Decimal('32600'), Decimal('40100'), Decimal('4794.80'), Decimal('30.25')),
    (Decimal('40100'), Decimal('52100'), Decimal('7063.55'), Decimal('33.25')),
    (Decimal('52100'), None, Decimal('11053.55'), Decimal('37.50')),
)
BRACKETS_2027 = (
    (Decimal('0'), Decimal('22700'), Decimal('0.00'), Decimal('12.64')),
    (Decimal('22700'), Decimal('33600'), Decimal('2869.28'), Decimal('19.00')),
    (Decimal('33600'), Decimal('41400'), Decimal('4940.28'), Decimal('30.25')),
    (Decimal('41400'), Decimal('53800'), Decimal('7299.78'), Decimal('33.25')),
    (Decimal('53800'), None, Decimal('11422.78'), Decimal('37.50')),
)

PAYROLL_RATES = {
    2026: {
        'tyel': Decimal('7.30'),
        'unemployment': Decimal('0.89'),
        'unemployment_part_owner': Decimal('0.39'),
        'daily_allowance': Decimal('0.88'),
        'daily_allowance_threshold': Decimal('17255'),
        'health_care_wage': Decimal('1.10'),
        'health_care_pension': Decimal('1.49'),
    },
    2027: {
        'tyel': Decimal('7.30'),
        'unemployment': Decimal('0.74'),
        'unemployment_part_owner': Decimal('0.35'),
        'daily_allowance': Decimal('0.82'),
        'daily_allowance_threshold': Decimal('17870'),
        'health_care_wage': Decimal('1.11'),
        'health_care_pension': Decimal('1.50'),
    },
}

COMMUTE = {
    2026: {
        'deductible': Decimal('800'),
        'max_deduction': Decimal('7000'),
        'max_expense': Decimal('7800'),
        'unemployment_month': Decimal('75'),
        'min_deductible': Decimal('150'),
    },
    2027: {
        'deductible': Decimal('900'),
        'max_deduction': Decimal('7800'),
        'max_expense': Decimal('8700'),
        'unemployment_month': Decimal('80'),
        'min_deductible': Decimal('160'),
    },
}

INCOME_LEVELS = (
    Decimal('20000'), Decimal('25000'), Decimal('35000'),
    Decimal('45000'), Decimal('60000'), Decimal('80000'),
)
MUNICIPAL_BENCHMARK_INCOME = Decimal('40000')
MAJOR_CITIES = ('Helsinki', 'Espoo', 'Tampere', 'Vantaa', 'Oulu', 'Turku')

_CENT = Decimal('0.01')
_HUNDRED = Decimal('100')


def _round2(value):
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _int_fi(value):
    return format(int(value), ',').replace(',', ' ')


def _dec_fi(value, places=2):
    rounded = value.quantize(Decimal('10') ** -places, rounding=ROUND_HALF_UP)
    sign = '−' if rounded < 0 else ''
    whole, _, frac = f'{abs(rounded):.{places}f}'.partition('.')
    return f'{sign}{int(whole):,}'.replace(',', ' ') + (',' + frac if places else '')


def _signed_fi(value, places=2):
    rounded = value.quantize(Decimal('10') ** -places, rounding=ROUND_HALF_UP)
    if rounded > 0:
        return '+' + _dec_fi(rounded, places)
    if rounded < 0:
        return _dec_fi(rounded, places)
    return _dec_fi(Decimal('0'), places)


def _csv_num(value, places=2):
    rounded = value.quantize(Decimal('10') ** -places, rounding=ROUND_HALF_UP)
    return f'{rounded:.{places}f}'.replace('.', ',')


def _csv_signed(value, places=2):
    rounded = value.quantize(Decimal('10') ** -places, rounding=ROUND_HALF_UP)
    prefix = '+' if rounded > 0 else ''
    return prefix + f'{rounded:.{places}f}'.replace('.', ',')


def state_tax(income, brackets):
    """Compute progressive Finnish state income tax from an official bracket table."""
    amount = Decimal(income)
    if amount < 0:
        raise ValueError('Income must be non-negative')
    for lower, upper, base_tax, marginal_pct in brackets:
        if upper is None or amount <= upper:
            return _round2(base_tax + (amount - lower) * marginal_pct / _HUNDRED)
    raise ValueError('Unreachable tax bracket')


def payroll_fee_rate(income, year):
    """Combined employee TyEL + unemployment + daily allowance fee percentage."""
    amount = Decimal(income)
    rates = PAYROLL_RATES[year]
    daily = rates['daily_allowance'] if amount >= rates['daily_allowance_threshold'] else Decimal('0.00')
    return rates['tyel'] + rates['unemployment'] + daily


def payroll_fees(income, year):
    """Annual euro sum of employee TyEL, unemployment, and daily allowance fees."""
    amount = Decimal(income)
    if amount < 0:
        raise ValueError('Income must be non-negative')
    return _round2(amount * payroll_fee_rate(amount, year) / _HUNDRED)


def commute_deduction(expense, year):
    """Net deductible commuting expense after deductible and ceiling."""
    amount = Decimal(expense)
    rules = COMMUTE[year]
    if amount <= rules['deductible']:
        return Decimal('0')
    return min(amount - rules['deductible'], rules['max_deduction'])


def bracket_indexation():
    """Exact 2026 vs 2027 threshold comparison for every state tax bracket."""
    rows = []
    for index, (b26, b27) in enumerate(zip(BRACKETS_2026, BRACKETS_2027), 1):
        lo26, hi26, base26, rate26 = b26
        lo27, hi27, base27, rate27 = b27
        if rate26 != rate27:
            raise ValueError('Unexpected marginal rate mismatch')
        diff_eur = lo27 - lo26
        diff_pct = _round2(diff_eur / lo26 * _HUNDRED) if lo26 > 0 else Decimal('0.00')
        rows.append({
            'step': index,
            'lower_2026': lo26,
            'upper_2026': hi26,
            'base_2026': base26,
            'lower_2027': lo27,
            'upper_2027': hi27,
            'base_2027': base27,
            'rate': rate27,
            'threshold_diff': diff_eur,
            'threshold_pct': diff_pct,
        })
    return tuple(rows)


def income_impacts(levels=INCOME_LEVELS):
    """Compare 2026 vs 2027 state bracket tax and wage-based payroll fees."""
    rows = []
    for raw in levels:
        income = Decimal(raw)
        s26 = state_tax(income, BRACKETS_2026)
        s27 = state_tax(income, BRACKETS_2027)
        s_diff = s27 - s26
        r26 = payroll_fee_rate(income, 2026)
        r27 = payroll_fee_rate(income, 2027)
        f26 = payroll_fees(income, 2026)
        f27 = payroll_fees(income, 2027)
        f_diff = f27 - f26
        annual = s_diff + f_diff
        monthly = _round2(annual / Decimal('12'))
        rows.append({
            'income': income,
            'state_2026': s26,
            'state_2027': s27,
            'state_diff': s_diff,
            'fees_rate_2026': r26,
            'fees_rate_2027': r27,
            'fees_2026': f26,
            'fees_2027': f27,
            'fees_diff': f_diff,
            'combined_annual': annual,
            'combined_monthly': monthly,
        })
    return tuple(rows)


def municipal_comparison(income=MUNICIPAL_BENCHMARK_INCOME):
    """Project municipal tax impact on a benchmark taxable income from data/kuntavero_2027.json."""
    rows = kunnallisvero.load_data()
    mainland = [row for row in rows if row['maakuntanumero'] != 21]
    raising = sorted((row for row in rows if row['v2027'] > row['v2026']),
                     key=lambda r: (-(r['v2027'] - r['v2026']), kunnallisvero._name_key(r)))
    lowering_count = sum(row['v2027'] < row['v2026'] for row in rows)
    lowest = min(mainland, key=lambda r: (r['v2027'], kunnallisvero._name_key(r)))
    highest = max(mainland, key=lambda r: (r['v2027'], kunnallisvero._name_key(r)))
    largest_raise = raising[0]
    by_name = {row['kunta']: row for row in rows}
    selected_names = list(dict.fromkeys((lowest['kunta'], *MAJOR_CITIES, largest_raise['kunta'], highest['kunta'])))
    selected = sorted((by_name[name] for name in selected_names),
                      key=lambda r: (r['v2027'], kunnallisvero._name_key(r)))
    lowest_tax = _round2(income * lowest['v2027'] / _HUNDRED)
    highest_tax = _round2(income * highest['v2027'] / _HUNDRED)
    entries = []
    for row in selected:
        t26 = _round2(income * row['v2026'] / _HUNDRED)
        t27 = _round2(income * row['v2027'] / _HUNDRED)
        role = ''
        if row['kunta'] == lowest['kunta']:
            role = 'Manner-Suomen matalin'
        elif row['kunta'] == highest['kunta']:
            role = 'Manner-Suomen korkein'
        elif row['kunta'] == largest_raise['kunta']:
            role = 'Suurin korotus 2027'
        entries.append({
            'kunta': row['kunta'],
            'v2026': row['v2026'],
            'v2027': row['v2027'],
            'rate_diff': row['v2027'] - row['v2026'],
            'tax_2026': t26,
            'tax_2027': t27,
            'tax_diff': t27 - t26,
            'vs_lowest': t27 - lowest_tax,
            'role': role,
        })
    return {
        'income': income,
        'total_municipalities': len(rows),
        'raising_count': len(raising),
        'lowering_count': lowering_count,
        'lowest': lowest,
        'highest': highest,
        'largest_raise': largest_raise,
        'spread_pct': highest['v2027'] - lowest['v2027'],
        'spread_annual': highest_tax - lowest_tax,
        'spread_monthly': _round2((highest_tax - lowest_tax) / Decimal('12')),
        'entries': tuple(entries),
    }


def _table(caption, headers, rows):
    head = ''.join(f'<th scope="col">{html.escape(title)}</th>' for title in headers)
    body = ''.join(
        '<tr><th scope="row">' + html.escape(row[0]) + '</th>' +
        ''.join(f'<td>{html.escape(cell)}</td>' for cell in row[1:]) + '</tr>'
        for row in rows
    )
    return (f'<div class="guide-summary-table"><table><caption>{html.escape(caption)}</caption>'
            f'<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def csv_data(brackets=None, impacts=None, municipal=None):
    """Semicolon-delimited UTF-8 CSV with 2026 vs 2027 brackets, payroll fees, deductions, and calculations."""
    brackets = brackets if brackets is not None else bracket_indexation()
    impacts = impacts if impacts is not None else income_impacts()
    municipal = municipal if municipal is not None else municipal_comparison()
    r26, r27 = PAYROLL_RATES[2026], PAYROLL_RATES[2027]
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('ryhma', 'kohde', 'arvo_2026', 'arvo_2027', 'muutos', 'yksikko', 'huomio'))

    for row in brackets:
        pct_note = f' (+{_dec_fi(row["threshold_pct"])} %)' if row['threshold_diff'] > 0 else ''
        writer.writerow((
            'tuloveroasteikko',
            f'Porras {row["step"]} ({_dec_fi(row["rate"])} %) alaraja',
            _csv_num(row['lower_2026'], 0),
            _csv_num(row['lower_2027'], 0),
            _csv_signed(row['threshold_diff'], 0),
            'EUR',
            f'Vero alarajalla 2026: {_dec_fi(row["base_2026"])} EUR; 2027: {_dec_fi(row["base_2027"])} EUR{pct_note}',
        ))

    sum26 = r26['tyel'] + r26['unemployment'] + r26['daily_allowance']
    sum27 = r27['tyel'] + r27['unemployment'] + r27['daily_allowance']
    mini26 = r26['health_care_wage'] + r26['daily_allowance']
    mini27 = r27['health_care_wage'] + r27['daily_allowance']
    fee_rows = (
        ('TyEL (työntekijä)', r26['tyel'], r27['tyel'], '%', 'Peritään palkasta; sama kaikille ikäryhmille'),
        ('Työttömyysvakuutusmaksu (palkansaaja)', r26['unemployment'], r27['unemployment'], '%', 'Peritään palkasta (18-64-v.)'),
        ('Työttömyysvakuutusmaksu (osaomistaja)', r26['unemployment_part_owner'], r27['unemployment_part_owner'], '%', 'Peritään palkasta'),
        ('Päivärahamaksu (tulot vähintään tulorajan)', r26['daily_allowance'], r27['daily_allowance'], '%', 'Sisältyy verokorttiin; alle tulorajan 0,00 %'),
        ('Päivärahamaksun vuosituloraja', r26['daily_allowance_threshold'], r27['daily_allowance_threshold'], 'EUR', 'Alle rajan päivärahamaksu on 0,00 %'),
        ('Palkkasidonnaiset maksut yhteensä (TyEL+tv+pr)', sum26, sum27, '%', 'Vähintään päivärahamaksun tulorajan palkoilla'),
        ('Sairaanhoitomaksu (palkka- ja yrittäjätulo)', r26['health_care_wage'], r27['health_care_wage'], '%', 'Sisältyy verokorttiin'),
        ('Sairaanhoitomaksu (eläke- ja etuustulo)', r26['health_care_pension'], r27['health_care_pension'], '%', 'Sisältyy ennakonpidätykseen'),
        ('Sairausvakuutusmaksu yhteensä (minipidätys >= raja)', mini26, mini27, '%', 'Sairaanhoito- + päivärahamaksu'),
    )
    for label, v26, v27, unit, note in fee_rows:
        places = 0 if unit == 'EUR' else 2
        writer.writerow(('palkansaajan_maksut', label, _csv_num(v26, places),
                         _csv_num(v27, places), _csv_signed(v27 - v26, places), unit, note))

    c26, c27 = COMMUTE[2026], COMMUTE[2027]
    deduction_rows = (
        ('Matkakuluvähennyksen omavastuu', c26['deductible'], c27['deductible'], 0, 'EUR', 'Asunnon ja työpaikan väliset matkat'),
        ('Matkakuluvähennyksen enimmäismäärä', c26['max_deduction'], c27['max_deduction'], 0, 'EUR', 'Omavastuun jälkeen'),
        ('Matkakulujen enimmäisvähennyksen kuluraja', c26['max_expense'], c27['max_expense'], 0, 'EUR', 'Omavastuu + enimmäisvähennys'),
        ('Työttömyyskuukauden omavastuuvähennys', c26['unemployment_month'], c27['unemployment_month'], 0, 'EUR', 'Vähimmäisomavastuu 150 -> 160 EUR'),
        ('Kotitalousvähennyksen enimmäismäärä', Decimal('2100'), Decimal('2100'), 0, 'EUR', 'Henkilöltä vuosina 2026 ja 2027'),
        ('Kotitalousvähennyksen omavastuu', Decimal('150'), Decimal('150'), 0, 'EUR', 'Henkilöltä vuosina 2026 ja 2027'),
        ('Verovapaa kilometrikorvaus (työmatka, auto)', Decimal('0.55'), Decimal('0.58'), 2, 'EUR/km', 'Työnantajan maksama työmatkakorvaus'),
        ('Verovapaa kotimaan kokopäiväraha (>10 h)', Decimal('54'), Decimal('55'), 0, 'EUR', 'Työnantajan maksama työmatkakorvaus'),
    )
    for label, v26, v27, places, unit, note in deduction_rows:
        writer.writerow(('vahennykset', label, _csv_num(v26, places),
                         _csv_num(v27, places), _csv_signed(v27 - v26, places), unit, note))

    for row in impacts:
        inc_label = f'{_int_fi(row["income"])} EUR'
        writer.writerow(('tulotasovaikutus', f'{inc_label}: valtion tuloveroasteikko',
                         _csv_num(row['state_2026']), _csv_num(row['state_2027']),
                         _csv_signed(row['state_diff']), 'EUR/v', 'Sama verotettava ansiotulo'))
        writer.writerow(('tulotasovaikutus', f'{inc_label}: palkkasidonnaiset maksut (TyEL+tv+pr)',
                         _csv_num(row['fees_2026']), _csv_num(row['fees_2027']),
                         _csv_signed(row['fees_diff']), 'EUR/v',
                         f'{_dec_fi(row["fees_rate_2026"])} % -> {_dec_fi(row["fees_rate_2027"])} %'))
        writer.writerow(('tulotasovaikutus', f'{inc_label}: yhdistetty muutos (vuosi)',
                         _csv_num(row['state_2026'] + row['fees_2026']),
                         _csv_num(row['state_2027'] + row['fees_2027']),
                         _csv_signed(row['combined_annual']), 'EUR/v',
                         f'Kuukausitasolla {_signed_fi(row["combined_monthly"])} EUR/kk'))

    for row in municipal['entries']:
        note = f'Kunnallisvero {kunnallisvero._fi(row["v2026"])} % -> {kunnallisvero._fi(row["v2027"])} %'
        if row['role']:
            note += f' ({row["role"]})'
        writer.writerow(('kunnallisvero_40000', row['kunta'],
                         _csv_num(row['tax_2026']), _csv_num(row['tax_2027']),
                         _csv_signed(row['tax_diff']), 'EUR/v', note))

    return output.getvalue()


def guide(path, origin):
    brackets = bracket_indexation()
    impacts = income_impacts()
    municipal = municipal_comparison()
    r26, r27 = PAYROLL_RATES[2026], PAYROLL_RATES[2027]
    sum26 = r26['tyel'] + r26['unemployment'] + r26['daily_allowance']
    sum27 = r27['tyel'] + r27['unemployment'] + r27['daily_allowance']
    sum_diff = sum27 - sum26
    mini26 = r26['health_care_wage'] + r26['daily_allowance']
    mini27 = r27['health_care_wage'] + r27['daily_allowance']
    by_income = {row['income']: row for row in impacts}
    imp35 = by_income[Decimal('35000')]
    imp45 = by_income[Decimal('45000')]
    imp60 = by_income[Decimal('60000')]
    imp80 = by_income[Decimal('80000')]

    title = 'Verokortti 2027: veroprosentti, tuloraja, asteikko ja palkansaajan maksut'
    description = (
        f'Verokortti 2027 tulee voimaan 1.1.2027 koko 12 kuukauden tulorajalla (OmaVerossa 24.11.–8.12.2026). '
        f'Valtion tuloveroasteikko, työttömyysvakuutusmaksu {_dec_fi(r27["unemployment"])} %, '
        f'päivärahamaksu {_dec_fi(r27["daily_allowance"])} %, TyEL {_dec_fi(r27["tyel"])} % '
        f'ja euromääräinen laskelma 2026 vs 2027.'
    )
    answer = (
        f'Vuoden 2027 verokortti tulee voimaan 1.1.2027 koko 12 kuukauden (tammi–joulukuu) tulorajalla, '
        f'johon sisältyy myös mahdollinen lomaraha. Verokortti saapuu OmaVeroon 24.11.–8.12.2026 ja '
        f'paperipostina joulukuun 2026 puolivälissä. Vuonna 2027 valtion tuloveroasteikon tulorajat '
        f'nousevat 700–1 700 euroa, palkansaajan työttömyysvakuutusmaksu laskee {_dec_fi(r26["unemployment"])} % '
        f'→ {_dec_fi(r27["unemployment"])} % ja päivärahamaksu {_dec_fi(r26["daily_allowance"])} % → '
        f'{_dec_fi(r27["daily_allowance"])} % (tuloraja {_int_fi(r27["daily_allowance_threshold"])} €), '
        f'kun TyEL pysyy {_dec_fi(r27["tyel"])} %:ssa. Pelkästään valtion veroasteikon ja palkan sivumaksujen '
        f'muutokset keventävät maksuja 35 000 € tulolla {_dec_fi(abs(imp35["combined_annual"]))} €/v '
        f'({_dec_fi(abs(imp35["combined_monthly"]))} €/kk) ja 45 000 € tulolla '
        f'{_dec_fi(abs(imp45["combined_annual"]))} €/v ({_dec_fi(abs(imp45["combined_monthly"]))} €/kk) '
        f'ennen henkilökohtaisia vähennyksiä ja kunnallisveroa.'
    )

    jump = (
        '<nav class="guide-town-jump" aria-label="Siirry osioon"><ul>'
        '<li><a href="#voimaantulo">Voimaantulo ja tuloraja</a></li>'
        '<li><a href="#asteikko">Tuloveroasteikko 2027 vs 2026</a></li>'
        '<li><a href="#maksut">Palkansaajan maksut</a></li>'
        '<li><a href="#eurolaskelma">Vaikutus euroina</a></li>'
        '<li><a href="#kunnallisvero">Kunnallisveron ero</a></li>'
        '<li><a href="#vahennykset">Matkakulut ja vähennykset</a></li>'
        '<li><a href="#muutosverokortti">Muutosverokortin tarkistuslista</a></li>'
        '<li><a href="#lahteet">Lähteet ja CSV</a></li>'
        '</ul></nav>'
        f'<p><a href="{path}{CSV_NAME}" download>Lataa laskentataulukko (CSV)</a></p>'
    )

    rollout_html = (
        '<div id="voimaantulo"></div>'
        '<ul>'
        '<li><strong>OmaVero:</strong> Vuoden 2027 verokortti tulee sähköisesti OmaVeroon '
        '<strong>24.11.–8.12.2026</strong>. Kun kortti on valmis, Verohallinto ilmoittaa siitä '
        'sähköpostilla, tekstiviestillä tai Suomi.fi-viestien kautta yhteystietojesi mukaan.</li>'
        '<li><strong>Paperiposti:</strong> Jos saat edelleen veroasiat paperipostina (esimerkiksi '
        'et ole tunnistautunut Suomi.fi-tunnistuksella julkishallinnon asiointipalveluihin tai olet '
        'valinnut paperisen veropostin), verokortti tulee postitse <strong>joulukuun 2026 puolivälissä</strong>.</li>'
        '<li><strong>Voimaantulo ja 12 kuukauden tuloraja:</strong> Vuoden 2027 verokortti tulee voimaan '
        '<strong>1.1.2027</strong>. Tuloraja on laskettu koko kalenterivuodelle eli <strong>12 kuukaudelle</strong> '
        '(tammi–joulukuu), ja palkan verokortin tulorajaan sisältyy myös mahdollinen <strong>lomaraha</strong>. '
        'Tammikuussa 2027 maksettava joulukuun 2026 palkka on vuoden 2027 tuloa.</li>'
        '<li><strong>Toimitus työnantajalle ja tammikuun palkanmaksu:</strong> Useimmat suomalaiset '
        'työnantajat hakevat tai saavat voimassa olevan verokortin tiedot suoraan Verohallinnolta; '
        'varmista käytäntö tarvittaessa omalta palkanlaskennaltasi, varsinkin jos aloitat uudella '
        'työnantajalla tai saat sivutuloja. Jos tulon maksaja ei pysty vielä tammikuussa käyttämään '
        'vuoden 2027 verokorttia, se voi käyttää tammikuussa vuoden 2026 päättyessä voimassa ollutta '
        'verokorttia ja kertoo, kumman vuoden korttia käytetään.</li>'
        '<li><strong>Eläkkeet ja etuudet:</strong> Eläkkeen tai etuuden saaja saa verokortin sijaan '
        'ennakkoperinnän päätöksen, ja Verohallinto toimittaa veroprosentin useimmiten suoraan maksajalle, '
        'kuten Kelaan tai eläkelaitokselle. Jos sait ensimmäisen eläkepäätöksen marras–joulukuussa 2026 '
        'eikä vuoden 2027 ennakkoperinnän päätöksellä näy eläkettä, eläketulon verokortti on tilattava itse.</li>'
        '<li><strong>Työttömyyskassojen jäsenmaksut 2027:</strong> Vuodenvaihteessa saapuvissa vuoden 2027 '
        'verokorteissa <strong>ei ole mukana työttömyyskassamaksua</strong>. Työttömyyskassat ilmoittavat '
        'maksun Verohallinnolle, jolloin se tulee valmiiksi vuoden 2027 esitäytetylle veroilmoitukselle. '
        'Pelkästään työttömyyskassan maksun takia ei tarvitse tilata uutta verokorttia, mutta jos tilaat '
        'muutosverokortin muusta syystä, voit ilmoittaa maksun samalla kun päivität muut tulot ja vähennykset.</li>'
        '<li><strong>Loppuvuoden 2026 muutosverokortti:</strong> Vuoden 2026 verokortin voi tilata '
        'OmaVerossa viimeistään <strong>18.12.2026</strong> (arvioi vain joulukuun puolella maksettavat tulot).</li>'
        '</ul>'
        '<p>Verohallinto laskee verokortin viimeksi päättyneen verotuksen tulo- ja vähennystietojen tai '
        'edellisen vuoden aikana tehtyjen verokorttimuutosten perusteella ilman satunnaisia tuloja. '
        'Omat laskentatiedot näkyvät OmaVerossa ennakkoperinnän päätökseltä.</p>'
    )

    bracket_table_rows = []
    for row in brackets:
        span27 = (f'{_int_fi(row["lower_2027"])}–{_int_fi(row["upper_2027"])} €'
                  if row['upper_2027'] is not None else f'{_int_fi(row["lower_2027"])} €–')
        prev26 = (f'{_int_fi(row["lower_2026"])} € (pohjavero {_dec_fi(row["base_2026"])} €)'
                  if row['lower_2026'] > 0 else '0 € (0,00 €)')
        change = (f'+{_int_fi(row["threshold_diff"])} € (+{_dec_fi(row["threshold_pct"])} %)'
                  if row['threshold_diff'] > 0 else '0 € (ennallaan)')
        bracket_table_rows.append((
            span27,
            f'{_dec_fi(row["base_2027"])} €',
            f'{_dec_fi(row["rate"])} %',
            prev26,
            change,
        ))

    scale_html = (
        '<div id="asteikko"></div>'
        '<p>Valtion progressiivisen tuloveroasteikon marginaaliveroprosentit (12,64–37,50 %) pysyvät '
        'vuonna 2027 samoina kuin vuonna 2026, mutta kaikkia neljää porrasrajaa korotetaan '
        'indeksitarkistuksella 3,07–3,26 prosenttia (+700 €, +1 000 €, +1 300 € ja +1 700 €). '
        'Tulorajojen nousu keventää valtion tuloveroa kaikilla yli 22 000 euron verotettavilla ansiotuloilla.</p>' +
        _table(
            'Valtion ansiotulojen tuloveroasteikko 2027 verrattuna vuoteen 2026',
            ('Verotettava ansiotulo 2027', 'Vero alarajalla 2027',
             'Vero alarajan ylittävästä (%)', 'Alaraja ja pohjavero 2026', 'Porrasrajan muutos'),
            bracket_table_rows,
        ) +
        '<p><strong>Muut vuoden 2027 veroperusteet (Verohallinto):</strong> '
        'Yleisradiovero on <strong>2,50 %</strong> ansio- ja pääomatulojen <strong>15 150 €</strong> '
        'ylittävästä osasta, enintään <strong>160 €</strong> (Ahvenanmaan mediamaksu <strong>128 €</strong>, '
        'jos tulot ylittävät 14 000 €). Pääomatulojen veroprosentit säilyvät ennallaan: '
        '<strong>30 %</strong> enintään 30 000 € pääomatuloista ja <strong>34 %</strong> 30 000 € ylittävältä '
        'osalta. Eläketulon lisävero on <strong>5,85 %</strong> yli 60 000 € eläketulosta ja pysyvästi '
        'ulkomailla asuvan rajoitetusti verovelvollisen kunnallisvero <strong>7,6 %</strong>.</p>'
    )

    fee_table_rows = (
        (
            'Työntekijän työeläkevakuutusmaksu (TyEL)',
            f'{_dec_fi(r26["tyel"])} %',
            f'{_dec_fi(r27["tyel"])} %',
            f'{_signed_fi(r27["tyel"] - r26["tyel"])} %-yks.',
            'Peritään palkasta (sama kaikille ikäryhmille)',
        ),
        (
            'Palkansaajan työttömyysvakuutusmaksu (18–64-v.)',
            f'{_dec_fi(r26["unemployment"])} %',
            f'{_dec_fi(r27["unemployment"])} %',
            f'{_signed_fi(r27["unemployment"] - r26["unemployment"])} %-yks.',
            f'Peritään palkasta (osaomistaja {_dec_fi(r27["unemployment_part_owner"])} %, 2026: {_dec_fi(r26["unemployment_part_owner"])} %)',
        ),
        (
            f'Sairausvakuutuksen päivärahamaksu (16–67-v., tulot ≥ {_int_fi(r27["daily_allowance_threshold"])} €)',
            f'{_dec_fi(r26["daily_allowance"])} % (raja {_int_fi(r26["daily_allowance_threshold"])} €)',
            f'{_dec_fi(r27["daily_allowance"])} % (raja {_int_fi(r27["daily_allowance_threshold"])} €)',
            f'{_signed_fi(r27["daily_allowance"] - r26["daily_allowance"])} %-yks.',
            'Sisältyy verokorttiin (alle tulorajan 0,00 %)',
        ),
        (
            f'Palkkasidonnaiset maksut yhteensä (TyEL + työttömyys + päiväraha, ≥ {_int_fi(r27["daily_allowance_threshold"])} €)',
            f'{_dec_fi(sum26)} %',
            f'{_dec_fi(sum27)} %',
            f'{_signed_fi(sum_diff)} %-yks.',
            'Laskentapohjana palkkatulo',
        ),
        (
            'Sairausvakuutuksen sairaanhoitomaksu (palkka- ja yrittäjätulo)',
            f'{_dec_fi(r26["health_care_wage"])} %',
            f'{_dec_fi(r27["health_care_wage"])} %',
            f'{_signed_fi(r27["health_care_wage"] - r26["health_care_wage"])} %-yks.',
            'Sisältyy verokorttiin (kunnallisverotettavasta tulosta)',
        ),
        (
            'Sairausvakuutuksen sairaanhoitomaksu (eläke- ja etuustulo)',
            f'{_dec_fi(r26["health_care_pension"])} %',
            f'{_dec_fi(r27["health_care_pension"])} %',
            f'{_signed_fi(r27["health_care_pension"] - r26["health_care_pension"])} %-yks.',
            'Sisältyy ennakonpidätykseen',
        ),
        (
            'Vakuutetun sairausvakuutusmaksu yhteensä (ns. minipidätys, ≥ tulorajan)',
            f'{_dec_fi(mini26)} %',
            f'{_dec_fi(mini27)} %',
            f'{_signed_fi(mini27 - mini26)} %-yks.',
            f'Sisältyy verokorttiin (alle rajan {_dec_fi(r27["health_care_wage"])} % vs {_dec_fi(r26["health_care_wage"])} %)',
        ),
    )

    fees_html = (
        '<div id="maksut"></div>'
        '<p>Palkansaajan pakolliset maksut kevenevät vuonna 2027. Työnantaja vähentää '
        f'<strong>TyEL-maksun ({_dec_fi(r27["tyel"])} %)</strong> ja '
        f'<strong>työttömyysvakuutusmaksun ({_dec_fi(r27["unemployment"])} %)</strong> suoraan '
        'palkkalaskelmalla verokortin ennakonpidätyksen lisäksi. Vakuutetun sairausvakuutusmaksu '
        '(päivärahamaksu ja sairaanhoitomaksu) puolestaan sisältyy verokortin ennakonpidätysprosenttiin, '
        'joten sitä ei peritä palkasta erikseen.</p>' +
        _table(
            'Palkansaajan pakolliset maksut 2026 ja 2027',
            ('Maksu', '2026', '2027', 'Muutos', 'Perintätapa'),
            fee_table_rows,
        ) +
        f'<p>YEL-yrittäjien korotettu päivärahamaksu laskee vuonna 2027 tasolle <strong>1,01 %</strong> '
        f'(vähintään {_int_fi(r27["daily_allowance_threshold"])} € vuosituloista; alle rajan 0,19 %; '
        'vuonna 2026 vastaavat luvut olivat 1,11 % ja 0,23 %). Työnantajan keskimääräinen TyEL-maksu '
        'pysyy 17,10 %:ssa, työnantajan sairausvakuutusmaksu laskee 1,91 % → 1,87 % ja työnantajan '
        'työttömyysvakuutusmaksun perusosa 0,31 % → 0,26 % (enintään 2 568 000 € palkkasummasta).</p>'
    )

    impact_rows = []
    for row in impacts:
        impact_rows.append((
            f'{_int_fi(row["income"])} €',
            f'{_dec_fi(row["state_2026"])} € → {_dec_fi(row["state_2027"])} €',
            f'{_signed_fi(row["state_diff"])} €',
            f'{_signed_fi(row["fees_diff"])} €',
            f'{_signed_fi(row["combined_annual"])} €/v ({_signed_fi(row["combined_monthly"])} €/kk)',
        ))

    impact_html = (
        '<div id="eurolaskelma"></div>'
        '<p>Alla oleva laskelma on laskettu suoraan Verohallinnon ja Finlexin vahvistetuista 2026 ja 2027 '
        'taulukoista. Se näyttää erikseen (1) valtion tuloveroasteikon indeksitarkistuksen muutoksen '
        'samalla verotettavalla ansiotulolla ja (2) palkkasidonnaisten TyEL-, työttömyysvakuutus- ja '
        f'päivärahamaksujen muutoksen ({_dec_fi(sum26)} % → {_dec_fi(sum27)} %, eli '
        f'{_signed_fi(sum_diff)} prosenttiyksikköä vähintään {_int_fi(r27["daily_allowance_threshold"])} € '
        'vuosipalkoilla).</p>'
        '<p><strong>Laskelman rajaus:</strong> Vertailu kuvaa puhtaasti valtion tuloveroasteikon ja palkan '
        'sivumaksujen muutosta samalla tulotasolla. Se ei sisällä työtulovähennyksen, perusvähennyksen, '
        'sairaanhoitomaksun (+0,01 %-yks., esim. 40 000 € kunnallisverotettavalla tulolla +4,00 €/v), '
        'kunnallisveron eikä kirkollisveron muutoksia.</p>' +
        _table(
            'Valtion tuloveroasteikon ja palkkasidonnaisten maksujen muutos 2026 → 2027',
            ('Vuositulo', 'Valtion asteikko 2026 → 2027', 'Asteikon muutos / v',
             'Palkkamaksut muutos / v', 'Yhdistetty muutos (v / kk)'),
            impact_rows,
        ) +
        f'<p>Alle 22 000 euron verotettavalla tulolla valtion asteikon muutos on 0,00 €, koska alimman '
        f'portaan prosentti (12,64 %) ei muutu, mutta palkkasidonnaiset maksut kevenevät 20 000 € tulolla '
        f'42,00 € vuodessa. Yli 53 800 euron tulolla valtion asteikon muutos tasaantuu tasan '
        f'{_signed_fi(imp60["state_diff"])} €:oon vuodessa ({_int_fi(imp60["income"])} € ja '
        f'{_int_fi(imp80["income"])} € tulotasoilla sama asteikkohyöty), minkä yläpuolella lisäkevennys '
        f'tulee palkkamaksujen {_signed_fi(sum_diff)} prosenttiyksikön laskusta.</p>'
    )

    muni_rows = []
    for row in municipal['entries']:
        label = row['kunta'] + (f' ({row["role"]})' if row['role'] else '')
        muni_rows.append((
            label,
            f'{kunnallisvero._fi(row["v2026"])} %',
            f'{kunnallisvero._fi(row["v2027"])} %',
            f'{_dec_fi(row["tax_2027"])} €',
            f'{_signed_fi(row["tax_diff"])} €',
            f'+{_dec_fi(row["vs_lowest"])} €' if row['vs_lowest'] > 0 else '0,00 € (vertailukohta)',
        ))

    largest_r = municipal['largest_raise']
    largest_tax_diff = _round2(municipal['income'] * (largest_r['v2027'] - largest_r['v2026']) / _HUNDRED)
    municipal_html = (
        '<div id="kunnallisvero"></div>'
        f'<p>Asuinkunnan kunnallisveroprosentti vaikuttaa verokortin prosenttiin usein enemmän kuin '
        f'valtion asteikon vuosimuutos. Vuonna 2027 kaikkiaan {municipal["total_municipalities"]} kunnasta '
        f'<strong>{municipal["raising_count"]} kuntaa nostaa</strong> ja '
        f'<strong>{municipal["lowering_count"]} kuntaa laskee</strong> kunnallisveroa. '
        f'Laskelma on poimittu suoraan Verohallinnon vahvistetusta vuoden 2027 kunta-aineistosta '
        f'<strong>{_int_fi(municipal["income"])} €</strong> verotettavalla ansiotulolla.</p>' +
        _table(
            f'Kunnallisveron eurovaikutus {_int_fi(municipal["income"])} € verotettavalla tulolla (2027)',
            ('Kunta', '2026', '2027', f'Vero 2027 ({_int_fi(municipal["income"])} €)',
             'Muutos 2026 → 2027', f'Ero vs. {municipal["lowest"]["kunta"]}'),
            muni_rows,
        ) +
        f'<p>Manner-Suomen korkeimman ({html.escape(municipal["highest"]["kunta"])} '
        f'{kunnallisvero._fi(municipal["highest"]["v2027"])} %) ja matalimman '
        f'({html.escape(municipal["lowest"]["kunta"])} {kunnallisvero._fi(municipal["lowest"]["v2027"])} %) '
        f'kunnallisveron ero on <strong>{kunnallisvero._fi(municipal["spread_pct"])} prosenttiyksikköä</strong> '
        f'eli <strong>{_dec_fi(municipal["spread_annual"])} € vuodessa</strong> '
        f'({_dec_fi(municipal["spread_monthly"])} €/kk) {_int_fi(municipal["income"])} euron verotettavalla tulolla. '
        f'Vuoden 2027 suurin korotus ({html.escape(largest_r["kunta"])}: '
        f'{kunnallisvero._fi(largest_r["v2026"])} % → {kunnallisvero._fi(largest_r["v2027"])} %, '
        f'+{kunnallisvero._fi(largest_r["v2027"] - largest_r["v2026"])} %-yks.) lisää kunnallisveroa '
        f'{_int_fi(municipal["income"])} € tulolla <strong>+{_dec_fi(largest_tax_diff)} €</strong> vuodessa. '
        f'Kaikkien {municipal["total_municipalities"]} kunnan prosentit löytyvät oppaasta '
        f'<a href="/oppaat/kunnallisvero-2027/">Kunnallisvero 2027</a>.</p>'
    )

    c26, c27 = COMMUTE[2026], COMMUTE[2027]
    ex2000_26, ex2000_27 = commute_deduction(Decimal('2000'), 2026), commute_deduction(Decimal('2000'), 2027)
    ex7900_26, ex7900_27 = commute_deduction(Decimal('7900'), 2026), commute_deduction(Decimal('7900'), 2027)
    if ex7900_26 != ex7900_27:
        raise ValueError('Unexpected commute deduction breakeven mismatch')
    deductions_html = (
        '<div id="vahennykset"></div>'
        '<h3>Asunnon ja työpaikan väliset matkakulut</h3>'
        '<ul>'
        f'<li><strong>Omavastuu nousee:</strong> {_int_fi(c26["deductible"])} € (2026) → '
        f'<strong>{_int_fi(c27["deductible"])} €</strong> (2027), muutos +{_int_fi(c27["deductible"] - c26["deductible"])} €.</li>'
        f'<li><strong>Enimmäisvähennys omavastuun jälkeen nousee:</strong> {_int_fi(c26["max_deduction"])} € (2026) → '
        f'<strong>{_int_fi(c27["max_deduction"])} €</strong> (2027), muutos +{_int_fi(c27["max_deduction"] - c26["max_deduction"])} €.</li>'
        f'<li><strong>Maksimivähennyksen kuluraja:</strong> Täyden {_int_fi(c27["max_deduction"])} € vähennyksen saa '
        f'vuonna 2027, kun matkakuluja on vähintään <strong>{_int_fi(c27["max_expense"])} €</strong> '
        f'(vuonna 2026 raja oli {_int_fi(c26["max_expense"])} €).</li>'
        f'<li><strong>Työttömyys- ja vanhempainvapaakuukaudet:</strong> Omavastuuta pienennetään '
        f'<strong>{_int_fi(c27["unemployment_month"])} €/kk</strong> (vähimmäisomavastuu {_int_fi(c27["min_deductible"])} €; '
        f'2026: {_int_fi(c26["unemployment_month"])} €/kk, vähintään {_int_fi(c26["min_deductible"])} €).</li>'
        '<li><strong>Oman auton ja muiden kulkuneuvojen arviointiperuste:</strong> Kun julkista kulkuneuvoa '
        'ei voida käyttää Verohallinnon ehdoilla, vuoden 2027 verokortin arviossa käytetään vuoden 2026 '
        'veroilmoituksen määriä: <strong>oma auto 0,28 €/km</strong>, työsuhdeauto 0,20 €/km, '
        'moottoripyörä 0,21 €/km, mopo 0,12 €/km ja polkupyörä (myös sähköpyörä) 105,00 €/vuosi. '
        'Vähennys lasketaan pääsääntöisesti halvimman julkisen kulkuneuvon ja toteutuneiden työssäkäyntipäivien '
        '(yleensä 11 kk, ei loma- tai etätyöpäiviä) mukaan.</li>'
        '</ul>'
        f'<p><strong>Kuka hyötyy ja kuka häviää?</strong> Jos vuotuiset matkakulut ovat 2 000 €, vähennettävä '
        f'määrä pienenee omavastuun korotuksen vuoksi {_int_fi(ex2000_26)} € → {_int_fi(ex2000_27)} € (−100 €). '
        f'Tasan 7 900 € matkakuluilla vähennys on molempina vuosina sama {_int_fi(ex7900_26)} €. '
        'Vasta yli 7 900 € kuluilla enimmäisvähennyksen korotus tuo '
        'lisävähennystä, enimmillään +800 € vähintään 8 700 € matkakuluilla.</p>'
        '<p><strong>Eri asia kuin työmatkojen korvaukset:</strong> Työnantajan maksamat verovapaat '
        'työmatkakustannusten korvaukset (tilapäiset työmatkat varsinaisen työpaikan ulkopuolelle) nousevat '
        'vuonna 2027: oman auton kilometrikorvaus on <strong>0,58 €/km</strong> (2026: 0,55 €/km), '
        'kotimaan kokopäiväraha yli 10 tunnilta <strong>55 €</strong> (2026: 54 €), osapäiväraha yli 6 tunnilta '
        '<strong>25 €</strong> (ennallaan) ja ateriakorvaus <strong>13,75 €</strong> (2026: 13,50 €).</p>'
        '<h3>Kotitalousvähennys 2026–2027</h3>'
        '<p>Vuosina 2026 ja 2027 kotitalousvähennyksen enimmäismäärä on <strong>2 100 euroa</strong> ja '
        'omavastuu <strong>150 euroa</strong> henkilöltä. Kotitalousvähennyksen voi ilmoittaa joko suoraan '
        'verokortille tai jälkikäteen veroilmoitukseen. Ajantasaiset työlajikohtaiset ehdot ja laskuri '
        f'löytyvät <a href="{VERO_HOUSEHOLD_SOURCE}" rel="noopener noreferrer">Verohallinnon kotitalousvähennyssivulta</a>.</p>'
    )

    checklist_html = (
        '<div id="muutosverokortti"></div>'
        '<p>Uuden verokortin eli muutosverokortin voi tilata OmaVerossa heti kun vuoden 2027 verokortti '
        'näkyy palvelussa ja milloin tahansa vuoden 2027 aikana. Tarkista erityisesti nämä kuusi kohtaa:</p>'
        '<ol>'
        '<li><strong>Koko vuoden tuloraja (12 kk + lomarahat):</strong> Vertaa verokortin tulorajaa koko '
        'vuoden 2027 arvioituihin palkkoihin, mukaan lukien tammikuussa 2027 maksettava joulukuun 2026 palkka '
        'sekä kesän lomarahat. Jos tuloraja ylittyy, ylimenevästä osasta menee lisäprosentti – tilaa '
        'muutosverokortti ajoissa, jotta pidätys jakautuu tasaisesti.</li>'
        '<li><strong>Palkan muutos tai uusi työpaikka:</strong> Tilaa muutosverokortti, jos palkkasi nousee '
        'tai laskee arvioidusta tai vaihdat työnantajaa.</li>'
        '<li><strong>Sivutulot, etuudet tai uusi eläke:</strong> Tarkista OmaVeron ennakkoperinnän päätökseltä, '
        'että kaikki tulot ovat mukana. Jos sait ensimmäisen eläkepäätöksen marras–joulukuussa 2026 eikä '
        'eläke näy vuoden 2027 päätöksellä, tilaa eläketulon verokortti itse.</li>'
        '<li><strong>Matkakulut yli 900 € tai kotitalousvähennys:</strong> Jos haluat hyödyntää yli 900 euron '
        'työmatkakulut tai kotitalousvähennyksen (omavastuu 150 €, enintään 2 100 €) jo vuoden 2027 '
        'veroprosentissa, ilmoita ne muutosverokortilla.</li>'
        '<li><strong>Työttömyyskassan jäsenmaksu:</strong> Maksua ei ole valmiina vuoden 2027 perusverokortilla. '
        'Pelkästään sen takia ei tarvitse tilata muutosverokorttia (kassa ilmoittaa tiedon veroilmoitukselle), '
        'mutta voit lisätä sen samalla, jos muutat verokorttia muusta syystä.</li>'
        '<li><strong>Vieläkö muutat vuoden 2026 verokorttia?</strong> Loppuvuoden 2026 muutosverokortin '
        'voi tilata OmaVerossa viimeistään 18.12.2026.</li>'
        '</ol>'
    )

    scope_html = (
        '<p>Sivu esittää vuoden 2027 vahvistetut yleiset veroperusteet, valtion tuloveroasteikon, '
        'palkansaajan pakolliset maksut ja kuntien tuloveroprosentit. Yksittäisen palkansaajan tai '
        'eläkeläisen lopulliseen veroprosenttiin vaikuttavat lisäksi henkilökohtaiset vähennykset '
        '(kuten työtulovähennys, perusvähennys, tulonhankkimisvähennys, eläketulovähennys sekä matka- '
        'ja kotitalousvähennykset), kotikunnan kunnallisvero, mahdollinen kirkollisvero sekä '
        'pääoma- ja etuustulot.</p>'
        '<p>Oma henkilökohtainen veroprosenttisi ja tulorajasi ratkeavat OmaVeron verokorttipalvelussa '
        'ja Verohallinnon ennakkoperinnän päätökseltä.</p>'
    )

    source_items = (
        (VERO_CARD_SOURCE, 'Verohallinto: Verokortti vuodenvaihteessa (2027 ja 2026)'),
        (VERO_BASIS_SOURCE, 'Verohallinto: Veroperusteet 2027 – verokortin ja ennakkoveron laskenta'),
        (VERO_SCALE_2027_SOURCE, 'Verohallinto: Valtion tuloveroasteikko 2027'),
        (FINLEX_SCALE_2026_SOURCE, 'Finlex 1140/2025: Laki vuoden 2026 tuloveroasteikosta'),
        (VERO_SOCIAL_SOURCE, 'Verohallinto: Sosiaalivakuutusmaksut 2027 ja 2026'),
        (STM_UNEMPLOYMENT_SOURCE, 'Sosiaali- ja terveysministeriö (10.12.2026): Työttömyysvakuutusmaksut laskevat vuonna 2027'),
        (STM_PENSION_SOURCE, 'Sosiaali- ja terveysministeriö (24.11.2026): Työeläkevakuutusmaksut pysyvät samoina vuonna 2027'),
        (VERO_COMMUTE_SOURCE, 'Verohallinto: Asunnon ja työpaikan väliset matkat (omavastuu ja enimmäisvähennys 2027)'),
        (VERO_HOUSEHOLD_SOURCE, 'Verohallinto: Kotitalousvähennys 2026 ja 2027'),
        (VERO_ALLOWANCE_2027_SOURCE, 'Verohallinto: Verovapaat matkakustannusten korvaukset vuonna 2027'),
        (kunnallisvero.VERO_SOURCE, 'Verohallinto: Kuntien ja seurakuntien tuloveroprosentit vuonna 2027'),
        (kunnallisvero.FINLEX_SOURCE, 'Finlex 1040/2026: Verohallinnon päätös kuntien tuloveroprosenteista 2027'),
    )
    sources_html = (
        '<div id="lahteet"></div>'
        '<p>Tiedot tarkistettu 17.12.2026 Verohallinnon, Finlexin sekä sosiaali- ja terveysministeriön '
        'vahvistamista viranomaislähteistä.</p><ul>' +
        ''.join(f'<li><a href="{url}" rel="noopener noreferrer">{html.escape(label)}</a></li>'
                for url, label in source_items) +
        f'</ul><p><a href="{path}{CSV_NAME}" download>Lataa laskentataulukko (CSV)</a>. '
        'CSV-tiedosto sisältää vuoden 2026 ja 2027 valtion tuloveroasteikon rajat, palkansaajan maksut, '
        'vähennysrajat, tulotasokohtaiset eurolaskelmat sekä vertailukuntien kunnallisverot 40 000 € tulolla. '
        'Erotin on puolipiste, desimaalierotin pilkku ja merkistö UTF-8.</p>'
    )

    sections = (
        ('Sisällys ja ladattava aineisto', jump),
        ('Milloin vuoden 2027 verokortti tulee voimaan ja miten tuloraja lasketaan?', rollout_html),
        ('Valtion tuloveroasteikko 2027 vs 2026', scale_html),
        ('Palkansaajan pakolliset maksut 2027 vs 2026', fees_html),
        ('Laskelma: asteikko- ja maksumuutosten vaikutus euroina 2026 vs 2027', impact_html),
        ('Kunnallisveron vaikutus samaan palkkaan vuonna 2027', municipal_html),
        ('Vähennykset verokortilla 2027: matkakulut ja kotitalousvähennys', deductions_html),
        ('Tarkistuslista: milloin tilata muutosverokortti OmaVerossa?', checklist_html),
        ('Mitä tästä ei voi päätellä?', scope_html),
        ('Lähteet ja ladattava aineisto', sources_html),
    )

    article = {
        '@context': 'https://schema.org', '@type': 'Article', 'headline': title,
        'description': description, 'inLanguage': 'fi', 'dateModified': UPDATED,
        'mainEntityOfPage': origin + path,
        'author': {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'},
    }
    dataset = {
        '@context': 'https://schema.org', '@type': 'Dataset',
        'name': 'Verokortti 2027: tuloveroasteikko, palkansaajan maksut ja eurolaskelmat (2026–2027)',
        'description': description, 'url': origin + path, 'dateModified': UPDATED, 'inLanguage': 'fi',
        'creator': {'@type': 'Organization', 'name': 'Verohallinto', 'url': 'https://www.vero.fi/'},
        'license': 'Julkista viranomaistietoa.',
        'isBasedOn': [
            VERO_CARD_SOURCE, VERO_BASIS_SOURCE, VERO_SCALE_2027_SOURCE,
            FINLEX_SCALE_2026_SOURCE, VERO_SOCIAL_SOURCE, STM_UNEMPLOYMENT_SOURCE,
            STM_PENSION_SOURCE, VERO_COMMUTE_SOURCE, VERO_HOUSEHOLD_SOURCE,
            VERO_ALLOWANCE_2027_SOURCE, kunnallisvero.VERO_SOURCE, kunnallisvero.FINLEX_SOURCE,
        ],
        'temporalCoverage': '2026/2027', 'spatialCoverage': 'Suomi',
        'distribution': {
            '@type': 'DataDownload', 'encodingFormat': 'text/csv',
            'contentUrl': origin + path + CSV_NAME,
        },
    }

    return dict(
        path=path, title=title, description=description, answer=answer,
        source=VERO_CARD_SOURCE, source_label='Verohallinto: Verokortti vuodenvaihteessa 2027',
        sections=sections, downloads={CSV_NAME: csv_data(brackets, impacts, municipal)},
        structured_data=(article, dataset),
        related=(
            ('/oppaat/kunnallisvero-2027/', 'Kunnallisvero 2027: kaikkien kuntien veroprosentit'),
            ('/oppaat/elakkeet-2027/', 'Eläkkeet 2027'),
            ('/oppaat/veronpalautus-2026/', 'Veronpalautus 2026: maksupäivät'),
            ('/categories/talous/', 'Talousuutiset'),
        ),
    )
