"""One bounded NASA MODIS image-of-the-day source family; no backlog or feed framework."""
import hashlib,json,re
from datetime import datetime,timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from .diagnostics import safe_error
from .editorial import digest,validate_packet,web_url
from .intake import ArticleHTML,fetch

ORIGIN='https://modis.gsfc.nasa.gov'
INDEX=ORIGIN+'/gallery/showall.php'
RIGHTS='https://www.nasa.gov/nasa-brand-center/images-and-media/'
HOSTS=['modis.gsfc.nasa.gov','www.nasa.gov']
CREDIT='MODIS Land Rapid Response Team, NASA GSFC'
PATTERN=r'https://modis\.gsfc\.nasa\.gov/gallery/individual\.php\?db_date=(\d{4}-\d{2}-\d{2})'

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[];self.images=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'):self.links.append(a['href'])
        if tag=='img' and a.get('src'):self.images.append(a)

def discover(config,now=None,excluded=(),errors=None,after_provider=None,recent_categories=(),watch_only=False):
    settings=config.get('discovery')
    if not settings:return []
    if watch_only:
        # A round that may not admit a story only notes major press-wire releases for later.
        from .wire_memory import watch
        watch(config,now)
        return []
    if settings.get('family')=='news-reviewed-v2':
        return discover_mixed(config,now,excluded,errors,after_provider,recent_categories)
    if settings.get('family')=='finnish-official':
        from .official import discover as official_discover
        return official_discover(config,now,excluded,errors)
    if settings.get('family')=='earnings':
        from .earnings import discover as earnings_discover
        return earnings_discover(config,now,excluded,errors)
    if settings.get('family')=='weekly-economy':
        from .weekly_economy import discover as weekly_discover
        return weekly_discover(config,now,excluded,errors)
    if settings.get('family')!='nasa-modis':raise ValueError('Unknown discovery family')
    limit=settings.get('max_candidates',5)
    if type(limit) is not int or not 1<=limit<=5:raise ValueError('Discovery limit must be 1–5')
    now=now or datetime.now(timezone.utc)
    raw,mime,_=fetch(INDEX,HOSTS)
    if mime!='text/html':raise ValueError('Unexpected NASA index response')
    parser=Links();parser.feed(raw.decode('utf-8'))
    found={}
    for link in parser.links:
        url=urljoin(INDEX,link).replace('http://modis.gsfc.nasa.gov/','https://modis.gsfc.nasa.gov/')
        match=re.fullmatch(PATTERN,url)
        if not match:continue
        published=datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc)
        age=(now-published).total_seconds()
        if url not in excluded and 0<=age<=config['max_source_age_hours']*3600:found[url]={'family':'nasa-modis','url':url}
    return [found[url] for url in sorted(found,reverse=True)[:limit]]

