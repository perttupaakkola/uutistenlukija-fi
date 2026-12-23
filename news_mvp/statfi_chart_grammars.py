"""Additional exact StatFi prose grammars. Legacy extraction/raster stays unchanged.

These grammars identify the population and comparison explicitly. Unsupported
wording, duplicate spans and conflicting sector figures fail closed.
"""
import re
from .statfi_charts import (NoChart, NUMBER, MONTH, MONTHS, _point, _period,
                            _direction, decimal, fi, month_number)

COUNT = r'(?:\d{1,3}(?: \d{3})+|\d+)'
GENITIVE = '(?:' + '|'.join(m + 'n' for m in MONTHS) + ')'


def _one(pattern, source):
    found = list(re.finditer(pattern, source))
    if len(found) > 1:
        raise NoChart('Uuden kieliopin lähdekatkelma ei ole yksiselitteinen')
    return found[0] if found else None


def _count(value):
    return value.replace(' ', '')


def shown(value):
    """Finnish display form: a space between thousands (16 920)."""
    whole, comma, rest = fi(value).partition(',')
    return re.sub(r'(?<=\d)(?=(?:\d{3})+$)', ' ', whole) + comma + rest


def _check(title, value, subject, year, month=None, *, decline=False):
    # Use the established headline checks, also when a numerical headline uses
    # grouped integers. Headlines without a number can still identify a measure.
    normalized = re.sub(r'(?<=\d) (?=\d)', '', title)
    if re.search(r'naisten|miesten|nuorten|trend|kausitasoit|pääkaupunkiseu|'
                 r'Espoo|Helsin|yksityisen|julkisen|vähittäis|tukkukau', title, re.I):
        raise NoChart('Otsikon ryhmä tai oikaisu ei vastaa uutta lähdekuviota')
    if not decline and re.search(r'\b(?:laski|väheni|pieneni|halpeni|supistui|hidastui)\b', title, re.I):
        raise NoChart('Otsikon laskusuunta ei vastaa lähteen kasvua')
    if decline and re.search(r'\b(?:nousi|kasvoi|kallistui)\b', title, re.I):
        raise NoChart('Otsikon kasvusuunta ei vastaa lähteen laskua')
    if not re.search(subject, title, re.I):
        raise NoChart('Otsikon mittari ei vastaa uutta lähdekuviota')
    if year is not None and any(int(y) != int(year) for y in re.findall(r'\b20\d\d\b', title)):
        raise NoChart('Otsikon vuosi ei vastaa lähdelukua')
    if month and any(month_number(m) != month for m in re.findall(MONTH, title, re.I)):
        raise NoChart('Otsikon kuukausi ei vastaa lähdelukua')
    numbers = re.findall(r'(?<![\d,])\d+(?:,\d+)?(?![\d,])', re.sub(r'\b20\d\d\b', '', normalized))
    if numbers and decimal(_count(value)) not in {decimal(n) for n in numbers}:
        raise NoChart('Uuden kuvion pääluku ei vastaa otsikkoa')


def _quarter_title(title, quarter):
    start,end={2:('huhti','kesäkuu'),3:('heinä','syyskuu')}[quarter]
    remaining=re.sub(start+r'[–-]'+end+r'(?:ssa|n)?', '', title, flags=re.I)
    if re.search(r'tammi|helmi|maalis|huhti|touko|kesä|heinä|elo|syys|loka|marras|joulu',remaining,re.I):
        raise NoChart('Otsikon kuukausijakso ei vastaa lähteen vuosineljännestä')
    ordinals=['ensimmäisellä','toisella','kolmannella','neljännellä']
    if any(word in title.casefold() for i,word in enumerate(ordinals,1) if i!=quarter):
        raise NoChart('Otsikon vuosineljännes ei vastaa lähdettä')
    if any(int(q)!=quarter for q in re.findall(r'\bQ([1-4])\b',title,re.I)):
        raise NoChart('Otsikon Q-jakso ei vastaa lähdettä')


