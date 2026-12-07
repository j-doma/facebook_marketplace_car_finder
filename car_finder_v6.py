"""Marketplace listing collection and parsing. Automated access requires platform permission."""
import argparse, math, re, html

from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

BASE=Path(__file__).resolve().parent
LAT,LON=None,None
MODELS={'Corolla':r'corolla','Accord':r'accord','Prius v':r'prius\s+v\b','Prius':r'prius','Galant':r'galant','Malibu Limited':r'malibu\s+limited','Sonata':r'sonata','Optima':r'optima','Mazda6':r'mazda\s*6','Avalon':r'avalon'}
MODELS.update({'Camry':r'camry','Civic':r'civic','Mazda3':r'mazda\s*3','Matrix':r'matrix','Fit':r'fit','Fusion':r'fusion'})
SEARCHES=[]
MIN_PRICE = 1000
MAX_PRICE, RADIUS = 7000, 20
YEAR=datetime.now().year

def num(s):
    try: return float(str(s).replace('$','').replace(',','').strip())
    except (ValueError,TypeError): return None

def distance(lat,lon):
    a,b,c,d=map(math.radians,(LAT,LON,lat,lon))
    h=math.sin((a-c)/2)**2+math.cos(a)*math.cos(c)*math.sin((b-d)/2)**2
    return round(3958.8*2*math.asin(min(1,math.sqrt(h))),1)

def url(model):
    return 'https://www.facebook.com/marketplace/search/?'+urlencode(dict(query=model,maxPrice=MAX_PRICE,radius=RADIUS,latitude=LAT,longitude=LON,sortBy='creation_time_descend'))

def matches_search(title, query):
    if query == 'used cars':
        return True
    # Match model names locally, even if Facebook ignores its query.
    key = next((k for k in MODELS if re.search(r'\b'+MODELS[k]+r'\b', query, re.I)), None)
    return bool(key and re.search(r'\b'+MODELS[key]+r'\b', title, re.I))

def clean(value):
    text=str(value or '')
    for _ in range(3): text=html.unescape(text)
    text=re.sub(r'<[^>]+>', '', text).replace('**','').replace('\u200b','').replace('\xa0',' ')
    return '\n'.join(' '.join(line.split()) for line in text.splitlines()).strip()

# Match explicit part-sale titles, not repair descriptions in a vehicle ad.
PARTS = re.compile(r"\b(?:ax[el]{2,3}|axle|axles|bumper(?: cover)?|headlights?|tail\s*lights?|radiator|alternator|starter motor|fuel pump|water pump|brake pads?|rotors?|calipers?|struts?|shocks?|control arms?|tie rods?|wheel bearings?|rims?|tires?|hubcaps?|floor mats?|seat covers?|car stereo|door panel|fender|grille|hood latch|mirror assembly|catalytic converter|transmission assembly|engine assembly|short block|long block|gearbox|wiring harness|ECU|ECM|spoiler|body kit|windshield|motor de|refacciones|repuestos|autopartes|despiece|parting out|parts only|part out|for parts|used transmission|used engine|automatic transmission for sale|manual transmission for sale|rental|rent a car|weekly rental|lease takeover|wanted|looking to buy|ISO|wheels?|alloy wheels?|wheel sets?|cooling fans?|radiator fans?|spare parts?|car parts?|auto parts?|donor car|side mirrors?|rines|llantas|cauchos|neum[aá]ticos|ruedas|ventiladores?|abanicos?|radiadores?|faros|focos|parachoques|defensas|retrovisores|alternadores|piezas|felgi|opony|koła|części|zderzak|chłodnica|reflektory|rodas|pneus|peças|far[oó]is|jantes|roues|pièces détachées|pare-chocs|felgen|reifen|ersatzteile|stoßstange|scheinwerfer)\b", re.I)
REPAIR_CONTEXT = re.compile(r"\b(?:new|replaced|replacement|rebuilt|recently serviced)\s+(?:the\s+)?(?:axle|transmission|engine|tires|brakes|radiator|alternator)\b",re.I)
MAKES = re.compile(r"\b(?:Toyota|Honda|Mazda|Ford|Chevrolet|Chevy|Hyundai|Kia|Mitsubishi|Subaru|Nissan|Lexus|Acura|Buick|Pontiac|Saturn|Volkswagen|VW|Volvo|Suzuki|Scion|Dodge|Chrysler|Jeep|GMC|Lincoln|Mercury|Audi|BMW|Mercedes|Infiniti|Cadillac|Tesla|Mini|Saab|Oldsmobile|Isuzu)\b",re.I)
def vehicle_title(title):
    title=clean(title)
    if not re.search(r"\b(?:19|20)\d{2}\b",title):return False
    if not (MAKES.search(title) or any(re.search(r"\b"+v+r"\b",title,re.I) for v in MODELS.values())):return False
    if PARTS.search(REPAIR_CONTEXT.sub('',title)) or re.search(r'\bparts\s*$',title,re.I):return False
    if re.search(r"\b(?:motorcycle|scooter|moped|BMW\s+ce\s*04|ATV|UTV|dirt bike)\b",title,re.I):return False
    if re.search(r"\b(?:used|remanufactured|oem|assembly|[345678]-speed)\b.*\b(?:transmission|engine|motor)\b|\b(?:engine|transmission|motor)\s+(?:for sale|only)\b|\b(?:uber|lyft|doordash)\b.*\b(?:amazon|weekly|rent)\b",title,re.I):return False
    return True