def collect_modis(recipe,state_dir,now=None):
    now=now or datetime.now(timezone.utc);url=web_url(recipe['url']);match=re.fullmatch(PATTERN,url)
    if not match:raise ValueError('Not an allowlisted MODIS article')
    raw,mime,final=fetch(url,HOSTS)
    if mime!='text/html' or final!=url:raise ValueError('Unexpected article response')
    source=raw.decode('utf-8');body=ArticleHTML('option');body.feed(source);text=body.article_text()
    date=match[1];display=datetime.fromisoformat(date).strftime('%B %d, %Y').replace(' 0',' ')
    # The gallery heading is `<b>September 16, 2026 - Colors in the Central Caspian Sea</b>`.
    # Anchor on the tag so the capture stops at the closing markup instead of running on
    # into the following `<div class="title_in">`.
    title_match=re.search(re.escape(display)+r'\s*-\s*([^<]+)</b>',source)
    acquired=re.search(r'Date Acquired:\s*(\d{1,2}/\d{1,2}/\d{4})',text)
    credit=re.search(r'Image Credit:\s*([^\n]+)',text)
    if not title_match or not acquired or not credit or credit[1].strip()!=CREDIT:
        raise ValueError('Missing exact article date, image capture date or NASA GSFC credit')
    text=text[text.index(display+' - '):]
    title=title_match[1].strip();photo_date=datetime.strptime(acquired[1],'%m/%d/%Y').date().isoformat()
    if photo_date>date:raise ValueError('Capture date later than publication')
    links=Links();links.feed(source)
    expected=ORIGIN+'/gallery/images/image'+datetime.fromisoformat(date).strftime('%m%d%Y')+'_main.jpg'
    # NASA's `alt` is a short caption ("Caspian Sea") while the headline is the full
    # gallery title ("Colors in the Central Caspian Sea"). Demanding exact equality
    # rejected every real image. Require the same image URL plus a caption that is
    # genuinely related to the headline, so a wrong-day or wrong-story image still fails.
    def _normalise(value):
        return re.sub(r'[^a-z0-9]+',' ',value.lower()).strip()
    def _related(caption,headline):
        caption=_normalise(caption);headline=_normalise(headline)
        if not caption or not headline:return False
        if caption==headline:return True
        if len(caption)>=4 and caption in headline:return True
        caption_words=set(caption.split());headline_words=set(headline.split())
        return len(caption_words&headline_words)>=1
    images=[i for i in links.images
            if i['src'].replace('http://','https://')==expected
            and _related(i.get('alt',''),title)]
    if len(images)!=1:
        raise ValueError(f'Image URL/date/title identity mismatch ({len(images)} candidates for {expected})')
    image_raw,image_mime,image_final=fetch(expected,HOSTS,8000000)
    if image_mime!='image/jpeg' or not image_raw.startswith(b'\xff\xd8\xff') or image_final!=expected:raise ValueError('Expected exact NASA source JPEG')
    rights_raw,_,rights_final=fetch(RIGHTS,HOSTS);rights=ArticleHTML('entry-content');rights.feed(rights_raw.decode('utf-8'))
    if len(rights.article_text())<200:raise ValueError('Missing permission evidence')
    image_sha=hashlib.sha256(image_raw).hexdigest()
    image={'url':expected,'source_url':url,'license_url':RIGHTS,'license':'NASA media guidelines: informational/editorial use with NASA credit; no endorsement','credit':CREDIT,'photo_date':photo_date,'caption':f'NASA MODIS: {title}. Kuva otettu {photo_date}; NASA julkaisi kuvaesittelyn {date}.','alt':f'NASA MODIS -satelliittikuva: {title}.','sha256':image_sha,'local_path':'media/'+image_sha+'.jpg','source_caption':images[0]['alt']}
    packet={'story_key':'url:'+url,'fixture':False,'sources':[{'id':'A','url':url,'publisher':'NASA GSFC / MODIS','title':title,'published_at':date+'T00:00:00+00:00','text':text+'\nPublication day from source heading; timestamp uses conservative UTC start of that day.'}],'image':image,'supporting_documents':[{'id':'RIGHTS','purpose':'image permission, not a news event','url':rights_final,'retrieved_at':now.isoformat(),'text':rights.article_text()[:20000],'sha256':hashlib.sha256(rights_raw).hexdigest()}]}
    validate_packet(packet,now)
    directory=Path(state_dir)/'intake'/digest(packet);directory.mkdir(parents=True,exist_ok=True)
    (directory/'source.html').write_bytes(raw);(directory/'rights.html').write_bytes(rights_raw)
    media=Path(state_dir)/image['local_path'];media.parent.mkdir(parents=True,exist_ok=True);media.write_bytes(image_raw)
    receipt={'retrieved_at':now.isoformat(),'source_url':url,'source_sha256':hashlib.sha256(raw).hexdigest(),'image_url':expected,'image_sha256':image_sha,'image_bytes':len(image_raw),'rights_sha256':hashlib.sha256(rights_raw).hexdigest(),'discovered_from':INDEX,'fixture':False}
    (directory/'packet.json').write_text(json.dumps(packet,ensure_ascii=False,indent=2)+'\n');(directory/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return packet,receipt


def verify_modis_intake(packet, state_dir):
    """Pin a selected NASA source photo to its captured article, rights and bytes."""
    source = (packet.get('sources') or [{}])[0]
    image = packet.get('image') or {}
    rights = (packet.get('supporting_documents') or [{}])[0]
    match = re.fullmatch(PATTERN, source.get('url', ''))
    if not match or packet.get('story_key') != 'url:'+source['url']:
        raise ValueError('Source image has no eligible NASA MODIS article')
    expected = ORIGIN+'/gallery/images/image'+datetime.fromisoformat(match[1]).strftime('%m%d%Y')+'_main.jpg'
    license = 'NASA media guidelines: informational/editorial use with NASA credit; no endorsement'
    if (image.get('url') != expected or image.get('source_url') != source['url'] or
            image.get('license_url') != RIGHTS or image.get('license') != license or
            image.get('credit') != CREDIT or rights.get('url') != RIGHTS or
            rights.get('id') != 'RIGHTS' or image.get('generated') is True):
        raise ValueError('NASA source-image rights or exact article identity changed')
    directory = Path(state_dir)/'intake'/digest(packet)
    source_raw = (directory/'source.html').read_bytes()
    rights_raw = (directory/'rights.html').read_bytes()
    receipt = json.loads((directory/'receipt.json').read_text())
    if (json.loads((directory/'packet.json').read_text()) != packet or
            hashlib.sha256(source_raw).hexdigest() != receipt.get('source_sha256') or
            hashlib.sha256(rights_raw).hexdigest() != rights.get('sha256') or
            rights.get('sha256') != receipt.get('rights_sha256') or
            receipt.get('source_url') != source['url'] or
            receipt.get('image_url') != image['url'] or
            receipt.get('image_sha256') != image.get('sha256') or
            receipt.get('discovered_from') != INDEX or receipt.get('fixture') is not False):
        raise ValueError('Captured NASA source/photo/rights bytes changed')
    extracted = ArticleHTML('entry-content')
    extracted.feed(rights_raw.decode('utf-8'))
    if len(extracted.article_text()) < 200 or rights.get('text') != extracted.article_text()[:20000]:
        raise ValueError('Captured NASA photo rights text changed')
    return True


SOURCE_HEALTH = {}


def discover_mixed(config,now=None,excluded=(),errors=None,after_provider=None,recent_categories=()):
    from .official import (discover as official_discover, PROVIDER_ORDER,
                           POLICE_PROVIDERS, active_police_providers, police_waiting)
    from .data_sources import FAMILIES as DATA_FAMILIES, SKIPPED, discover_family
    from . import source_outage
    errors=errors if errors is not None else []
    now=now or datetime.now(timezone.utc)
    limit=config['discovery'].get('max_candidates',5)
    if type(limit) is not int or not 1<=limit<=5:raise ValueError('Discovery limit must be 1–5')
    # One shared order, so a newly registered provider cannot be silently skipped here.
    # Structured families are separate round-robin members, but each performs exactly one
    # bounded feed/API fetch.  Together they therefore add at most two discovery calls per
    # tick and leave the reviewed global fetch ceiling unchanged.
    order=list(PROVIDER_ORDER)+list(DATA_FAMILIES)
    if config.get('earnings', {}).get('enabled') is True:
        order.append('earnings')
    if config.get('weekly_economy', {}).get('enabled') is True:
        order.append('weekly-economy')
    if after_provider in order:
        i=order.index(after_provider)+1;order=order[i:]+order[:i]
    pools={}
    active_police=active_police_providers(now,config.get('state_dir'))
    for provider in order:
        if provider in POLICE_PROVIDERS and provider not in active_police:
            pools[provider]=police_waiting(provider,config.get('state_dir'),now,excluded)
            continue
        # A server that has not answered for a day is asked every few hours, not every tick.
        if source_outage.paused(config.get('state_dir'),provider,now):
            pools[provider]=[]
            continue
        logged=len(errors)
        try:
            if provider=='nasa-modis':
                pools[provider]=discover({**config,'discovery':{'family':'nasa-modis','max_candidates':max(limit,3)}},now,excluded)
            elif provider=='earnings':
                from .earnings import discover as earnings_discover
                pools[provider]=earnings_discover(config,now,excluded,errors)
            elif provider=='weekly-economy':
                from .weekly_economy import discover as weekly_discover
                pools[provider]=weekly_discover(config,now,excluded,errors)
            elif provider in DATA_FAMILIES:
                pools[provider]=discover_family(provider,now,excluded)
                if provider in SKIPPED:  # the rest of the feed is used; the odd item is named
                    errors.append({'provider':provider,'stage':'item','error':'ValueError: '+SKIPPED[provider]})
            else:
                pools[provider]=official_discover(config,now,excluded,errors,provider_only=provider)
        except (ValueError,OSError) as error:
            errors.append({'provider':provider,'stage':'discovery','error':safe_error(error)})
            pools[provider]=[]
        SOURCE_HEALTH[provider] = not any(e.get('stage') == 'discovery' for e in errors[logged:])
        source_outage.record(config.get('state_dir'),provider,now,
                             [e['error'] for e in errors[logged:] if e.get('stage')=='discovery']
                             if not pools[provider] else [])
    # The published timeline is never reordered or relabelled. After four consecutive
    # civic stories, try any fresh statistical/science source before another municipal
    # one; collection, rights checks and the writer still decide whether it is usable.
    if tuple(recent_categories[:4]) == ('Kotimaa',) * 4:
        alternate = [p for p in order if p in {'stat', 'ecb', 'ec-press', 'nasa-modis'} and pools[p]]
        order = alternate + [p for p in order if p not in alternate]
    # Same depth rationale as official.discover: the tick needs alternates to fall back to
    # when a candidate proves stale, so do not truncate the merged list to `limit`. The
    # caller still admits at most max_admissions_per_tick, and collection re-verifies each
    # candidate's freshness and rights before anything is used.
    return [pools[provider][i] for i in range(limit) for provider in order if i<len(pools[provider])]
