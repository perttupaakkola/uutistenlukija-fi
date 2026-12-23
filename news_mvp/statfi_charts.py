"""Own charts from captured Statistics Finland release text; uncertainty refuses.

No model extracts numbers. Each supported grammar names the population, unit and
period and binds exact source spans. New grammars require fixtures and review.
"""
from copy import deepcopy
from decimal import Decimal
from functools import lru_cache
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys

from .editorial import digest
from .source_charts import GRANT, RIGHTS_URL, LICENSE_URL, SOURCE, SHA

KIND = 'statfi-data-chart-v1'
LEGACY_VERSION = 'statfi-text-grammars-v1-render-v1'
VERSION = 'statfi-text-grammars-v2-render-v2'
CREDIT = 'Lähde: Tilastokeskus · Kuvio: Uutistenlukija'
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
FONT_BOLD = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
MONTHS = ('tammikuu', 'helmikuu', 'maaliskuu', 'huhtikuu', 'toukokuu', 'kesäkuu',
          'heinäkuu', 'elokuu', 'syyskuu', 'lokakuu', 'marraskuu', 'joulukuu')
MONTH = '(?:' + '|'.join(m + 'ssa' for m in MONTHS) + ')'
NUMBER = r'-?\d{1,3}(?:,\d)?'


class NoChart(ValueError):
    pass


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decimal(value):
    return Decimal(value.replace(',', '.'))


def fi(value):
    return str(value).replace('.', ',')


def month_number(word):
    return [m + 'ssa' for m in MONTHS].index(word.casefold()) + 1


def _previous(year, month):
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _period(year, month):
    return f'{MONTHS[month-1]} {year}'


def _point(label, value, quote, *, derived=None):
    result = dict(label=label, value=str(decimal(value)), quote=quote, derived=derived)
    return result


def _headline(title, value, pattern, year=None, month=None):
    if not re.search(pattern, title, re.I):
        raise NoChart('Otsikon mittari tai ryhmä ei vastaa tuettua lähdekuviota')
    numbers = {decimal(m) for m in re.findall(r'(?<![\d,])' + NUMBER + r'(?![\d,])', title)}
    if year is not None and any(int(y) != int(year) for y in re.findall(r'\b20\d\d\b', title)):
        raise NoChart('Otsikon tilastovuosi ei vastaa lähdelukua')
    if month is not None and any(month_number(m) != month for m in re.findall(MONTH, title, re.I)):
        raise NoChart('Otsikon tilastokuukausi ei vastaa lähdelukua')
    if re.search(r'trendi|kausitasoitettu|vientituotteiden|kotimaahan myytyjen', title, re.I):
        raise NoChart('Otsikko rajaa mittarin eri tavalla kuin tuettu kuvio')
    if decimal(value) not in numbers:
        raise NoChart('Lähdekuvion pääluku puuttuu otsikosta')


def _direction(title, prior, current):
    previous, latest = decimal(prior), decimal(current)
    if (re.search(r'\b(?:nousi|kiihtyi|kasvoi)\b', title, re.I) and latest <= previous or
            re.search(r'\b(?:laski|hidastui|heikkeni|pieneni)\b', title, re.I) and latest >= previous):
        raise NoChart('Otsikon muutossuunta ei vastaa lähdelukuja')