def _series(grammar, measure, group, period, unit, points):
    for point in points:
        derived = point['derived'] or {}
        if derived.get('operation') == 'negate':
            if decimal(derived['current']) < 0:
                raise NoChart('Laskun lähdeluku on ristiriitaisesti negatiivinen')
        elif decimal(point['value']) < 0:
            raise NoChart('Uuden kieliopin kasvu tai lukumäärä on ristiriitaisesti negatiivinen')
    return dict(grammar=grammar, measure=measure, group=group, period=period,
                unit=unit, style='comparison', points=points)


def _quoted(label, value, match):
    return _point(label, _count(value), match.group())


def extract_new(source, title):
    lead = source.split('\n')[0]
    if source.count(lead) != 1:
        raise NoChart('Uuden kieliopin pääteksti toistuu tai on ristiriitainen')
    m = _one(rf'^Tilastokeskuksen mukaan ({MONTH}) (20\d\d) pantiin vireille '
             rf'({COUNT}) konkurssia, mikä on ({COUNT}) konkurssia (enemmän|vähemmän) '
             rf'kuin vastaavana ajankohtana vuotta aiemmin\.', lead)
    if m:
        mo, year, value, change, direction = m.groups(); month = month_number(mo); year = int(year)
        _check(title, value, r'^(?:Tilastokeskus: )?(?:Vireille pantujen konkurssien|Konkursseja)', year, month, decline=direction == 'vähemmän')
        previous = decimal(_count(value)) + (decimal(_count(change)) if direction == 'vähemmän' else -decimal(_count(change)))
        if previous < 0:raise NoChart('Konkurssimäärän vertailuluku on negatiivinen')
        _direction(title, fi(previous), _count(value))
        return _series('bankruptcies-v1', 'Vireille pannut konkurssit', 'Suomi · konkurssihakemukset',
            f'{_period(year-1, month)} ja {_period(year, month)}', 'kpl', [
            _point(_period(year-1, month)+' (laskettu)', fi(previous), m.group(),
                   derived=dict(operation='add' if direction == 'vähemmän' else 'subtract',
                                current=_count(value), change=_count(change))),
            _quoted(_period(year, month), value, m)])

    m = _one(rf'^Tilastokeskuksen mukaan uudisrakentamiseen rakentamisluvan saaneiden '
             rf'rakentamistoimenpiteiden kuutiomäärän vuosisumma kasvoi ({NUMBER}) % '
             rf'vuoden takaisesta ({MONTH}) (20\d\d)\.', lead)
    if m:
        value, mo, year = m.groups(); month = month_number(mo); year = int(year)
        _check(title, value, r'^Rakentamislu(?:vat|pien kuutiomäärä)', year, month)
        # Compare annual changes, never monthly permits against a rolling sum.
        suffix = _one(rf'{mo.capitalize()} {year} asuinrakennuksille myönnettyjen rakentamislupien '
                      rf'kuutiomäärän 12 kuukauden liukuva vuosisumma väheni ({NUMBER}) %\. '
                      rf'Muun kuin asuinrakentamisen kuutiomäärä kasvoi ({NUMBER}) %\.', source)
        if not suffix:raise NoChart('Rakentamislupien saman jakson alaryhmät puuttuvat')
        housing, other = suffix.groups()
        return _series('permits-v1', 'Rakentamislupien kuutiomäärä', 'Suomi · 12 kuukauden vuosisummat',
            _period(year, month)+', vuosimuutos', '%', [
            _quoted('Yhteensä', value, m),
            _point('Asuinrakennukset', fi(-decimal(housing)), suffix.group(),
                   derived=dict(operation='negate', current=housing)),
            _quoted('Muut rakennukset', other, suffix)])

    m = _one(rf'^Tilastokeskuksen mukaan koko kaupan työpäiväkorjattu liikevaihto kasvoi '
             rf'vuoden (20\d\d) ({MONTH}) ({NUMBER}) % vuodentakaisesta\. '
             rf'Koko kaupan työpäiväkorjattu myynnin määrä, josta hintojen muutoksen vaikutus '
             rf'on poistettu, nousi ({NUMBER}) %\.', lead)
    if m:
        year, mo, value, volume = m.groups(); year = int(year); month = month_number(mo)
        _check(title, value, r'^Kaupan liikevaihto', year, month)
        return _series('trade-v1', 'Kaupan vuosimuutos', 'Suomi · koko kauppa · työpäiväkorjattu',
            _period(year, month), '%', [_quoted('Liikevaihto', value, m), _quoted('Myynnin määrä', volume, m)])

    m = _one(rf'^Tilastokeskuksen mukaan koko talouden työpäiväkorjattu palkkasumma oli '
             rf'vuoden (20\d\d) ({MONTH}) ({NUMBER}) % suurempi kuin (20\d\d) ({MONTH})\.', lead)
    if m:
        year, mo, value, previous, pmo = m.groups(); year = int(year); month = month_number(mo)
        if int(previous) != year-1 or mo != pmo:raise NoChart('Palkkasumman vertailujakso on epäselvä')
        _check(title, value, r'^Palkkasumma', year, month)
        private = _one(r'Työpäiväkorjattu palkkasumma kasvoi yksityisellä sektorilla ('+NUMBER+r') % vuodentakaisesta\.', source)
        public = _one(r'Työpäiväkorjattu palkkasumma kasvoi julkisella sektorilla ('+NUMBER+r') % vuodentakaisesta\.', source)
        detail = _one(r'Julkisen sektorin työpäiväkorjattu palkkasumma oli ('+NUMBER+r') % suurempi kuin vastaavana ajanjaksona vuotta aiemmin\.', source)
        if not private or not public or not detail or decimal(public[1]) != decimal(detail[1]):
            raise NoChart('Palkkasumman sektoriluvut puuttuvat tai ovat ristiriidassa')
        # The sectors are adjusted separately, so the published total can fall outside
        # both of them. The figures are right but the chart would look wrong.
        low, high = sorted((decimal(private[1]), decimal(public[1])))
        if not low <= decimal(value) <= high:
            raise NoChart('Koko talouden luku ei ole sektorilukujen välissä')
        return _series('wages-v1', 'Palkkasumman vuosimuutos', 'Suomi · työpäiväkorjattu palkkasumma',
            _period(year, month), '%', [_quoted('Koko talous', value, m),
            _quoted('Yksityinen sektori', private[1], private), _quoted('Julkinen sektori', public[1], public)])

    m = _one(rf'^Tilastokeskuksen ennakkotietojen mukaan Suomen väkiluku oli ({GENITIVE}) '
             rf'(20\d\d) lopussa ({COUNT})\. Maamme väkiluku kasvoi tammi-([a-zäö]+) '
             rf'aikana ({COUNT}) hengellä\.', lead)
    if m:
        mo, year, population, end, change = m.groups(); year = int(year)
        month = [x+'n' for x in MONTHS].index(mo)+1
        if end != mo:raise NoChart('Väestön vertailujakso on epäselvä')
        _check(title, change, r'^Suomen väkiluku', year, month)
        migration = _one(rf'Maahanmuuttoja oli ({COUNT}) enemmän kuin maastamuuttoja\.', lead)
        natural = _one(rf'Syntyneitä oli ({COUNT}) vähemmän kuin kuolleita\.', lead)
        if not migration or not natural:
            raise NoChart('Väestönkasvun saman jakson osatekijät puuttuvat')
        return _series('population-v1', 'Suomen väkiluvun muutos', 'Suomi · väestön ennakkotiedot',
            f'tammi–{MONTHS[month-1]} {year}', 'henkilöä', [
            _quoted('Väkiluvun kasvu', change, m),
            _quoted('Muuttovoitto ulkomailta', migration[1], migration),
            _point('Syntyneet miinus kuolleet', fi(-decimal(_count(natural[1]))), natural.group(),
                   derived=dict(operation='negate', current=_count(natural[1])))])

    m = _one(rf'^Tilastokeskuksen työvoimatutkimuksen mukaan 15[–-]74-vuotiaita työllisiä '
             rf'oli vuoden (20\d\d) ({MONTH}) ({COUNT}) enemmän kuin vuosi sitten\.', lead)
    if m and re.search(r'^(?:Tilastokeskus: )?[Tt]yöllisiä', title):
        year, mo, change = m.groups(); year = int(year); month = month_number(mo)
        value_match = _one(rf'15[–-]74-vuotiaita työllisiä oli vuoden {year} {mo} ({COUNT}) '
                          rf'\(virhemarginaali ±({COUNT})\), mikä oli {re.escape(change)} enemmän kuin vuosi sitten\.', source)
        if not value_match:raise NoChart('Työllisten saman ikäryhmän määrä puuttuu')
        _check(title, change, r'^(?:Tilastokeskus: )?[Tt]yöllisiä', year, month)
        if any((lo,hi) != ('15','74') for lo,hi in re.findall(r'(\d{2})[–-](\d{2})',title)):
            raise NoChart('Työllisten otsikon ikäryhmä ei vastaa lähdelukua')
        value = _count(value_match[1]); previous = decimal(value)-decimal(_count(change))
        return _series('employment-v1', 'Työllisten määrä (15–74 v.)', 'Suomi · 15–74-vuotias väestö',
            f'{_period(year-1, month)} ja {_period(year, month)}', 'henkilöä', [
            _point(_period(year-1, month)+' (laskettu)', fi(previous), value_match.group(),
                   derived=dict(operation='subtract',current=value,change=_count(change))),
            _quoted(_period(year, month), value_match[1], value_match)])

    if re.search(r'^Työttömyysaste\b', title, re.I):
        if any((low,high) != ('15','74') for low,high in re.findall(r'(\d{2})[–-](\d{2})',title)):
            raise NoChart('Otsikon ikäryhmä ei vastaa 15–74-vuotiaiden lähdelukua')
        monthly = _one(rf'^Tilastokeskuksen työvoimatutkimuksen mukaan 15[–-]74-vuotiaita '
                       rf'työllisiä oli vuoden (20\d\d) ({MONTH}) ',lead)
        if monthly:
            year=int(monthly[1]);mo=monthly[2];month=month_number(mo)
            rate=_one(rf'15[–-]74-vuotiaiden kausitasoittamaton työttömyysaste, eli '
                      rf'työttömien osuus työvoimasta, oli {mo} ({NUMBER}) %, kun se '
                      rf'vuotta aiemmin oli ({NUMBER}) %\.',source)
            if not rate:raise NoChart('15–74-vuotiaiden raaka työttömyysasteen vuosivertailu puuttuu')
            _check(title,rate[1],r'^Työttömyysaste\b',year,month,
                   decline=decimal(rate[1])<decimal(rate[2]))
            _direction(title,rate[2],rate[1])
            if any(not 0<=decimal(rate[i])<=100 for i in [1,2]):raise NoChart('Virheellinen työttömyysaste')
            return _series('unemployment-month-v1','Työttömyysaste (15–74 v.)',
                'Suomi · 15–74-vuotiaiden työvoima · kausitasoittamaton',
                f'{_period(year-1,month)} ja {_period(year,month)}','%',[
                _quoted(_period(year-1,month),rate[2],rate),_quoted(_period(year,month),rate[1],rate)])
        q = _one(rf'^Tilastokeskuksen työvoimatutkimuksen mukaan 15[–-]74-vuotiaita työllisiä '
                 rf'oli vuoden (20\d\d) (kolmannella) vuosineljänneksellä', lead)
        if q:
            year = int(q[1]);m = _one(rf'Vuoden {year} kolmannen vuosineljänneksen työttömyysaste '
                rf'oli ({NUMBER}) %, kun se vuotta aiemmin oli ({NUMBER}) %\.',source)
            if not m:raise NoChart('Työttömyysasteen vuosivertailu puuttuu')
            _check(title, m[1], r'^Työttömyysaste\b', year, decline=decimal(m[1])<decimal(m[2]))
            _quarter_title(title,3)
            _direction(title, m[2], m[1])
            if any(not 0<=decimal(m[i])<=100 for i in [1,2]):raise NoChart('Virheellinen työttömyysaste')
            return _series('unemployment-quarter-v1', 'Työttömyysaste (15–74 v.)',
                'Suomi · 15–74-vuotiaiden työvoima · kausitasoittamaton',
                f'heinä–syyskuu {year-1} ja {year}', '%', [
                _quoted(f'heinä–syyskuu {year-1}',m[2],m), _quoted(f'heinä–syyskuu {year}',m[1],m)])
    m = _one(rf'^Tilastokeskuksen mukaan rakennusyritysten työpäiväkorjattu liikevaihto '
             rf'kasvoi vuoden (20\d\d) ({MONTH}) ({NUMBER}) % vuodentakaiseen verrattuna\. '
             rf'Myynnin määrä, josta hintojen muutosten vaikutus on poistettu, kasvoi ({NUMBER}) %\.', lead)
    if m:
        year, mo, value, volume = m.groups(); year = int(year); month = month_number(mo)
        _check(title, value, r'^Rakentamisen liikevaihto', year, month)
        return _series('construction-trade-v1','Rakentamisen vuosimuutos',
            'Suomi · rakennusyritykset · työpäiväkorjattu',_period(year,month),'%',[
            _quoted('Liikevaihto',value,m),_quoted('Myynnin määrä',volume,m)])

    m = _one(rf'^Tilastokeskuksen mukaan palvelualojen työpäiväkorjattu liikevaihto nousi '
             rf'vuoden (20\d\d) ({MONTH}) ({NUMBER}) % vuoden (20\d\d) ([a-zäö]+)\. '
             rf'Palvelutuotanto eli volyymi, josta hintojen muutosten vaikutus on poistettu, '
             rf'nousi vastaavasti ({NUMBER}) %\.',lead)
    if m:
        year, mo, value, py, pmo, volume = m.groups(); year=int(year); month=month_number(mo)
        if int(py)!=year-1 or pmo!=MONTHS[month-1]+'sta':raise NoChart('Palvelualojen vertailujakso on epäselvä')
        _check(title,value,r'^Palvelualojen liikevaihto',year,month)
        return _series('services-trade-v1','Palvelualojen vuosimuutos',
            'Suomi · palvelualat ilman kauppaa · työpäiväkorjattu',_period(year,month),'%',[
            _quoted('Liikevaihto',value,m),_quoted('Tuotannon määrä',volume,m)])

    m = _one(rf'^Tilastokeskuksen mukaan palveluiden viennin arvo vuoden (20\d\d) '
             rf'(kolmannella) neljänneksellä kasvoi ({NUMBER}) % edellisvuoden vastaavaan '
             rf'neljännekseen verrattuna\. Palveluiden tuonnin arvo kasvoi samalla ajanjaksolla '
             rf'({NUMBER}) %\.',lead)
    if m:
        year, quarter, value, imports = m.groups(); year=int(year)
        _check(title,value,r'^Palveluiden vienti',year)
        _quarter_title(title,3)
        return _series('services-foreign-trade-v1','Palveluiden ulkomaankauppa',
            'Suomi · palveluiden arvon vuosimuutos',f'heinä–syyskuu {year}','%',[
            _quoted('Vienti',value,m),_quoted('Tuonti',imports,m)])

    m = _one(rf'^Tilastokeskuksen ennakkotietojen mukaan vanhojen osakeasuntojen hinnat '
             rf'laskivat koko maassa ({NUMBER}) % ({MONTH}) (20\d\d) verrattuna vuotta aiempaan\.',lead)
    if m:
        value,mo,year=m.groups();year=int(year);month=month_number(mo)
        _check(title,value,r'^Vanhojen (?:osake)?asuntojen hintojen',year,month,decline=True)
        split=_one(rf'Vanhojen osakeasuntojen hinnat laskivat {mo} {year} kuudessa suurimmassa '
                   rf'kaupungissa ({NUMBER}) % ja suurten kaupunkien ulkopuolella ({NUMBER}) % '
                   rf'verrattuna vuotta aiempaan\.',source)
        if not split:raise NoChart('Asuntohintojen saman jakson alaryhmät puuttuvat')
        points=[]
        for label,number,span in [('Koko maa',value,m),('Kuusi suurinta kaupunkia',split[1],split),
                                   ('Muu Suomi',split[2],split)]:
            points.append(_point(label,fi(-decimal(number)),span.group(),
                                 derived=dict(operation='negate',current=number)))
        return _series('house-prices-v1','Vanhojen osakeasuntojen hinnat',
            'Suomi · hintojen vuosimuutos (ennakko)',_period(year,month),'%',points)

    # A revised quarterly growth rate is comparable to another quarter's growth
    # rate. Never derive GDP levels from a growth percentage or plot revisions as
    # separate periods. This wording identifies BOTH actual quarterly changes.
    if re.search(r'\bbkt\b|bruttokansantuote',title,re.I):
        year_match=_one(r'^Tilastokeskuksen mukaan kotitalouksien säästäminen pysyi '
            r'tavanomaista korkeammalla tasolla vuoden (20\d\d) toisella neljänneksellä\.',lead)
        if year_match:
            year=int(year_match[1])
            m=_one(rf'Bruttokansantuote kasvoi ({NUMBER}) % toisella neljänneksellä\. '
                rf'Luvussa on pientä tarkentumista elokuun julkaisuun \(({NUMBER}) % elokuussa\)\. '
                rf'Ensimmäisen neljänneksen tiedot tarkentuivat ({NUMBER}) prosenttiin '
                rf'edellisestä neljänneksestä \(({NUMBER}) % elokuussa\)\.',source)
            if not m:raise NoChart('BKT:n kaksi vertailukelpoista neljännestä puuttuvat')
            _check(title,m[1],r'\bbkt\b|bruttokansantuote',year)
            _quarter_title(title,2)
            return _series('gdp-quarter-v1','Bruttokansantuotteen kasvu',
                'Suomi · kausitasoitettu volyymi · neljännesmuutos',f'tammi–kesäkuu {year}','%',[
                _quoted(f'tammi–maaliskuu {year}',m[3],m),_quoted(f'huhti–kesäkuu {year}',m[1],m)])
    return None