def listing_url(value):
    from urllib.parse import urlsplit
    u=urlsplit(str(value or ''))
    if u.scheme!='https' or u.netloc.lower() not in ('www.facebook.com','facebook.com','m.facebook.com'):return None
    m=re.fullmatch(r'/marketplace/item/(\d+)/?',u.path)
    return 'https://www.facebook.com/marketplace/item/'+m[1]+'/' if m else None

def extract_mileage(title, description='', explicit=None):
    # Only match a labeled odometer value or an unambiguous title reading.
    # Do not match arbitrary "40 miles" in search/navigation text.
    def valid(v):
        return v if v is not None and 0 < v < 500000 else None
    v=valid(num(explicit))
    if v is not None: return v
    amount=r'(\d[\d,]*(?:\.\d+)?)\s*([kK])?'
    patterns=[r'(?im)^\s*(?:driven|odometer(?: reading)?|mileage)\s*[:–-]?\s*'+amount+r'\s*(?:miles|mi)?\s*$',r'(?im)^\s*'+amount+r'\s*(?:miles|mi)\s+(?:driven|on (?:the )?(?:odometer|clock|car))\s*$']
    for pattern in patterns:
        for match in re.finditer(pattern,description or ''):
            v=valid(num(match[1])*(1000 if match[2] else 1))
            if v is not None:return v
    for match in re.finditer(r'(?i)\b'+amount+r'\s*(?:miles|mi)\b',title or ''):
        v=valid(num(match[1])*(1000 if match[2] else 1))
        if v is not None and v>=1000:return v
    return None

def score_vehicle(price,mileage,year,distance_value,title_status,flags,max_price,radius):
    if price is None:return None
    clamp=lambda x:max(0,min(1,x))
    score=round(30*clamp((max_price-price)/4000)+35*(clamp((200000-mileage)/150000) if mileage is not None else 0.25)+25*(clamp((year-2005)/20) if year else 0.25)+10*(clamp(1-distance_value/max(1,radius)) if distance_value is not None else 0),1)
    if mileage is None:score=max(0,score-10)
    if title_status=='Unknown':score=max(0,score-5)
    if any(x in flags for x in ('Title warning','Payment warning','Mechanical warning')):score=0
    return round(score,1)