def extract(source, title):
    """Return a fully identified two/three-point series, or raise NoChart.

    All patterns consume explicit release prose, never concatenated table cells.
    They deliberately decline unsupported subjects, periods and phrasing.
    """
    if not isinstance(title, str) or not 10 <= len(title) <= 300:
        raise NoChart('Otsikko puuttuu tai on virheellinen')
    if not isinstance(source, str) or not 30 <= len(source) <= 20000:
        raise NoChart('Lähdeteksti puuttuu tai on liian pitkä')
    lead = source.split('\n')[0]
    result = None
    # CPI and HICP are different measures; never infer one from the other.
    for measure, prefix, previous, title_match in (
        ('Kuluttajahintojen vuosimuutos', 'Tilastokeskuksen mukaan kuluttajahintojen vuosimuutos',
         'inflaatio', r'^(?:Tilastokeskus:\s*)?Inflaatio\b'),
        ('Yhdenmukaistettu inflaatio (ennakko)',
         'Tilastokeskuksen ennakkotietojen mukaan yhdenmukaistetun kuluttajahintaindeksin vuosimuutos',
         'yhdenmukaistetun kuluttajahintaindeksin vuosimuutos', r'^(?:Yhdenmukaistettu inflaatio|Kuluttajahintojen vuosinousu)\b')):
        m = re.match(re.escape(prefix) + rf' oli ({NUMBER}) % ({MONTH}) (20\d\d)\. '
                     rf'({MONTH}) {previous} oli ({NUMBER}) %\.', lead, re.I)
        if m:
            value, month, year, prev_month, prev_value = m.groups()
            year, month = int(year), month_number(month)
            py, pm = _previous(year, month)
            if month_number(prev_month) != pm:
                raise NoChart('Vertailukuukausi ei ole edellinen kuukausi')
            _headline(title, value, title_match, year, month)
            _direction(title, prev_value, value)
            result = dict(measure=measure, period=f'{_period(py, pm)} – {_period(year, month)}',
                          unit='%', group='Suomi', style='bars', points=[
                _point(_period(py, pm), prev_value, m.group()),
                _point(_period(year, month), value, m.group())])
    # Same-year monthly confidence values, not the long-run mean or last year's value.
    m = re.match(rf'Tilastokeskuksen mukaan kuluttajien luottamusindikaattorin saldoluku oli '
                 rf'({MONTH}) ({NUMBER}), kun se oli ({MONTH}) ({NUMBER}) ja ({MONTH}) ({NUMBER})\.', lead)
    if m:
        mo, value, pmo, pv, ppmo, ppv = m.groups()
        years = set(re.findall(rf'{re.escape(mo).capitalize()} (20\d\d)', source))
        if len(years) != 1:
            raise NoChart('Luottamusindikaattorin tilastovuosi on epäselvä')
        year, month = int(years.pop()), month_number(mo)
        py, pm = _previous(year, month); ppy, ppm = _previous(py, pm)
        if month_number(pmo) != pm or month_number(ppmo) != ppm:
            raise NoChart('Luottamusindikaattorin vertailukuukaudet ovat epäselviä')
        _headline(title, value, r'^Kuluttajien luottamus\b', year, month)
        _direction(title, pv, value)
        result = dict(measure='Kuluttajien luottamusindikaattori', unit='saldoluku',
                      period=f'{_period(ppy, ppm)} – {_period(year, month)}', group='Suomi', style='line', points=[
            _point(_period(ppy, ppm), ppv, m.group()), _point(_period(py, pm), pv, m.group()),
            _point(_period(year, month), value, m.group())])
    # Industrial producer prices: the total and its domestic/export breakdown.
    m = re.match(rf'Tilastokeskuksen mukaan teollisuuden tuottajahinnat nousivat keskimäärin '
                 rf'({NUMBER}) % vuoden (20\d\d) ([a-zäö]+) vuoden (20\d\d) ([a-zäö]+)\. '
                 rf'Kotimaahan myytyjen teollisuustuotteiden tuottajahinnat nousivat ({NUMBER}) %, '
                 rf'kun taas vientituotteiden tuottajahinnat nousivat ({NUMBER}) %\.', lead)
    if m:
        value, py, pmo, year, mo, domestic, export = m.groups()
        # Finnish month illative: elokuuhun, syyskuuhun, etc.
        roots = [(p + 'sta', p + 'hun') for p in MONTHS]
        matches = [i+1 for i, pair in enumerate(roots) if pair == (pmo, mo)]
        if len(matches) != 1 or int(py) + 1 != int(year):
            raise NoChart('Tuottajahintojen vuosi- tai kuukausivertailu on epäselvä')
        _headline(title, value, r'^(?:Tilastokeskus:\s*)?(?:teollisuuden )?tuottajahinnat\b', year, matches[0])
        result = dict(measure='Teollisuuden tuottajahinnat', unit='%', group='Teollisuustuotteet',
            period=f'{_period(int(year), matches[0])}, vuosimuutos', style='bars', points=[
            _point('Yhteensä', value, m.group()), _point('Kotimaahan myydyt', domestic, m.group()),
            _point('Vientituotteet', export, m.group())])
    # Agricultural purchase prices. Every subgroup uses the same explicit annual period.
    m = re.match(rf'(?:Tilastokeskuksen mukaan maatalouden|Maatalouden) tuotantovälineiden '
                 rf'ostohintaindeksi nousi (?:Tilastokeskuksen mukaan )?({NUMBER}) % vuoden (20\d\d) '
                 rf'({MONTH}|kolmannella vuosineljänneksellä) edellisvuoden vastaavaan ajankohtaan verrattuna\. '
                 rf'Maatalouden tuotantotarvikkeet ja palvelut maksoivat ({NUMBER}) % enemmän ja '
                 rf'maatalouden investoinnit (?:maksoivat )?({NUMBER}) % enemmän kuin vuotta aiemmin\.', lead)
    if m:
        value, year, mo, supplies, investment = m.groups()
        if mo == 'kolmannella vuosineljänneksellä' and (re.search(MONTH, title, re.I) or
                re.search(r'ensimmäis|toisella|neljännellä|tammi|huhti|loka', title, re.I)):
            raise NoChart('Otsikon neljännes ei vastaa lähdelukua')
        _headline(title, value, r'^Maatalouden (?:tuotantoväline|ostohin)', year,
                  None if mo == 'kolmannella vuosineljänneksellä' else month_number(mo))
        period = (f'heinä–syyskuu {year}' if mo == 'kolmannella vuosineljänneksellä'
                  else _period(int(year), month_number(mo)))
        result = dict(measure='Maatalouden ostohinnat', unit='%', group='Maatalouden tuotantovälineet',
            period=period + ', vuosimuutos', style='bars', points=[
            _point('Yhteensä', value, m.group()), _point('Tarvikkeet ja palvelut', supplies, m.group()),
            _point('Investoinnit', investment, m.group())])
    # Youth raw rate; never substitute the neighbouring 15–74 rate or trend.
    if re.search(r'nuorten työttömyysaste', title, re.I):
        matches = list(re.finditer(rf'15[–-]24-vuotiaiden työttömien osuus työvoimasta oli '
            rf'({MONTH}) ({NUMBER}) %, mikä oli ({NUMBER}) prosenttiyksikköä '
            rf'(enemmän|vähemmän) vuoden takaiseen verrattuna\.', source))
        if len(matches) != 1:
            raise NoChart('Nuorten työttömyysasteen yksiselitteinen vuosivertailu puuttuu')
        m, = matches
        mo, value, change, direction = m.groups()
        years = set(re.findall(rf'vuoden (20\d\d) {mo}', lead))
        if len(years) != 1:
            raise NoChart('Nuorten työttömyysasteen tilastovuosi on epäselvä')
        year = int(years.pop()); month = month_number(mo)
        _headline(title, value, r'^Nuorten työttömyysaste\b', year, month)
        if any((low, high) != ('15', '24') for low, high in
               re.findall(r'(\d{2})[–-](\d{2})', title)):
            raise NoChart('Otsikon ikäryhmä ei vastaa lähdelukua')
        prior = decimal(value) + (decimal(change) if direction == 'vähemmän' else -decimal(change))
        _direction(title, fi(prior), value)
        if not 0 <= prior <= 100 or not 0 <= decimal(value) <= 100:
            raise NoChart('Työttömyysaste ei ole prosenttiosuus')
        result = dict(measure='Nuorten työttömyysaste (15–24 v.)', unit='%', group='15–24-vuotiaiden työvoima',
            period=f'{_period(year-1, month)} ja {_period(year, month)}', style='bars', points=[
            _point(_period(year-1, month) + ' (laskettu)', fi(prior), m.group(),
                   derived=dict(operation='subtract' if direction == 'enemmän' else 'add',
                                current=value, percentage_points=change)),
            _point(_period(year, month), value, m.group())])
    if result is None:
        from .statfi_chart_grammars import extract_new
        result = extract_new(source, title)
    if result is None:
        raise NoChart('Ei tuettua yksiselitteistä otsikon mittarin, ryhmän ja ajanjakson lukusarjaa')
    for p in result['points']:
        if p['quote'] not in source:
            raise NoChart('Luvun lähdekatkelma puuttuu')
        quoted = (re.sub(r'(?<=\d) (?=\d)', '', p['quote'])
                  if result.get('grammar') else p['quote'])
        if not p['derived'] and fi(p['value']) not in quoted:
            raise NoChart('Piirrettävää lukua ei ole lähdekatkelmassa')
        if result['style'] == 'bars' and decimal(p['value']) < 0:
            raise NoChart('Negatiivisia pylväitä ei tueta')
    return result