def render_new(data):
    """New series have their own population-visible raster, leaving v1 untouched."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    from .statfi_charts import FONT, FONT_BOLD, CREDIT
    im = Image.new('RGB', (1200, 630), '#ffffff'); draw = ImageDraw.Draw(im); navy = (8,40,103)
    def font(n, bold=False):return ImageFont.truetype(FONT_BOLD if bold else FONT,n)
    def lines(text, size, width, bold=False):
        result=[]; line=''
        for word in text.split():
            candidate=(line+' '+word).strip()
            if draw.textlength(candidate,font=font(size,bold))>width:
                if not line:raise NoChart('Uuden kuvion sana ei mahdu')
                result.append(line);line=word
            else:line=candidate
        return result+[line]
    def write(x,y,text,size,bold=False):draw.text((x,y),text,font=font(size,bold),fill=navy)
    for key,y,size,step,bold in [('measure',20,44,52,True),('group',132,27,32,False),('period',205,30,36,False)]:
        parts=lines(data[key],size,1100,bold)
        if len(parts)>(1 if key=='period' else 2):raise NoChart('Uuden kuvion tunniste ei mahdu')
        for j,line in enumerate(parts):write(50,y+j*step,line,size,bold)
    values=[float(p['value']) for p in data['points']]
    if not 2 <= len(values) <= 3:raise NoChart('Uuden kuvion pisteiden määrä ei ole tuettu')
    signed=min(values)<0; origin=750 if signed else 530; extent=205 if signed else 425
    maximum=max(abs(v) for v in values)*1.12 or 1
    draw.line((origin,258,origin,545),fill=navy,width=2);write(origin-8,548,'0',24)
    for i,p in enumerate(data['points']):
        y=270+i*92; labels=lines(p['label'],30,455)
        if len(labels)>2:raise NoChart('Uuden kuvion ryhmä ei mahdu')
        for j,line in enumerate(labels):write(50,y+j*36,line,30)
        end=origin+int(float(p['value'])/maximum*extent)
        if end!=origin:draw.rectangle((min(origin,end),y+5,max(origin,end),y+43),fill=navy)
        number=shown(p['value'])
        if draw.textlength(number,font=font(30,True))>185:raise NoChart('Uuden kuvion luku ei mahdu')
        write(990,y,number,30,True);write(990,y+36,data['unit'],22)
    write(50,586,CREDIT,30)
    buf=io.BytesIO();im.save(buf,format='JPEG',quality=95,subsampling=0);return buf.getvalue()


def policy_digest():
    """Bind the new grammar and raster implementation without changing v1 IDs."""
    import hashlib
    from pathlib import Path
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
