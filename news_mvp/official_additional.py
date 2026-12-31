"""Exact captured institutional article and rights parsing for official intake."""
import html
import json
import re
from difflib import SequenceMatcher
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from .official import Page
from .official import MAX_ARTICLE_CHARS

def policy():
 from .official import policy as current_policy
 return current_policy()
def parse(raw,select):
 p=Page(select);p.feed(raw.decode('utf-8'));return p
class Meta(Page):
 def __init__(self):super().__init__(lambda t,a:False);self.values={};self.canonicals=[]
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if t=='link' and a.get('rel')=='canonical':self.canonicals.append(a.get('href'))
  if t=='meta':self.values.setdefault(a.get('property',a.get('name')),[]).append(a.get('content',''))
  super().handle_starttag(t,attrs)
 def one(self,k):
  values=self.values.get(k,[])
  if len(values)!=1:raise ValueError('Missing/ambiguous metadata: '+k)
  return values[0]
def canonical(url,provider):
 # ECB's doubled separator is an explicit observed URL contract, never repaired.
 if not re.fullmatch(policy()['providers'][provider]['article_pattern'],url):raise ValueError('Unapproved article URL')
 return url
STTINFO_GRANT = ('STT Infossa julkaistu materiaali on vapaasti julkaistavissa, '
                 'ellei toisin mainita.')
EPRESSI_BASIS = ('owner-approved 2026-10-22: press releases distributed via '
                 'ePressi to media for publication')


def rights_text(raw,provider):
 if provider=='epressi':
  if raw!=EPRESSI_BASIS.encode('utf-8'):
   raise ValueError('Missing exact owner-approved ePressi publication basis')
  return EPRESSI_BASIS
 if provider=='sttinfo':
  text=(raw.decode('utf-8') if raw==STTINFO_GRANT.encode('utf-8')
        else parse(raw,lambda t,a:t=='body').text())
  if text.count(STTINFO_GRANT)!=1:raise ValueError('Missing exact STT Info reuse grant')
  return STTINFO_GRANT
 if provider.startswith('poliisi-'):
  text=parse(raw,lambda t,a:t=='body').text()
  start='Tekijänoikeudet tekstiin, kuviin ja muuhun sisältöön'
  end='Henkilötietojen käsittely'
  if text.count(start)!=1 or end not in text:raise ValueError('Missing exact Police reuse terms')
  return text[text.index(start):text.index(end,text.index(start))]
 if provider=='ec-press':
  text=parse(raw,lambda t,a:t=='main').text()
  start='Copyright notice';end='Related links'
  if text.count(start)!=1 or end not in text:raise ValueError('Missing exact Commission reuse terms')
  return text[text.index(start):text.index(end,text.index(start))]
 if provider=='espoo':
  text=parse(raw,lambda t,a:t=='main').text() or parse(raw,lambda t,a:t=='body').text()
  start='Oikeudet';end='Vastuukysymykset'
  if text.count(start)!=1 or end not in text:raise ValueError('Missing exact Espoo reuse terms')
  section=text[text.index(start):text.index(end,text.index(start))]
  if 'Lehdistötiedotteet, uutiset ja muu julkiseksi tarkoitettu materiaali on vapaata julkaistavaksi.' not in section:
   raise ValueError('Espoo news publication grant missing')
  return section
 if provider=='valtioneuvosto':
  # Exact reuse grant, captured verbatim: text reuse and linking permitted in good-faith
  # contexts with source attribution; commercial use requires a separate agreement. Perttu
  # approved adding this source on the non-commercial basis (2026-09-16). Pinning the text
  # means a change to these terms fails closed rather than silently continuing.
  text=parse(raw,lambda t,a:t=='body').text()
  start='Tekijänoikeudet';end='Tietosuoja ja henkilötietojen käsittely'
  if text.count(start)!=1 or end not in text:raise ValueError('Missing exact Valtioneuvosto reuse terms')
  return text[text.index(start):text.index(end,text.index(start))]
 if provider in ('kuopio','vantaa'):
  # Municipal open-data terms, captured verbatim from the publisher's own licence page.
  # Kuopio grants worldwide free irrevocable reuse for commercial and non-commercial
  # purposes over "tekstejä" (texts). Vantaa is covered by HRI (Espoo/Helsinki/Vantaa/
  # Kauniainen), which grants CC BY 4.0 for both non-commercial and commercial use.
  # Pinning the exact text means a licence change fails closed instead of silently
  # continuing on stale permission.
  text=parse(raw,lambda t,a:t=='main').text() or parse(raw,lambda t,a:t=='body').text()
  if provider=='kuopio':
   # Kuopio publishes its licence only as a PDF, so the intake pins the document by file
   # hash instead; this branch is a defensive fallback if an HTML version is ever added.
   start='Kuopion kaupungin avoimen datan käyttöehdot';end='Sovellettava laki'
  else:
   # HRI's terms page: pin the section that actually grants reuse and names its scope.
   start='Käyttöoikeus';end='Palvelun tuottajat'
  if text.count(start)<1 or end not in text:raise ValueError('Missing exact municipal reuse terms')
  return text[text.index(start):text.index(end,text.index(start))]
 if provider=='oulu':
  # ouka.fi/kayttoehdot resolves to the city's Avoin data terms: Nimeä (CC BY 4.0),
  # including commercial use, with attribution. Pinned verbatim; a terms change fails closed.
  text=parse(raw,lambda t,a:t=='main').text() or parse(raw,lambda t,a:t=='body').text()
  start='Oulun kaupungin julkaiseman avoimen datan käyttö edellyttää Nimeä-lisenssin noudattamista'
  end='Lisätietoja'
  if text.count(start)!=1 or end not in text:raise ValueError('Missing exact municipal reuse terms')
  return text[text.index(start):text.index(end,text.index(start))]
 text=parse(raw,lambda t,a:t=='main').text()
 if provider=='ecb':
  start='Copyright\nCopyright ©';end='\nUse of name and logos'
 else:
  start='Kuntaliitolla on tekijänoikeudet';end='\nKuntaliiton asiantuntijat'
 if text.count(start)!=1 or end not in text:raise ValueError('Missing exact rights section')
 return text[text.index(start):text.index(end,text.index(start))]