def parse(raw):
    title=clean(raw.get('title')); desc=clean(raw.get('description'))
    if not vehicle_title(title):return None
    model=next((k for k,v in MODELS.items() if re.search(r'\b'+v+r'\b',title,re.I)),None)
    if not model:model="Other"
    p=num(raw.get('price')); y=re.search(r'\b(19\d{2}|20\d{2})\b',title)
    year=int(y.group()) if y else None
    if year and not 1980<=year<=YEAR+1:year=None
    m=extract_mileage(title, desc, raw.get('mileage'))
    lat,lon=num(raw.get('latitude')),num(raw.get('longitude'))
    d=distance(lat,lon) if lat is not None and lon is not None and abs(lat)<=90 and abs(lon)<=180 else None
    # Exact coordinate distances are distinct from city-level estimates.
    if d is not None and d>RADIUS:return None
    if p is None or not MIN_PRICE <= p <= MAX_PRICE:
        return None
    if p is not None and p<100:p=None
    body=title+'\n'+desc+'\n'+str(raw.get('title_status') or '')
    flags=[]
    for pat,label in [(r'\b(salvage|rebuilt|reconstructed|flood title)\b','Title warning'),(r'\b(down payment|monthly payment|per month|financing only)\b','Payment warning'),(r'\b(needs (?:an? )?(?:engine|transmission|head gasket)|does not run|not running|mechanic special|blown engine|transmission slipping)\b','Mechanical warning'),(r'\b(accident|collision|damage)\b','Accident/damage wording — verify')]:
        if re.search(pat,body,re.I):flags.append(label)
    title_status='Clean claimed' if re.search(r'\bclean title\b',body,re.I) else 'Unknown'
    if 'Title warning' in flags:title_status='Warning — verify'
    if not p:flags.append('Price unknown')
    if m is None:flags.append('Mileage unknown')
    if year is None:flags.append('Year unknown')
    if title_status=='Unknown':flags.append('Title unknown')
    if d is None:flags.append('Distance unverified')
    loc=clean(raw.get('location')) or next((x for x in desc.splitlines() if re.fullmatch(r'[A-Za-z .-]+,\s*[A-Z]{2}',x)), '')
    seller=str(raw.get('seller_type') or raw.get('seller') or 'Unknown')
    score=score_vehicle(p,m,year,d,title_status,flags,MAX_PRICE,RADIUS)
    return dict(title=title,model=model,year=year,price=p,mileage=m,location=clean(raw.get('location')) or next((x for x in desc.splitlines() if re.fullmatch(r'[A-Za-z .-]+,\s*[A-Z]{2}',x)), ''),distance=d,title_status=title_status,seller=seller,score=score,flags='; '.join(flags),url=raw.get('url') or raw.get('link') or '',description=desc,checked=datetime.now().isoformat(timespec='seconds'))

def setup():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        ctx=pw.chromium.launch_persistent_context(str(BASE/'facebook_profile'),headless=False)
        try:
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto('https://www.facebook.com/marketplace/',wait_until='domcontentloaded')
            input('Log in directly on Facebook, set your preferred Marketplace location, then press Enter here. ')
        finally:
            try:ctx.close()
            except Exception as e:
                if 'TargetClosedError' not in type(e).__name__:raise