def alt(data):
    if data.get('grammar'):
        from .statfi_chart_grammars import shown
    else:
        shown = fi
    return (f"{data['measure']}, {data['period']}, {data['group']} ({data['unit']}): " + '; '.join(
        f"{p['label']}: {shown(p['value'])} {data['unit']}" for p in data['points']) + '.')


def evidence(packet, draft, *, version=VERSION):
    if version not in (LEGACY_VERSION, VERSION):
        raise NoChart('Tuntematon kuvioversio')
    basis = packet.get('publication_basis') or {}
    if basis.get('provider') != 'stat' or basis.get('policy') != 'official-text-v1':
        raise NoChart('Lähde ei ole Tilastokeskuksen julkistus')
    sources = packet.get('sources'); docs = packet.get('supporting_documents')
    if (not isinstance(sources, list) or not sources or not isinstance(sources[0], dict)
            or not isinstance(docs, list) or len(docs) != 1 or not isinstance(docs[0], dict)):
        raise NoChart('Lähde- tai oikeuskaappaus puuttuu')
    source = sources[0]; rights = docs[0]
    if (not SOURCE.fullmatch(str(source.get('url'))) or rights.get('url') != RIGHTS_URL
            or GRANT not in ' '.join(str(rights.get('text','')).split())
            or not SHA.fullmatch(str(basis.get('source_sha256')))
            or not SHA.fullmatch(str(rights.get('sha256')))):
        raise NoChart('Täsmällinen lähde- tai käyttöoikeusnäyttö puuttuu')
    data = extract(source['text'], draft['title'])
    if version == LEGACY_VERSION and data.get('grammar'):
        raise NoChart('Uusi kielioppi vaatii uuden kuvioversion')
    return dict(version=version, source_url=source['url'], source_html_sha256=basis['source_sha256'],
        source_text=source['text'], source_text_sha256=sha(source['text'].encode()),
        rights_url=RIGHTS_URL, rights_html_sha256=rights['sha256'],
        rights_text_sha256=sha(rights['text'].encode()), rights_grant=GRANT,
        headline=draft['title'], data=data)


