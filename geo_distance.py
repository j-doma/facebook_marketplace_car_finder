"""Optional local US Census place-coordinate lookup. Straight-line estimates, not road distances."""
import csv, re, zipfile, io, math, functools, pathlib, urllib.request, argparse
BASE=pathlib.Path(__file__).resolve().parent
DATA=BASE/'places.zip'
SOURCE='https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_place_national.zip'
def norm(s): return re.sub(r'[^a-z0-9]','',s.lower())
@functools.lru_cache(maxsize=1)
def places():
    result={}
    if not DATA.exists(): return result
    try:
        with zipfile.ZipFile(DATA) as z:
            name=next(n for n in z.namelist() if n.lower().endswith('.txt'))
            lines=z.read(name).decode('utf-8-sig',errors='replace').splitlines()
            delim='|' if '|' in lines[0] else '\t'
            for row in csv.DictReader(lines,delimiter=delim):
                r={k.strip().upper():v.strip() for k,v in row.items() if k and v}
                name=re.sub(r'\s+(city|village|town|borough|CDP|municipality|plantation)$','',r['NAME'],flags=re.I)
                key=(norm(name),r['USPS'].upper())
                pos=(float(r['INTPTLAT']),float(r['INTPTLONG']))
                if key in result and result[key]!=pos: result[key]=None
                else: result[key]=pos
    except Exception: return {}
    return result

def lookup(location):
    m=re.fullmatch(r'\s*(.+?),\s*([A-Za-z]{2}|Illinois)\s*',str(location or ''))
    if not m:return None
    state=m[2].upper(); state='IL' if state=='ILLINOIS' else state
    return places().get((norm(m[1]),state))

def miles(lat,lon,pos):
    a,b,c,d=map(math.radians,(float(lat),float(lon),*pos)); h=math.sin((a-c)/2)**2+math.cos(a)*math.cos(c)*math.sin((b-d)/2)**2
    return round(3958.8*2*math.asin(min(1,math.sqrt(h))),1)

def install():
    if DATA.exists(): return
    try:
        with urllib.request.urlopen(SOURCE,timeout=30) as r: raw=r.read(10_000_000)
        with zipfile.ZipFile(io.BytesIO(raw)) as z: assert any(n.endswith('.txt') for n in z.namelist())
        DATA.write_bytes(raw)
        print('Census place coordinates installed.')
    except Exception as e: print('Optional city distance data unavailable:',e,'Distances will show Unknown.')
if __name__=='__main__': install()


def geocode(text):
    """Resolve a US ZIP, city/state or full street address; never guess on failure."""
    import json
    from urllib.parse import urlencode
    text=str(text or '').strip()
    if not text: raise ValueError('Enter a US ZIP code or full street address.')
    def fetch(url):
        with urllib.request.urlopen(url,timeout=15) as response:
            return json.load(response)
    if re.fullmatch(r'\d{5}(?:-\d{4})?',text):
        zip_code=text[:5]
        data=fetch('https://api.zippopotam.us/us/'+zip_code)
        place=data['places'][0]
        return float(place['latitude']),float(place['longitude']),place['place name']+', '+place['state abbreviation']+' '+zip_code
    pos=lookup(text)
    if pos:return *pos,text
    data=fetch('https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?'+urlencode({'address':text,'benchmark':'Public_AR_Current','format':'json'}))
    matches=data['result']['addressMatches']
    if len(matches)!=1:raise ValueError('Address not uniquely matched. Include city, state and ZIP, or use ZIP only.')
    match=matches[0]; point=match['coordinates']
    return float(point['y']),float(point['x']),match['matchedAddress']