def _ec_press_fields(raw,url):
 try:data=json.loads(raw)
 except (TypeError,ValueError) as error:raise ValueError('Invalid Commission article JSON') from error
 match=re.fullmatch(r'https://ec\.europa\.eu/commission/presscorner/detail/fi/([a-z]+)_(\d{2})_(\d+)',url)
 expected=f'{match.group(1).upper()}/{match.group(2)}/{match.group(3)}' if match else None
 resource=data.get('docuLanguageResource') if isinstance(data,dict) else None
 if (not expected or data.get('refCd')!=expected or not isinstance(resource,dict)
     or resource.get('language')!='FI'):
  raise ValueError('Commission article identity mismatch')
 title=resource.get('title')
 body=parse(str(resource.get('htmlContent','')).encode(),lambda t,a:True).text()
 published=data.get('publishDate')
 try:
  if datetime.fromisoformat(published).date()!=datetime.fromisoformat(data.get('eventDate')).date():
   raise ValueError('Commission publication date disagreement')
 except (TypeError,ValueError) as error:raise ValueError('Missing Commission publication date') from error
 if (not title or len(body)<200 or len(body)>MAX_ARTICLE_CHARS
     or re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|copyright|©',body,re.I)):
  raise ValueError('Missing text or third-party/restricted rights')
 return {'id':'A','title':title,'published_at':published,'text':body}

_TITLE_TRANSLATION=str.maketrans({
 '\u00ad':'',
 '\u200b':'',
 '\ufeff':'',
 '\u2010':'-',
 '\u2011':'-',
 '\u2012':'-',
 '\u2013':'-',
 '\u2014':'-',
 '\u2212':'-',
 '\u2018':"'",
 '\u2019':"'",
 '\u201a':"'",
 '\u2032':"'",
 '\u201c':'"',
 '\u201d':'"',
 '\u201e':'"',
})


def _normalize_title(value):
 """Normalize benign typographic/whitespace title variants for comparison only."""
 if not isinstance(value,str):return ''
 return ' '.join(value.translate(_TITLE_TRANSLATION).split())


def _espoo_fields(raw,url):
 page=Meta();page.feed(raw.decode())
 title=re.sub(r'\s*\|\s*Espoon kaupunki\s*$','',page.one('og:title')).strip()
 heading=parse(raw,lambda t,a:t=='h1').text()
 match=re.search(rb'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',raw,re.S)
 if not match:raise ValueError('Missing Espoo article data')
 try:data=json.loads(match.group(1))
 except (TypeError,ValueError) as error:raise ValueError('Invalid Espoo article data') from error
 path=url.removeprefix('https://www.espoo.fi')
 found=[]
 def visit(value):
  if isinstance(value,dict):
   if isinstance(value.get('meta'),dict) and value['meta'].get('path')==path:
    found.append(value)
   for child in value.values():visit(child)
  elif isinstance(value,list):
   for child in value:visit(child)
 visit(data)
 if len(found)!=1:raise ValueError('Missing or ambiguous Espoo article identity')
 news=found[0]
 norm_title=_normalize_title(title)
 norm_news=_normalize_title(news.get('title'))
 norm_heading=_normalize_title(heading)
 if (not norm_title or norm_news!=norm_title or
     (norm_heading!=norm_title and not norm_heading.endswith(norm_title))):
  raise ValueError('Article title mismatch/ambiguity')
 parts=[news.get('lead','')]
 for component in news.get('content',[]):
  if not isinstance(component,dict) or component.get('type')!='TextParagraph':continue
  for section in component.get('text',{}).get('structured',[]):
   if section.get('heading'):parts.append(section['heading'])
   parts.append(parse(str(section.get('htmlContent','')).encode(),lambda t,a:True).text())
 body='\n'.join(part.strip() for part in parts if isinstance(part,str) and part.strip())
 try:published=datetime.fromtimestamp(news['meta']['publishedTime'],timezone.utc).isoformat()
 except (KeyError,TypeError,ValueError,OverflowError) as error:raise ValueError('Missing Espoo publication date') from error
 day=datetime.fromisoformat(published)
 if f'/{day:%Y/%m}/' not in url:raise ValueError('URL date mismatch')
 if len(body)<200 or len(body)>MAX_ARTICLE_CHARS:raise ValueError('Missing substantive article text')
 return {'id':'A','title':title,'published_at':published,'text':body}

def press_wire_title_key(value):
 return ' '.join(re.findall(r'[a-z0-9åäö]+',value.casefold()))


def press_wire_non_news(title):
 value=' '.join(title.casefold().split())
 if 'nostot medialle' in value:return 'non-news: Nostot medialle'
 if re.search(r'\b(?:media|lehdistö)kutsu\b|\blehdistö(?:\s*-?\s*ja\s*info)?(?:-|\s*)tilaisuus\b|\bkutsu\s*:',value):
  return 'non-news: media invitation'
 if (re.search(r'\b(?:rekrytointi|rekry|työpaikat?|avoimet työpaikat)\b',value) or
     re.search(r'\bhaemme\b.*\b(?:johtajaa|päällikköä|asiantuntijaa|työntekijää|tekijää)\b',value)):
  return 'non-news: recruitment or job ad'
 if (re.search(r'\b(?:apurah\w*|stipend\w*|palkin(?:to|no)\w*)\b',value)
     and re.search(r'\b(?:hae|hakea|haettav\w*|haku\w*|ehdota\w*|ehdotuks\w*)\b',value)):
  return 'non-news: award or stipend call'
 if re.search(r'\betsinnässä\b.*\bvuoden\b.*\b(?:ehdota\w*|ehdotuks\w*)\b',value):
  return 'non-news: award or stipend call'
 if re.search(r'\b(?:nimitetty|nimitys|valittu|aloittaa)\b.*\b(?:\w*johtaja\w*|\w*päällikkö\w*|virkaan|virkamieheksi)\b',value):
  return 'non-news: appointment of a single official'
 if re.search(r'\b\w*(?:johtajaksi|päälliköksi)\b\s*$',value):
  return 'non-news: appointment of a single official'
 if (re.search(r'\b\w*(?:näyttely|konsertti|festivaali|teatteriesitys)\w*\b',value) or
     re.search(r'\b(?:taide\w*|museo\w*|galleria\w*).{0,40}\bavajais\w*\b',value)):
  return 'non-news: exhibition or art event'
 return None


_REGIONAL_COUNCIL_SWEDISH={
 'etelä-karjalan liitto':'södra karelens förbund',
 'etelä-pohjanmaan liitto':'södra österbottens förbund',
 'etelä-savon maakuntaliitto':'södra savolax landskapsförbund',
 'kainuun liitto':'kajanalands förbund',
 'kanta-hämeen liitto':'egentliga tavastlands förbund',
 'keski-pohjanmaan liitto':'mellersta österbottens förbund',
 'keski-suomen liitto':'mellersta finlands förbund',
 'kymenlaakson liitto':'kymmenedalens förbund',
 'lapin liitto':'lapplands förbund',
 'pirkanmaan liitto':'birkalands förbund',
 'pohjanmaan liitto':'österbottens förbund',
 'pohjois-karjalan maakuntaliitto':'norra karelens landskapsförbund',
 'pohjois-pohjanmaan liitto':'norra österbottens förbund',
 'pohjois-savon liitto':'norra savolax förbund',
 'päijät-hämeen liitto':'päijänne-tavastlands förbund',
 'satakuntaliitto':'satakuntaförbundet',
 'uudenmaan liitto':'nylands förbund',
 'varsinais-suomen liitto':'egentliga finlands förbund',
}


_OFFICIAL_AGENCY_ACRONYMS=frozenset({
 'rise','thl','kela','fpa','traficom','tukes','gtk','luke','syke',
 'kkv','oph','migri','mml','dvv','ttl','fiva','fimea','stuk','lvv',
 'stm','tem','vm','om','okm','mmm','ym','um','sm','plm','vnk','lvm',
})

_BILINGUAL_STATE_AGENCIES={
 'rikosseuraamuslaitos':'brottspåföljdsmyndigheten',
 'poliisihallitus':'polisstyrelsen',
 'verohallinto':'skatteförvaltningen',
 'kansaneläkelaitos':'folkpensionsanstalten',
 'kela':'fpa',
 'tilastokeskus':'statistikcentralen',
 'ilmatieteen laitos':'meteorologiska institutet',
 'ruokavirasto':'livsmedelsverket',
 'liikenne- ja viestintävirasto':'transport- och kommunikationsverket',
 'tulli':'tullen',
 'valtiokonttori':'statskontoret',
 'luonnonvarakeskus':'naturresursinstitutet',
 'suomen ympäristökeskus':'finlands miljöcentral',
 'ympäristökeskus':'finlands miljöcentral',
 'turvallisuus- ja kemikaalivirasto':'säkerhets- och kemikalieverket',
 'tukes':'säkerhets- och kemikalieverket',
 'kilpailu- ja kuluttajavirasto':'konkurrens- och konsumentverket',
 'opetushallitus':'utbildningsstyrelsen',
 'maahanmuuttovirasto':'migrationsverket',
 'maanmittauslaitos':'lantmäteriverket',
 'digi- ja väestötietovirasto':'myndigheten för digitalisering och befolkningsdata',
 'terveyden ja hyvinvoinnin laitos':'institutet för hälsa och välfärd',
 'lupa- ja valvontavirasto':'tillstånds- och tillsynsverket',
 'väylävirasto':'trafikledsverket',
 'finanssivalvonta':'finansinspektionen',
 'geologian tutkimuskeskus':'geologiska forskningscentralen',
 'työterveyslaitos':'arbetshälsoinstitutet',
 'säteilyturvakeskus':'strålsäkerhetscentralen',
 'energiavirasto':'energimyndigheten',
 'hätäkeskuslaitos':'nödcentralsverket',
 'rajavartiolaitos':'gränsbevakningsväsendet',
 'puolustusvoimat':'försvarsmakten',
 'ulosottolaitos':'utsökningsverket',
 'syyttäjälaitos':'åklagarmyndigheten',
 'tuomioistuinvirasto':'domstolsverket',
 'eduskunta':'riksdagen',
 'valtioneuvoston kanslia':'statsrådets kansli',
 'ulkoministeriö':'utrikesministeriet',
 'oikeusministeriö':'justitieministeriet',
 'sisäministeriö':'inrikesministeriet',
 'puolustusministeriö':'försvarsministeriet',
 'valtiovarainministeriö':'finansministeriet',
 'opetus- ja kulttuuriministeriö':'undervisnings- och kulturministeriet',
 'maa- ja metsätalousministeriö':'jord- och skogsbruksministeriet',
 'liikenne- ja viestintäministeriö':'kommunikationsministeriet',
 'työ- ja elinkeinoministeriö':'arbets- och näringsministeriet',
 'sosiaali- ja terveysministeriö':'social- och hälsovårdsministeriet',
 'ympäristöministeriö':'miljöministeriet',
}

_ELINVOIMAKESKUS_SWEDISH={
 'elinvoimakeskukset':'livskraftscentralerna',
 'etelä-suomen elinvoimakeskus':'södra finlands livskraftscentral',
 'lounais-suomen elinvoimakeskus':'sydvästra finlands livskraftscentral',
 'sisä-suomen elinvoimakeskus':'inre finlands livskraftscentral',
 'kaakkois-suomen elinvoimakeskus':'sydöstra finlands livskraftscentral',
 'itä-suomen elinvoimakeskus':'östra finlands livskraftscentral',
 'länsi-suomen elinvoimakeskus':'västra finlands livskraftscentral',
 'pohjois-suomen elinvoimakeskus':'norra finlands livskraftscentral',
 'lapin elinvoimakeskus':'lapplands livskraftscentral',
 'keski-suomen elinvoimakeskus':'mellersta finlands livskraftscentral',
 'pirkanmaan elinvoimakeskus':'birkalands livskraftscentral',
 'uudenmaan elinvoimakeskus':'nylands livskraftscentral',
 'varsinais-suomen elinvoimakeskus':'egentliga finlands livskraftscentral',
 'pohjois-pohjanmaan elinvoimakeskus':'norra österbottens livskraftscentral',
 'pohjois-savon elinvoimakeskus':'norra savolax livskraftscentral',
 'etelä-savon elinvoimakeskus':'södra savolax livskraftscentral',
 'pohjois-karjalan elinvoimakeskus':'norra karelens livskraftscentral',
 'etelä-pohjanmaan elinvoimakeskus':'södra österbottens livskraftscentral',
 'pohjanmaan elinvoimakeskus':'österbottens livskraftscentral',
 'kainuun elinvoimakeskus':'kajanalands livskraftscentral',
 'satakunnan elinvoimakeskus':'satakunta livskraftscentral',
 'hämeen elinvoimakeskus':'tavastlands livskraftscentral',
 'kanta-hämeen elinvoimakeskus':'egentliga tavastlands livskraftscentral',
 'päijät-hämeen elinvoimakeskus':'päijänne-tavastlands livskraftscentral',
 'etelä-karjalan elinvoimakeskus':'södra karelens livskraftscentral',
 'kymenlaakson elinvoimakeskus':'kymmenedalens livskraftscentral',
 'keski-pohjanmaan elinvoimakeskus':'mellersta österbottens livskraftscentral',
}
_ELINVOIMAKESKUS_SWEDISH_VALUES=frozenset(_ELINVOIMAKESKUS_SWEDISH.values())


def _bilingual_regional_council(folded,councils):
 parts=[part.strip() for part in re.split(r'\s+[–—-]\s+|\s*/\s*',folded) if part.strip()]
 if len(parts)!=2:return False
 first,second=parts
 return ((first in councils and _REGIONAL_COUNCIL_SWEDISH.get(first)==second) or
         (second in councils and _REGIONAL_COUNCIL_SWEDISH.get(second)==first))


def _strip_official_acronym(part):
 match=re.fullmatch(r'(.+?)\s*\(([^()]+)\)',part)
 if match and match.group(2).strip() in _OFFICIAL_AGENCY_ACRONYMS:
  return match.group(1).strip()
 head,sep,tail=part.rpartition(' ')
 if sep and tail in _OFFICIAL_AGENCY_ACRONYMS:
  return head.strip()
 return part


def _verified_state_agency(folded):
 if _strip_official_acronym(folded) in _BILINGUAL_STATE_AGENCIES:
  return True
 parts=[part.strip() for part in re.split(r'\s+[–—-]\s+|\s*/\s*',folded) if part.strip()]
 if len(parts)!=2:return False
 first,second=_strip_official_acronym(parts[0]),_strip_official_acronym(parts[1])
 return (_BILINGUAL_STATE_AGENCIES.get(first)==second or
         _BILINGUAL_STATE_AGENCIES.get(second)==first)


def _is_elinvoimakeskus(folded):
 if folded in _ELINVOIMAKESKUS_SWEDISH or folded in _ELINVOIMAKESKUS_SWEDISH_VALUES:
  return True
 parts=[part.strip() for part in re.split(r'\s+[–—-]\s+|\s*/\s*',folded) if part.strip()]
 if len(parts)!=2:return False
 first,second=parts
 return (_ELINVOIMAKESKUS_SWEDISH.get(first)==second or
         _ELINVOIMAKESKUS_SWEDISH.get(second)==first)


def sports_federation(name):
 """Only exact observed names, only when the caller identifies ePressi."""
 names=policy()['providers']['epressi'].get('sports_federations',[])
 return ' '.join(name.casefold().split()) in {n.casefold() for n in names}


def sports_news_rejection(title,body):
 """Conservative sports news gate; a national publisher alone is insufficient."""
 text=title+'\n'+body
 if (re.search(r'tavoitteena|jahtaa|tavoitellaan|edessä|\b(?:alkaa|jatkuu|uidaan)\b',title,re.I)
     and not re.search(r'valitt\w*|valin(?:nat|ta)|nimennyt joukkueen',body,re.I)):
  return 'sports: competition preview'
 for pattern,reason in (
     (r'uutiskirje|seuratiedote', 'club newsletter'),
     (r'mediakutsu|lehdistökutsu|tapahtumakutsu|tervetuloa|osta\w* lip\w*|lipunmyyn\w*|'
      r'ilmoittaudu|ilmoittautuminen|kurssi\w*|koulutustarjon\w*', 'invitation or sales'),
     (r'sponsor\w*|kumppan\w*|yhteistyösopimu\w*|yhteistyökumppan\w*', 'sponsor or partner announcement'),
     (r'varainhankin\w*|lahjoit\w*|rahankerä\w*|jäsenhankin\w*|liity jäseneksi', 'membership or fundraising'),
     (r'syntymäaika|kotiosoite|puhelinnumero|sairau\w*|diagnoos\w*|koulunkäyn\w*|'
      r'vanhempien nimet|perhe-elämä', 'athlete personal data beyond results')):
  if re.search(pattern,text,re.I):return 'sports: '+reason
 # Require an accomplished result, national-team selection, competition award or
 # adopted federation decision. Previews and small local meetings fail closed.
 scope=re.search(r'Suomen ennäty\w*|suomenennäty\w*|\bSE-aika|\bSM[- ]|'
                 r'maailman\w*|Euroop\w*|\b[ME]M[- ]|olympia\w*|universiad\w*|maajoukkue\w*',text,re.I)
 decision=(re.search(r'hyväksyi|päätti|vahvisti',title,re.I) and
           re.search(r'kaikkia.{0,30}kilpail|kansallisi|valinta(?:peruste|kriteeri)',body,re.I))
 scope=scope or decision
 outcome=re.search(r'ennäty\w*|voittoon|voitti|palkintokorok\w*|sijoittui|'
                   r'valin(?:nat|ta)|valitt\w*|palkitt\w*|palkinnon|hyväksyi|päätti|vahvisti|'
                   r'neljänneksi|kymmenenneksi|\bneljäs\b|(?:super)?finaaliin',title,re.I)
 if not outcome and re.search(r'kisoihin|joukkue',title,re.I):
  outcome=re.search(r'valitt\w*|valin(?:nat|ta)|nimennyt joukkueen',body,re.I)
 if not scope or not outcome:return 'sports: no completed result or broad federation decision'
 return None


def press_wire_publisher_allowed(name,spec=None,*,provider=None,text=None):
 """Return the deterministic public-body decision before any permissive rule.

 ePressi has no issuer IDs: a name no rule knows is judged by the release's own contacts.
 """
 from . import press_issuers
 folded=' '.join(name.casefold().split())
 party=(r'puolue|\bsdp\b|kokoomu|perussuomalai|\bkeskusta\b|vihreät|'
        r'vasemmistoliitto|\brkp\b|\bsfp\b|\bkd\b|liike nyt')
 if re.search(party,folded):return False,'political party or politician feed'
 if re.search(r'\b(?:oyj?|ab)\b',folded):return False,'company'
 if provider=='epressi' and sports_federation(name):
  return True,'verified national sports federation'
 if provider=='epressi' and name in press_issuers.HELD:return False,'unknown publisher'
 if provider=='epressi' and name in press_issuers.REVIEWED:return True,'reviewed public body'
 if provider!='epressi':
  # Bodies whose names do not say what they are (HSY, HSL, HUS, courts with bilingual names).
  from .source_policy import BRANDED_PUBLIC_ISSUERS
  if name in BRANDED_PUBLIC_ISSUERS:return True,'reviewed public body'
 shared=policy().get('press_wire_public_bodies',{})
 explicit={value.casefold() for value in shared.get('allowed_publishers',[])}
 explicit.update(value.casefold() for value in (spec or {}).get('allowed_publishers',[]))
 councils={value.casefold() for value in shared.get('regional_councils',[])}
 if folded in councils or _bilingual_regional_council(folded,councils):
  return True,'regional council'
 if folded == 'oma häme':return True,'wellbeing services county'
 if 'kuntayhtymä' in folded:return True,'joint municipal authority'
 if re.search(r'\b(?:ry|rf)\b|yhdistys|järjestö|liitto|säätiö',folded):
  return False,'association or foundation'
 if folded in explicit:return True,'explicit public-body allowlist'
 if _is_elinvoimakeskus(folded):return True,'regional state agency'
 if _verified_state_agency(folded):return True,'state authority or agency name'
 # A trailing translated abbreviation does not change the Finnish institutional name.
 base=re.sub(r'\s*\([^)]{2,12}\)\s*$','',folded)
 if re.search(r'(?:virasto|laitos|keskus|valvonta)$',base):
  return True,'state authority or agency name'
 if base.endswith('ministeriö'):return True,'ministry'
 if 'hyvinvointialue' in base:return True,'wellbeing services county'
 if re.search(r'\b(?:kaupunki|kunta)\b',base):return True,'city or municipality'
 if 'yliopisto' in base or 'ammattikorkeakoulu' in base:return True,'university'
 if re.search(r'(?:oikeus|tuomioistuin)$',base):return True,'court'
 if base=='eduskunta':return True,'Eduskunta'
 if provider=='epressi' and press_issuers.municipal_office(text):return True,'municipal office'
 return False,'unknown publisher'


def press_wire_restriction(text,now,published):
 folded=' '.join(text.casefold().split())
 for pattern,label in ((r'ei saa julkaista','publication prohibited'),
                       (r'\bembargo\b','embargo'),
                       (r'vain tiedotusvälineiden käyttöön','media-only use'),
                       (r'kaikki oikeudet pidätetään','all rights reserved')):
  if re.search(pattern,folded):return label
 matches=re.finditer(r'julkaisuvapaa(?:na)?(?:\s+(\d{1,2}\.\d{1,2}\.\d{4}))?'
                     r'\s+klo\s+(\d{1,2})[.:](\d{2})',folded)
 local_now=now.astimezone(ZoneInfo('Europe/Helsinki'))
 for match in matches:
  day=(datetime.strptime(match.group(1),'%d.%m.%Y').date() if match.group(1)
       else published.astimezone(ZoneInfo('Europe/Helsinki')).date())
  release=datetime.combine(day,datetime.min.time(),ZoneInfo('Europe/Helsinki')).replace(
      hour=int(match.group(2)),minute=int(match.group(3)))
  if release>local_now:return 'future publication time'
 return None


# 20 Dec 2026: Keski-Suomen pelastuslaitos titles every daily incident summary
# 'Keski-Suomen pelastuslaitos onnettomuustiedote'; after one was published (1 Nov) the
# title check silently dropped every later, different summary. A serial bulletin title
# names the series, not the story, so such releases are de-duplicated by their text.
_GENERIC_BULLETIN=re.compile(r'(?:onnettomuus|tilanne|vaara|media|lehdistö|uutis|liikenne)?tiedote|'
                             r'tehtäväkooste|tilannekatsaus')
_BULLETIN_ISSUER=re.compile(r'pelastuslaitos|poliisi\w*|kaupunki|kunta|hyvinvointialue|'
                            r'\w*laitos|\w*virasto|\w*keskus')


# Korkein hallinto-oikeus names the field of law, not the case: two different zoning rulings of
# 18 and 21 Dec 2026 have the very same title.
_COURT_SERIES=re.compile(r'kho n (?:ennakko|muu )päätös joka koskee .+')


def press_wire_generic_title(value):
 if _COURT_SERIES.fullmatch(press_wire_title_key(value)):return True
 tokens=press_wire_title_key(value).split()
 if not tokens or not _GENERIC_BULLETIN.fullmatch(tokens[-1]) or len(tokens)>7:return False
 if any(re.search(r'\d',token) for token in tokens):return False
 return len(tokens)==1 or any(_BULLETIN_ISSUER.fullmatch(token) for token in tokens[:-1])


def press_wire_body_key(text):
 return ' '.join(re.findall(r'[a-z0-9åäö]+',str(text).casefold()))[:500]


def press_wire_duplicate(title,page,excluded,text=None):
 excluded=set(excluded)
 if any(link.get('href') in excluded or 'url:'+link.get('href','') in excluded
        for link in page.links):return 'duplicate URL/story key'
 if press_wire_generic_title(title):
  if text is None:return None
  body=press_wire_body_key(text)
  bodies=[value[5:] for value in excluded if isinstance(value,str) and value.startswith('body:')]
  if any(body==old or SequenceMatcher(None,body,old).ratio()>=.90 for old in bodies):
   return 'duplicate bulletin text'
  return None
 key=press_wire_title_key(title)
 existing=[value[6:] for value in excluded if isinstance(value,str) and value.startswith('title:')]
 if any(key==old or SequenceMatcher(None,key,old).ratio()>=.90 for old in existing):
  return 'duplicate title similarity'
 return None


# Keep the legacy parser for exact archive reconstruction. New releases also need a verified ID.
_sttinfo_title_key=press_wire_title_key
_sttinfo_non_news=press_wire_non_news


def sttinfo_publisher_allowed(name, issuer_id=None):
 from .source_policy import PUBLIC_ISSUERS
 if issuer_id is None or PUBLIC_ISSUERS.get(issuer_id) != name:
  return False,'unverified public issuer'
 return True,'verified public issuer'


_sttinfo_restriction=press_wire_restriction


# 31 Dec 2026: labels of all 87 reviewed issuers were read (about 12 releases each). Korkein
# hallinto-oikeus files its rulings as 'Päätös'. Invitations and blog columns are not news.
STTINFO_RELEASE_LABELS=('Tiedote','Uutinen','Päätös')
STTINFO_NON_NEWS_LABELS=('Kutsu','Blogi')


def _sttinfo_parts(raw,url,now,*,archive=False):
 spec=policy()['providers']['sttinfo']
 if not re.fullmatch(spec['article_pattern'],url):raise ValueError('Unapproved article URL')
 page=Meta();page.feed(raw.decode('utf-8'))
 if page.one('og:type')!='article':raise ValueError('Not an STT Info release')
 canonical_url=page.one('og:url').replace('&amp;','&')
 if urlsplit(canonical_url)._replace(query='')!=urlsplit(url)._replace(query=''):
  raise ValueError('Canonical article mismatch')
 # Image captions are not release text (the 28 Oct 2026 layout puts a figcaption
 # between the share button and the body).
 lines=parse(re.sub(rb'<figcaption\b.*?</figcaption>',b'',raw,flags=re.S),
             lambda t,a:t=='body').text().splitlines()
 if len(lines)<5:raise ValueError('Missing STT Info release or publisher block')
 title=lines[0].strip()
 header=lines[1].split(' | ')
 if len(header)!=3 or not header[1].strip():
  raise ValueError('Missing exact STT Info publisher header')
 # STT Info replaced the 'Tietoja julkaisijasta' block with 'Lue lisää julkaisijalta
 # <publisher>' on 28 Oct 2026. Accept exactly one of either, bound to the header.
 more='Lue lisää julkaisijalta '+header[1].strip()
 if lines.count('Tietoja julkaisijasta')!=1 and lines.count(more)!=1:
  raise ValueError('Missing STT Info release or publisher block')
 if header[2] in STTINFO_NON_NEWS_LABELS:
  raise ValueError('non-news STT Info item type: '+header[2])
 publisher=header[1].strip()
 meta_title=page.one('og:title')
 # HSY writes hard spaces in headlines ("keitettävä\xa0Pohjois-Espoon"); the page text has plain ones.
 plain=lambda value:' '.join(value.split())
 if (plain(title)!=plain(parse(raw,lambda t,a:t=='h1').text()) or
     plain(meta_title)!=plain(title+' | '+publisher)):
  raise ValueError('STT Info title or publisher mismatch')
 stamp,separator,zone=header[0].rpartition(' ')
 try:
  if not separator or zone not in ('EET','EEST'):raise ValueError
  local=datetime.strptime(stamp,'%d.%m.%Y %H:%M:%S')
 except ValueError as error:raise ValueError('Missing STT Info publication time') from error
 published=local.replace(tzinfo=ZoneInfo('Europe/Helsinki'))
 expected_zone='EEST' if published.dst().total_seconds() else 'EET'
 if zone!=expected_zone:raise ValueError('STT Info timezone mismatch')
 stops=[i for i,line in enumerate(lines[3:],3)
        if line in ('Avainsanat','Liitteet','Linkit','Yhteyshenkilöt',
                    'Tietoja julkaisijasta',more)]
 if not stops:raise ValueError('Missing STT Info article boundary')
 body='\n'.join(lines[3:min(stops)]).strip()
 if len(body)<200 or len(body)>MAX_ARTICLE_CHARS:
  raise ValueError('Missing substantive STT Info release text')
 rejection=press_wire_non_news(title)
 if rejection:raise ValueError(rejection)
 allowed,reason=press_wire_publisher_allowed(publisher,spec)
 if not allowed:raise ValueError(reason+': '+publisher)
 # Other releases listed under 'Lue lisää julkaisijalta' are not this release.
 own=lines[:lines.index(more)] if more in lines else lines
 restriction=press_wire_restriction('\n'.join(own),now,published)
 if restriction:raise ValueError('Restricted STT Info release: '+restriction)
 fields={'id':'A','title':title,'published_at':published.isoformat(),'text':body,
         'publisher':publisher+' / STT Info'}
 if not archive:
  from .source_policy import sttinfo_id, reject_wire
  reject_wire(title + ' ' + body)
  fields['sttinfo_publisher_id']=sttinfo_id(canonical_url, url, publisher)
 # Issuers choose this label themselves: Oma Häme files every release as 'Uutinen'. Last on
 # purpose: only a release we would otherwise read needs its label reviewed. On 31 Dec 2026 a
 # car dealer's 'Artikkeli' was reported as a public body because this ran before the issuer check.
 if header[2] not in STTINFO_RELEASE_LABELS:
  raise ValueError('Unreviewed STT Info item type: %s (%s)'%(header[2],publisher))
 return fields,page,publisher,reason


def _sttinfo_duplicate(title,page,excluded,text=None):
 return press_wire_duplicate(title,page,excluded,text)


class PressWireRejection(ValueError):
 """A rotating press-wire pick that failed after its page was chosen.

 Carries the release URL so the controller can quarantine exactly that release:
 without it the 15-minute rotation re-fetched and re-rejected the same page on
 every tick (STT Info 'Fliiga', 1 Nov 2026).
 """
 def __init__(self,url,error):
  super().__init__(str(error));self.url=url


def _inspect_pick(url,check):
 try:return check()
 except (ValueError,OSError) as error:raise PressWireRejection(url,error) from error


def _feed_lead(item):
 for tag in ('description','{http://purl.org/rss/1.0/modules/content/}encoded'):
  text=' '.join(html.unescape(re.sub(r'<[^>]+>',' ',item.findtext(tag) or '')).split())
  if text:return text[:700]
 return ''


def press_wire_pick(candidates,now):
 """One (url, title, rank) per round. A major event goes first, everything else takes turns.

 24 Dec 2026: with the clock alone choosing, Oma Häme's breach release was one of 25 and was
 never opened in 27 hours. Held, refused and duplicate items leave the pool, so a major item
 cannot block the turn-taking for good.
 """
 from .consequence import wire_rank
 from .wire_memory import turn
 ranked=[(url,title,wire_rank(title,lead)) for url,title,lead in candidates]
 top=max(row[2] for row in ranked)
 pool=[row for row in ranked if row[2]==top]
 # Fifteen-minute rotation means an ineligible head item cannot starve the rest of the feed.
 return pool[turn(now,len(pool))]


def sttinfo_rows(raw,spec,now):
 """Every (url, title, lead, published) of the feed that a round may open."""
 try:items=ET.fromstring(raw).findall('./channel/item')
 except ET.ParseError as error:raise ValueError('Invalid STT Info RSS') from error
 rows=[]
 for item in items[:50]:
  url=item.findtext('link','');title=item.findtext('title','').strip()
  try:
   date=parsedate_to_datetime(item.findtext('pubDate',''))
   if date.tzinfo is None:raise ValueError
   age=(now-date).total_seconds()
  except (TypeError,ValueError):continue
  if (not 0<=age<=48*3600 or
      not re.fullmatch(spec['article_pattern'],url) or press_wire_non_news(title)):
   continue
  rows.append((url,title,_feed_lead(item),date))
 return rows


def _wire_pool(provider,rows,spec,now,excluded,state_dir):
 """The feed's open items plus major ones seen earlier or in another feed of the same wire."""
 from . import wire_memory
 wire_memory.remember(state_dir,provider,rows,now)
 pool={url:(url,title,lead) for url,title,lead,_ in rows
       if url not in excluded and 'url:'+url not in excluded}
 for row in wire_memory.recall(state_dir,provider,spec,now,excluded):pool.setdefault(row[0],row)
 return list(pool.values())


def sttinfo_candidates(raw,spec,now,excluded,response,state_dir=None):
 """Inspect one release: one feed fetch in caller plus one page fetch here."""
 candidates=_wire_pool('sttinfo',sttinfo_rows(raw,spec,now),spec,now,excluded,state_dir)
 if not candidates:return []
 url,feed_title,rank=press_wire_pick(candidates,now)
 def check():
  article=response(url,spec['hosts'])
  fields,page,publisher,reason=_sttinfo_parts(article,url,now)
  if ' '.join(fields['title'].split())!=' '.join(feed_title.split()):
   raise ValueError('STT Info feed/article title mismatch')
  duplicate=_sttinfo_duplicate(feed_title,page,excluded,fields['text'])
  if duplicate:raise ValueError(duplicate)
  return article,publisher,reason
 article,publisher,reason=_inspect_pick(url,check)
 return [{'family':'finnish-official','provider':'sttinfo','url':url,
          '_source_raw':article,'publisher':publisher,'publisher_reason':reason,'_wire_rank':rank}]


def epressi_feed_index(spec,now):
 """Rotate two municipal, one general and one sports feed within the two-fetch cap."""
 from .wire_memory import turn
 indexes=spec.get('indexes',[spec['index']])
 expected=['https://www.epressi.com/tiedotteet/kaupungit-ja-kunnat.rss',
           'https://www.epressi.com/tiedotteet.rss',
           'https://www.epressi.com/tiedotteet/urheilu.rss']
 if indexes!=expected or spec['index']!=expected[0]:
  raise ValueError('Invalid ePressi feed configuration')
 return indexes[(0,0,1,2)[turn(now,4)]]


def wire_watch_index(provider,spec):
 """The feed that carries every release of the wire, whatever its topic."""
 return spec['indexes'][1] if provider=='epressi' else spec['index']


def _epressi_parts(raw,url,now):
 spec=policy()['providers']['epressi']
 if not re.fullmatch(spec['article_pattern'],url):raise ValueError('Unapproved article URL')
 page=Meta();page.feed(raw.decode('utf-8'))
 if page.canonicals!=[url]:raise ValueError('Canonical article mismatch')
 title=page.one('og:title').strip()
 # The release body may carry its own <h1> (e.g. an 'About us' boilerplate heading,
 # 1 Nov 2026); only the page heading before the news-body block names the release.
 head_raw=re.split(rb'<div[^>]*class="[^"]*\bnews-body\b',raw,maxsplit=1)[0]
 heading=parse(head_raw,lambda t,a:t=='h1').text()
 if not title or heading!=title:raise ValueError('ePressi title mismatch')
 publisher=parse(raw,lambda t,a:t=='a' and 'js-customer-name' in a.get('class','').split()).text()
 if not publisher or '\n' in publisher:raise ValueError('Missing exact ePressi publisher')
 body=parse(raw,lambda t,a:t=='div' and 'news-body' in a.get('class','').split()).text()
 if len(body)<200:raise ValueError('Missing substantive ePressi release text')
 if len(body)>MAX_ARTICLE_CHARS:
  raise ValueError('ePressi release text exceeds '+str(MAX_ARTICLE_CHARS)+' characters ('+str(len(body))+')')
 try:published=datetime.fromisoformat(page.one('article:published_time'))
 except (TypeError,ValueError) as error:raise ValueError('Missing ePressi publication time') from error
 if published.tzinfo is None:raise ValueError('Missing ePressi publication timezone')
 rejection=press_wire_non_news(title)
 if rejection:raise ValueError(rejection)
 allowed,reason=press_wire_publisher_allowed(publisher,spec,provider='epressi',text=body)
 if not allowed and reason=='unknown publisher':
  from .press_issuers import unknown
  topics=parse(raw,lambda t,a:t=='a' and '/cms/goto.html?block=2&' in a.get('href','')).parts
  raise ValueError(unknown(publisher,topics))
 if not allowed:raise ValueError(reason+': '+publisher)
 if sports_federation(publisher):
  rejection=sports_news_rejection(title,body)
  if rejection:raise ValueError(rejection)
 restriction=press_wire_restriction('\n'.join((title,body)),now,published)
 if restriction:raise ValueError('Restricted ePressi release: '+restriction)
 return {'id':'A','title':title,'published_at':published.isoformat(),'text':body,
         'publisher':publisher+' / ePressi'},page,publisher,reason


def epressi_rows(raw,spec,now):
 """Every (url, title, lead, published) of the feed that a round may open."""
 try:items=ET.fromstring(raw).findall('./channel/item')
 except ET.ParseError as error:raise ValueError('Invalid ePressi RSS') from error
 rows=[]
 for item in items[:50]:
  url=item.findtext('link','');title=item.findtext('title','').strip()
  categories=[' '.join((node.text or '').casefold().split()) for node in item.findall('category')]
  rejection=press_wire_non_news(title)
  if (rejection is None and 'kulttuuri ja taide' in categories and
      re.search(r'\b(?:saapuu|esiinty\w*|juhlista\w*|karnevaal\w*|tapahtuma\w*)\b',
                title.casefold())):
   rejection='non-news: exhibition or art event'
  try:
   date=parsedate_to_datetime(item.findtext('pubDate',''))
   if date.tzinfo is None:raise ValueError
   age=(now-date).total_seconds()
  except (TypeError,ValueError):continue
  if (not 0<=age<=48*3600 or
      not re.fullmatch(spec['article_pattern'],url) or
      any(re.search(r'p[oö]rssitiedote',category) for category in categories) or
      rejection):
   continue
  rows.append((url,title,_feed_lead(item),date))
 return rows


WIRE_ROWS={'sttinfo':sttinfo_rows,'epressi':epressi_rows}


def epressi_candidates(raw,spec,now,excluded,response,state_dir=None):
 """Inspect one release: one selected feed plus one page fetch per tick."""
 candidates=_wire_pool('epressi',epressi_rows(raw,spec,now),spec,now,excluded,state_dir)
 if not candidates:return []
 url,feed_title,rank=press_wire_pick(candidates,now)
 def check():
  article=response(url,spec['hosts'])
  fields,page,publisher,reason=_epressi_parts(article,url,now)
  if fields['title']!=feed_title:raise ValueError('ePressi feed/article title mismatch')
  duplicate=press_wire_duplicate(feed_title,page,excluded,fields.get('text'))
  if duplicate:raise ValueError(duplicate)
  return article,publisher,reason
 article,publisher,reason=_inspect_pick(url,check)
 return [{'family':'finnish-official','provider':'epressi','url':url,
          '_source_raw':article,'publisher':publisher,'publisher_reason':reason,'_wire_rank':rank}]


def source_fields(raw,provider,url,now=None):
 if provider=='epressi':
  fields,_,_,_=_epressi_parts(raw,url,now or datetime.now(timezone.utc))
  return fields
 if provider=='sttinfo':
  fields,_,_,_=_sttinfo_parts(raw,url,now or datetime.now(timezone.utc))
  return fields
 spec=policy()['providers'][provider];url=canonical(url,provider)
 if provider=='ec-press':return _ec_press_fields(raw,url)
 if provider=='espoo':return _espoo_fields(raw,url)
 meta=Meta();meta.feed(raw.decode())
 if provider=='valtioneuvosto' or provider.startswith('poliisi-'):
  # This portal emits no <link rel=canonical> at all, so og:url is the self-reference and is
  # checked in the provider branch below. Requiring a canonical tag here would reject every
  # valid Valtioneuvosto article.
  if meta.canonicals:raise ValueError('Unexpected canonical tag')
  if canonical(meta.one('og:url'),provider)!=url:raise ValueError('Canonical article mismatch')
 elif provider=='ecb':
  # ECB echoes the path of whichever request filled its page cache, so the same page names
  # itself with '/press', '//press' or '////press' from hour to hour (17-22 Dec 2026).
  # Both tags must agree, and only those leading slashes may differ from the feed URL.
  own=meta.one('og:url')
  if meta.canonicals!=[own] or re.sub(r'(?<=\.eu)/+(?=press/)','//',own)!=url:
   raise ValueError('Canonical article mismatch')
 elif meta.canonicals != [url] or canonical(meta.one('og:url'),provider)!=url:raise ValueError('Canonical article mismatch')
 title=meta.one('og:title');title=title.removesuffix(' | Kuntaliitto.fi').removesuffix(' - Kuopio').removesuffix(' | Vantaa').strip();heading=parse(raw,lambda t,a:t=='h1').text()
 # Some portal templates prepend a rubric/kicker to the <h1>, so the heading reads
 # "<kicker> <title>" (observed: "Hallituksen talousarvioesitys vuodelle 2027 Orpon hallitus:
 # Talous kasvaa, ja hallitus vauhdittaa kasvua täsmätoimilla"). Accept a heading that ENDS
 # with the metadata title; the title must still match exactly, so this cannot smuggle a
 # different article in, and a heading that neither equals nor ends with it is still refused.
 if not title or (title!=heading and not heading.endswith(title)):
  raise ValueError('Article title mismatch/ambiguity')
 if provider.startswith('poliisi-'):
  if meta.one('og:type')!='article' or canonical(meta.one('og:url'),provider)!=url:
   raise ValueError('Not an article page')
  published=meta.one('article:published_time')
  day=datetime.fromisoformat(published).date()
  if day.strftime('%-d.%-m.%Y') not in parse(raw,lambda t,a:t=='body').text():
   raise ValueError('Publication date disagreement')
  body=parse(raw,lambda t,a:a.get('itemprop')=='articleBody').text()
  if len(body)<200:raise ValueError('Missing substantive article text')
  if len(body)>MAX_ARTICLE_CHARS:raise ValueError('Source is an aggregator/hub page, not a single article')
  if re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|copyright|©|press agency|Reuters|Associated Press',body,re.I):
   raise ValueError('Third-party/restricted rights on page')
  return {'id':'A','title':title,'published_at':published,'text':body}
 if provider=='valtioneuvosto':
  # Liferay/portal site: og:url is the authoritative self-reference because the pages emit
  # no <link rel=canonical> at all. og:type=article and article:published_time are present.
  if meta.one('og:type')!='article':raise ValueError('Not an article page')
  if canonical(meta.one('og:url'),provider)!=url:raise ValueError('Canonical article mismatch')
  published=meta.one('article:published_time')
  day=datetime.fromisoformat(published).date()
  # The dated slug is absent, but the visible Finnish publication date is present; use it as
  # an independent cross-check so a template change cannot silently move the timestamp.
  if day.strftime('%-d.%-m.%Y') not in parse(raw,lambda t,a:t=='body').text():raise ValueError('Publication date disagreement')
  # Content lives in Liferay's journal-content-article container; there is no <article>.
  body=parse(raw,lambda t,a:'journal-content-article' in a.get('class','').split()).text()
  if len(body)<200:raise ValueError('Missing substantive article text')
  # Liferay emits the site menu inside the content container on some renders, sometimes with no
  # separators at all ("liikenne- ja viestintäministeriömaa- ja metsätalousministeriö...", the
  # list of every ministry). Left in, the writer treats the menu as source text and the body can
  # exceed the excerpt limit - a real budget article failed with "Invalid source excerpt".
  from .related import strip_navigation
  stripped=strip_navigation(body)
  if len(stripped)>=200:body=stripped
  if len(body)>MAX_ARTICLE_CHARS:raise ValueError('Source is an aggregator/hub page, not a single article')
  wrapper=parse(raw,lambda t,a:t=='body').text()
  # Valtioneuvosto text reuse is permitted with attribution; commercial use needs a separate
  # agreement, so the terms page is pinned and the commercial status is recorded in policy.
  if re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|kaikki oikeudet pidätetään|©|press agency|Reuters|Associated Press|vieraskynä|guest author',wrapper,re.I):raise ValueError('Third-party/restricted rights on page')
  return {'id':'A','title':title,'published_at':published,'text':body}
 if provider in ('kuopio','vantaa'):
  # Vantaa's news pages report og:type=website and carry no article:published_time, so the
  # RSS pubDate is the publication authority (captured in the recipe, not guessed here).
  # Kuopio is WordPress and does expose article:published_time.
  if provider=='kuopio':
   day=datetime.fromisoformat(meta.one('article:published_time')).date()
   # Kuopio's URL carries the date, so it is a real cross-check.
   if not re.search(r'/'+day.strftime('%Y/%m/%d')+r'/',url):raise ValueError('URL date mismatch')
  else:
   # Vantaa reports og:type=website and has no article:published_time, but the page carries
   # a machine-readable <time datetime="YYYY-MM-DD HH:MM">. Use that, and cross-check the
   # visible Finnish date so a theme change cannot silently shift publication time. Vantaa
   # URLs are dateless (/ajankohtaista/tiedote/<slug>), so no URL date cross-check applies.
   stamps=sorted({m for m in parse(raw,lambda t,a:t=='time').times if 'T' in m or '-' in m})
   if len(stamps)!=1:raise ValueError('Missing or ambiguous publication timestamp')
   day=datetime.fromisoformat(stamps[0].replace(' ','T')).date()
   if day.strftime('%-d.%-m.%Y') not in parse(raw,lambda t,a:t=='time').text():raise ValueError('Publication date disagreement')
  body=parse(raw,lambda t,a:t=='article').text()
  if len(body)<200:
   # Vantaa (Drupal) uses no <article> element; body text lives in the field--body container.
   # Kuopio (WordPress) also exposes entry-content. Take the first that yields real text.
   for select in (lambda t,a:'field--body' in a.get('class','').split(),
                  lambda t,a:'entry-content' in a.get('class','').split(),
                  lambda t,a:'fragmented__main' in a.get('class','').split()):
    candidate=parse(raw,select).text()
    if len(candidate)>len(body):body=candidate
  wrapper=parse(raw,lambda t,a:t=='main').text() or body
  if len(body)<200 or re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|kaikki oikeudet pidätetään|copyright|©|press agency|Reuters|Associated Press|vieraskynä|guest author|tekijänoikeu',wrapper,re.I):raise ValueError('Missing text or third-party/restricted rights')
  return {'id':'A','title':title,'published_at':datetime.combine(day,datetime.min.time(),ZoneInfo(spec['timezone'])).isoformat(),'text':body}
 if provider=='oulu':
  # Drupal portal: no article:published_time; the page's own 'published' element carries
  # the date and the <article> body repeats the h1 as its first line. Strip it.
  stamps=parse(raw,lambda t,a:'published' in a.get('class','').split()).text().splitlines()
  if not stamps:raise ValueError('Missing publication date')
  day=datetime.strptime(stamps[0].strip(),'%d.%m.%Y').date()
  body=parse(raw,lambda t,a:t=='article').text()
  first,_,rest=body.partition('\n')
  if first.strip()==title:body=rest.strip()
  if len(body)<200:raise ValueError('Missing substantive article text')
  if len(body)>MAX_ARTICLE_CHARS:raise ValueError('Source is an aggregator/hub page, not a single article')
  wrapper=parse(raw,lambda t,a:t=='main').text()
  if re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|kaikki oikeudet pidätetään|copyright|©|press agency|Reuters|Associated Press|vieraskynä|guest author|tekijänoikeu',wrapper,re.I):raise ValueError('Third-party/restricted rights on page')
  stamp=datetime.combine(day,datetime.min.time(),ZoneInfo(spec['timezone'])).isoformat()
  return {'id':'A','title':title,'published_at':stamp,'text':body}
 if provider=='ecb':
  if meta.one('author')!='European Central Bank':raise ValueError('Named author exception')
  date=meta.one('article:published_time');day=datetime.strptime(date,'%Y-%m-%d').date()
  visible=parse(raw,lambda t,a:'ecb-publicationDate' in a.get('class','').split()).text()
  # ECB emits trailing whitespace inside citation_title (observed live: "...wage growth ").
  # Compare normalised titles so a formatting artefact is not read as a content disagreement,
  # while a genuinely different headline still fails.
  if visible.strip()!=meta.one('citation_online_date').strip() or datetime.strptime(visible.strip(),'%d %B %Y').date()!=day or meta.one('citation_title').strip()!=title:raise ValueError('Publication date/title disagreement')
  if not re.search(r'ecb\.(?:mp|pr)'+day.strftime('%y%m%d')+r'(?:_\d+)?~',url):raise ValueError('URL date mismatch')
  main=parse(raw,lambda t,a:t=='main').text()
  if not main.startswith('PRESS RELEASE\n') or 'Reproduction is permitted provided that the source is acknowledged.' not in main:raise ValueError('Missing institutional press reuse notice')
  body=parse(raw,lambda t,a:t=='div' and a.get('class')=='section').text()
  # Section also occurs in navigation: select the uniquely dated news section via text bounds.
  if body.count(visible)!=1:raise ValueError('Ambiguous press body')
  body=body[body.index(visible)+len(visible):].split('\nRelated topics')[0].strip()
 else:
  date=parse(raw,lambda t,a:'field--name-node-post-date' in a.get('class','').split()).text();day=datetime.strptime(date,'%d.%m.%Y').date()
  if '/'+str(day.year)+'/' not in url:raise ValueError('URL year mismatch')
  body=parse(raw,lambda t,a:all(c in a.get('class','').split() for c in ('field--name-body','container-narrow'))).text()
  if meta.one('og:type')!='article' or meta.one('addsearch-category')!='Ajankohtaista':raise ValueError('Not institutional current-news category')
 wrapper=parse(raw,lambda t,a:t=='main').text()
 if len(body)<200 or re.search(r'CC[- ]BY[- ]ND|CC[- ]BY[- ]NC|all rights reserved|kaikki oikeudet pidätetään|copyright|©|press agency|Reuters|Associated Press|vieraskynä|guest author|tekijänoikeu',wrapper,re.I):raise ValueError('Missing text or third-party/restricted rights')
 # Date-only publication conservatively means start of the publisher's local day.
 stamp=datetime.combine(day,datetime.min.time(),ZoneInfo(spec['timezone'])).isoformat()
 return {'id':'A','title':title,'published_at':stamp,'text':body}