@lru_cache(maxsize=256)
def _render(encoded):
    from PIL import Image, ImageDraw, ImageFont
    data = json.loads(encoded)
    if data.get('grammar'):
        from .statfi_chart_grammars import render_new
        return render_new(data)
    im = Image.new('RGB', (1200, 630), '#ffffff'); draw = ImageDraw.Draw(im)
    navy = (8, 40, 103)
    def font(n, bold=False):
        return ImageFont.truetype(FONT_BOLD if bold else FONT, n)
    def write(x, y, value, size=40, bold=False):
        draw.text((x, y), value, font=font(size, bold), fill=navy)
    title = []; line = ''
    for word in data['measure'].split():
        candidate = (line + ' ' + word).strip()
        if draw.textlength(candidate, font=font(48, True)) > 1100:
            if not line:
                raise NoChart('Kuvion sana ei mahdu luettavasti')
            title.append(line); line = word
        else:
            line = candidate
    title.append(line)
    if len(title) > 2:
        raise NoChart('Kuvion otsikko ei mahdu luettavasti')
    for i, line in enumerate(title):
        write(50, 20+i*58, line, 48, True)
    # The pixel reviewer requires the population to be visible. Only the nationwide series
    # lacked it; other groups are named in their title or labels and keep their exact raster.
    subtitle = ('Suomi, ' if data['group'] == 'Suomi' else '') + data['period'] + (
        ' (saldoluku)' if data['unit'] == 'saldoluku' else '')
    if draw.textlength(subtitle, font=font(40)) > 1100:
        raise NoChart('Kuvion ajanjakso ei mahdu luettavasti')
    write(50, 145, subtitle, 40)
    values = [float(p['value']) for p in data['points']]
    if data['style'] == 'bars':
        maximum = max(values) * 1.12 or 1
        draw.line((480, 226, 480, 540), fill=navy, width=3)
        write(472, 535, '0', 32)
        for i, p in enumerate(data['points']):
            y = 235+i*102
            labels = []; label = ''
            for word in p['label'].split():
                candidate = (label + ' ' + word).strip()
                if draw.textlength(candidate, font=font(42)) > 400:
                    if not label:
                        raise NoChart('Ryhmän sana ei mahdu luettavasti')
                    labels.append(label); label = word
                else:
                    label = candidate
            labels.append(label)
            if len(labels) > 2:
                raise NoChart('Ryhmän nimi ei mahdu luettavasti')
            for j, line in enumerate(labels): write(50, y+j*47, line, 42)
            right = 480+int(values[i]/maximum*475)
            draw.rectangle((480, y+5, right, y+54), fill=navy)
            write(right+15, y+5, fi(p['value']) + ' ' + data['unit'], 44, True)
    else:
        low, high = min(values+[0]), max(values+[0]); span = high-low or 1
        def ordinate(v): return 445-int((v-low)/span*210)
        draw.line((95, ordinate(0), 1100, ordinate(0)), fill=navy, width=2)
        write(50, ordinate(0)-15, '0', 30)
        coords = [(170+i*420, ordinate(v)) for i,v in enumerate(values)]
        draw.line(coords, fill=navy, width=6)
        for (x,y),p in zip(coords,data['points']):
            draw.ellipse((x-8,y-8,x+8,y+8),fill=navy)
            write(x-50,y-54,fi(p['value']),44,True)
            label=p['label'].split()
            write(x-105,480,label[0],40); write(x-50,524,label[1],36)
    write(50, 586, CREDIT, 30)
    buf=io.BytesIO(); im.save(buf,format='JPEG',quality=95,subsampling=0)
    return buf.getvalue()