def collect(on_detail=None, on_event=None):
    from playwright.sync_api import sync_playwright
    rows=[]; logs=[]; seen=set()
    with sync_playwright() as pw:
        ctx=pw.chromium.launch_persistent_context(str(BASE/'facebook_profile'),headless=True)
        try:
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            for model in SEARCHES:
                print('Searching:',model,flush=True)
                try:
                    page.goto(url(model),wait_until='domcontentloaded',timeout=65000)
                    page.wait_for_timeout(3000)
                    body=page.locator('body').inner_text(timeout=10000)
                    if re.search(r'/login|/checkpoint|/challenge',page.url) or re.search(r'confirm (?:your identity|you.re human)|temporarily blocked|captcha|log in to continue|access denied',body,re.I):
                        logs.append('Stopped: authentication/access restriction. No bypass attempted.');break
                    start=len(rows)
                    observed=set(); relevant=set(); rejected_parts=set()
                    for _ in range(8):
                        cards=page.locator('a[href*="/marketplace/item/"]').evaluate_all('''els => els.map(a => ({url:a.href,text:a.innerText || a.textContent || ""}))''')
                        for card in cards:
                            match=re.search(r'/marketplace/item/(\d+)',card['url'])
                            if not match:continue
                            observed.add(match[1])
                            lines=[s.strip() for s in card['text'].splitlines() if s.strip()]
                            title=next((s for s in lines if re.search(r'\b(?:19|20)\d{2}\b',s)),None)
                            if not title:continue
                            if not vehicle_title(title):
                                rejected_parts.add(match[1]);continue
                            if not matches_search(title,model):continue
                            relevant.add(match[1])
                            if match[1] in seen:continue
                            price=next((re.fullmatch(r'\$([\d,]+)',s)[1] for s in lines if re.fullmatch(r'\$([\d,]+)',s)),None)
                            location=next((s for s in lines if re.search(r',\s*([A-Z]{2}|Illinois)\b',s)), '')
                            seen.add(match[1]); rows.append(dict(title=title,price=price,description='\n'.join(lines),location=location,url='https://www.facebook.com/marketplace/item/'+match[1]+'/'))
                        page.mouse.wheel(0,1400);page.wait_for_timeout(1800)
                    msg=f'{model}: {len(observed)} cards seen, {len(relevant)} relevant vehicles, {len(rejected_parts)} rejected/nonvehicle titles, {len(rows)-start} new candidates.'
                    print(msg,flush=True)
                    logs.append(msg)
                    if observed and not relevant:logs.append(f'WARNING: {model} returned no matching vehicle titles. Search may be ignored or results may be unavailable.')
                    if not cards:logs.append('No readable cards on final scroll; may be no results or changed layout.')
                except Exception as e:
                    logs.append(f'Stopped during {model}: {type(e).__name__}: {str(e)[:200]}');break
                # Visit this model’s newly discovered listings before searching the next model.
                for i,row in enumerate(rows[start:],start+1):
                    print(f'Detail {i}/{len(rows)}: {row["title"]}',flush=True)
                    try:
                        page.goto(row['url'],wait_until='domcontentloaded',timeout=60000)
                        page.wait_for_timeout(1800)
                        body=page.locator('body').inner_text(timeout=10000)
                        if re.search(r'/login|/checkpoint|/challenge',page.url) or re.search(r'confirm (?:your identity|you.re human)|temporarily blocked|captcha|log in to continue|access denied',body,re.I):
                            logs.append('Stopped detail collection: access restriction.');break
                        # An explicit seller profile link can support contact deduplication.
                        # Ambiguous or absent profile links remain unknown.
                        try:
                            links=page.locator('a[href*="/marketplace/profile/"]:visible').evaluate_all('els => els.map(a => a.href)')
                            profiles={m.group(1) for link in links if (m:=re.fullmatch(r'https://(?:www\.|m\.)?facebook\.com/marketplace/profile/(\d+)/?(?:[?#].*)?',link))}
                            if len(profiles)==1: row['seller_profile']=next(iter(profiles))
                        except Exception: pass
                        row['description']=clean(row['description']+'\n'+body)
                        row['detail_checked']='yes'
                        if on_event: on_event(f'Retrieved details {i}/{len(rows)}: {row["title"]}', 'success')
                        if on_detail: on_detail(row)
                    except Exception as e:
                        logs.append(f'Detail failed: {row["url"]}: {type(e).__name__}')
                if any("Stopped" in x for x in logs): break
        finally:
            try:ctx.close()
            except Exception as e:
                if 'TargetClosedError' not in type(e).__name__:raise
    if on_event:
        for line in logs:
            if any(word in line for word in ("Stopped", "WARNING", "failed", "No readable")): on_event(line, "warning")
    return rows,logs

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Open the Facebook login browser')
    parser.add_argument('--setup', action='store_true', required=True)
    parser.parse_args()
    setup()