def render(data, *, version=VERSION):
    if version not in (LEGACY_VERSION, VERSION):
        raise NoChart('Tuntematon kuvioversio')
    if version == LEGACY_VERSION:
        if data.get('grammar'):
            raise NoChart('Uusi kielioppi vaatii uuden kuvioversion')
        # v1 did not draw the nationwide population in its subtitle. Only the
        # private raster input suppresses it; immutable provenance keeps Suomi.
        # New charts continue through the shared population-visible subtitle.
        if data['group'] == 'Suomi':
            data = {**data, 'group': ''}
    return _render(json.dumps(data, ensure_ascii=False, sort_keys=True))


def validate(image, draft=None, packet=None):
    """Portable release contract: re-extract source data and bind reviewed raster bytes.

    The CI consumer deliberately needs no Pillow or fonts. Local preparation
    additionally checks the deterministic raster with validate_rendered().
    """
    expected_keys = {'kind','chart_provenance','chart_provenance_sha256','url','local_path','sha256',
                     'alt','caption','credit','license','license_url','source_url','generated','pixels','pixel_review'}
    if not isinstance(image, dict) or set(image) != expected_keys or image.get('kind') != KIND:
        raise ValueError('Incomplete data-chart image')
    e = image['chart_provenance']
    keys = {'version','source_url','source_html_sha256','source_text','source_text_sha256',
            'rights_url','rights_html_sha256','rights_text_sha256','rights_grant','headline','data',
            'rendered_sha256'}
    if (not isinstance(e,dict) or set(e) != keys or e['version'] not in (LEGACY_VERSION, VERSION)
            or not SOURCE.fullmatch(str(e['source_url'])) or e['rights_url'] != RIGHTS_URL
            or e['rights_grant'] != GRANT or not isinstance(e['source_text'], str)
            or not isinstance(e['headline'], str) or not isinstance(e['data'], dict)
            or e['source_text_sha256'] != sha(e['source_text'].encode())
            or any(not SHA.fullmatch(str(v)) for k,v in e.items() if k.endswith('_sha256'))
            or (e['version'] == LEGACY_VERSION and e['data'].get('grammar'))
            or e['data'] != extract(e['source_text'], e['headline'])
            or image['chart_provenance_sha256'] != digest(e)):
        raise ValueError('Data-chart source/extraction evidence changed')
    source_evidence = {k:v for k,v in e.items() if k != 'rendered_sha256'}
    if packet is not None and source_evidence != evidence(packet, draft or {'title': e['headline']}, version=e['version']):
        raise ValueError('Data chart differs from captured article source')
    if draft is not None and e['headline'] != draft['title']:
        raise ValueError('Data chart differs from final headline')
    from .imagery import validate_pixel_review
    actual = e['rendered_sha256']
    pixels = image.get('pixels')
    if (not isinstance(pixels, dict) or set(pixels) != {'width','height','mode','variance'}
            or type(pixels['width']) is not int or pixels['width'] != 1200
            or type(pixels['height']) is not int or pixels['height'] != 630
            or pixels['mode'] != 'RGB' or type(pixels['variance']) not in (int,float)
            or not math.isfinite(pixels['variance']) or pixels['variance'] < 40):
        raise ValueError('Invalid data-chart raster dimensions or pixel evidence')
    if (image['generated'] is not False or image['sha256'] != actual
            or image['local_path'] != f'media/{actual}.jpg'
            or image['url'] != f'https://uutistenlukija.fi/media/{actual}.jpg'
            or image['source_url'] != e['source_url'] or image['credit'] != CREDIT
            or image['license'] != 'CC BY 4.0' or image['license_url'] != LICENSE_URL
            or image['alt'] != alt(e['data']) or image['caption'] != e['data']['measure']):
        raise ValueError('Data-chart pixels, alternative or attribution changed')
    review = validate_pixel_review(image, draft)
    if review.get('chart_data_sha256') != digest(e['data']):
        raise ValueError('Data chart lacks independent exact-number pixel review')
    return deepcopy(image)


def validate_rendered(image, raw):
    """Local preparation/activation check; raster libraries stay off the CI consumer."""
    from .imagery import verify
    validate(image)
    provenance = image['chart_provenance']
    expected = render(provenance['data'], version=provenance['version'])
    if provenance['version'] == LEGACY_VERSION and raw != expected:
        # The population subtitle landed on main before the version was changed.
        # Those already reviewed v1 rasters also retain their exact bytes. Accept
        # only that second deterministic legacy variant, never arbitrary pixels.
        expected = render(provenance['data'], version=VERSION)
    if (sha(raw) != image['sha256'] or raw != expected
            or image['pixels'] != verify(raw)):
        raise ValueError('Prepared data-chart raster differs from its deterministic rendering')


def prepare(packet, draft, state):
    """No chart on extraction uncertainty; independent pixel review is still required."""
    try:
        e = evidence(packet,draft); raw = render(e['data'])
    except (NoChart, OSError):
        return None
    e = {**e, 'rendered_sha256': sha(raw)}
    from .imagery import review_pixels, verify, validate_pixel_review, GenerationError
    try:
        review = review_pixels(raw, draft, generated=False, chart_data=e['data'])
        if review.get('approved') is not True:
            print('statistics chart refused by pixel review: ' + str(review.get('reason'))[:300], file=sys.stderr)
            return None
    except GenerationError as error:
        print('statistics chart review unavailable: ' + str(error)[:200], file=sys.stderr)
        return None
    actual = sha(raw)
    image = dict(kind=KIND, chart_provenance=e, chart_provenance_sha256=digest(e),
        url=f'https://uutistenlukija.fi/media/{actual}.jpg', local_path=f'media/{actual}.jpg', sha256=actual,
        alt=alt(e['data']), caption=e['data']['measure'], credit=CREDIT,
        license='CC BY 4.0', license_url=LICENSE_URL, source_url=e['source_url'],
        generated=False, pixels=verify(raw), pixel_review=review)
    validate_pixel_review(image,draft)
    validate(image,draft,packet)
    validate_rendered(image,raw)
    path = Path(state)/image['local_path']; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(raw)
    return image
