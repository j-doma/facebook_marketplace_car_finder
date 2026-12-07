from flask import Flask, render_template, request, jsonify
from pathlib import Path
from datetime import datetime
import geo_distance
from car_finder_v6 import extract_mileage, score_vehicle
import sqlite3, json, threading, traceback, re, logging, time, subprocess, sys

BASE = Path(__file__).resolve().parent
DB = BASE / "car_finder.db"
CONFIG_FILE = BASE / "config.json"
app = Flask(__name__)
class QuietPolling(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return not (('" 200 ' in msg or '" 304 ' in msg) and any('GET '+path+' HTTP/' in msg for path in ('/api/activity','/api/listings','/api/status','/api/messages')))
logging.getLogger('werkzeug').addFilter(QuietPolling())

DEFAULT_CONFIG = {
    "models": ["Toyota Camry", "Toyota Corolla", "Acura TSX", "Honda Accord", "Honda Fit", "Ford Fusion", "Honda Civic", "Mazda6", "Toyota Avalon"],
    "min_year": 1980, "max_year": datetime.now().year + 1,
    "min_price": 1000, "max_price": 9000, "max_mileage": 160000,
    "radius": 50, "location_text": "", "latitude": None,
    "longitude": None, "resolved_location": "", "resolved_input": "",
    "exclude_general_parts": True,
    "exclude_words": ["car parts", "auto parts", "for parts", "parting out",
                      "engine for sale", "transmission for sale", "wheels for sale"],
    "marketplace_authorized": False
}
state = {"running": False, "status": "Ready", "logs": [], "last_search": None, "activity": []}
def add_activity(message, kind="info", channel="search"):
    event = {"time": datetime.now().strftime("%I:%M:%S %p"), "message": str(message), "kind": kind, "channel": channel, "ts": time.time()}
    with lock:
        state["activity"].append(event)
        state["activity"] = [e for c in ("search", "messages") for e in [x for x in state["activity"] if x.get("channel") == c][-300:]]
    return event
lock = threading.Lock()

def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS contacts (
            seller_key TEXT PRIMARY KEY, seller_name TEXT, listing_url TEXT,
            vehicle TEXT, message TEXT, contacted_at TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE, title TEXT,
            model TEXT, year INTEGER, price REAL, mileage REAL, location TEXT,
            distance REAL, title_status TEXT, seller TEXT, score REAL, flags TEXT,
            description TEXT, checked TEXT, selected INTEGER DEFAULT 0,
            seller_profile TEXT
        )""")
        cols = {r[1] for r in c.execute("PRAGMA table_info(listings)")}
        if "seller_profile" not in cols:
            c.execute("ALTER TABLE listings ADD COLUMN seller_profile TEXT")

        # One-time repair of legacy records with implausibly low, unlabeled mileage.
        c.execute("CREATE TABLE IF NOT EXISTS schema_updates (name TEXT PRIMARY KEY)")
        if not c.execute("SELECT 1 FROM schema_updates WHERE name='mileage_v5'").fetchone():
            cfg=load_config()
            for row in c.execute("SELECT * FROM listings WHERE mileage > 0 AND mileage < 1000").fetchall():
                m=extract_mileage(row['title'] or '',row['description'] or '')
                flags=[x.strip() for x in (row['flags'] or '').split(';') if x.strip() and x.strip()!='Mileage unknown']
                if m is None:flags.append('Mileage unknown')
                score=score_vehicle(row['price'],m,row['year'],row['distance'],row['title_status'],flags,cfg['max_price'],cfg['radius'])
                c.execute("UPDATE listings SET mileage=?,score=?,flags=? WHERE id=?",(m,score,'; '.join(flags),row['id']))
            c.execute("INSERT INTO schema_updates VALUES ('mileage_v5')")

def valid_location(cfg):
    try:
        return -90 <= float(cfg["latitude"]) <= 90 and -180 <= float(cfg["longitude"]) <= 180
    except (TypeError, ValueError, KeyError):
        return False

def load_config():
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return {**DEFAULT_CONFIG, **data}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def save_config(data):
    cfg = {**DEFAULT_CONFIG, **data}
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg

def distance_for(row,cfg):
    # Recompute from the current search center, never reuse stale distances.
    if not valid_location(cfg):return None
    pos=geo_distance.lookup(row.get('location'))
    if pos is None:return None
    return geo_distance.miles(cfg['latitude'],cfg['longitude'],pos)

def year_allowed(row, cfg):
    year = row.get("year")
    return year is not None and int(cfg["min_year"]) <= int(year) <= int(cfg["max_year"])

def listing_dict(row):
    return dict(row)

def get_listings():
    with connect() as c:
        return [listing_dict(r) for r in c.execute("SELECT * FROM listings ORDER BY score DESC, price ASC")]

def upsert_listings(rows):
    with connect() as c:
        for r in rows:
            url = (r.get("url") or "").strip()
            if not url:
                url = "local:" + re.sub(r"\W+", "-", str(r.get("title","")).lower()) + "-" + str(r.get("price",""))
            c.execute("""INSERT INTO listings
                (url,title,model,year,price,mileage,location,distance,title_status,seller,score,flags,description,checked,seller_profile)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(url) DO UPDATE SET title=excluded.title, model=excluded.model,
                year=excluded.year, price=excluded.price, mileage=excluded.mileage,
                location=excluded.location, distance=excluded.distance,
                title_status=excluded.title_status, seller=excluded.seller,
                score=excluded.score, flags=excluded.flags, description=excluded.description,
                checked=excluded.checked, seller_profile=COALESCE(excluded.seller_profile,listings.seller_profile)""",
                (url,r.get("title"),r.get("model"),r.get("year"),r.get("price"),r.get("mileage"),
                 r.get("location"),r.get("distance"),r.get("title_status"),r.get("seller"),
                 r.get("score"),r.get("flags"),r.get("description"),r.get("checked") or datetime.now().isoformat(timespec="seconds"),r.get("seller_profile")))
            profile=str(r.get("seller_profile") or "")
            if re.fullmatch(r"[0-9]+",profile):
                old=c.execute("SELECT * FROM contacts WHERE seller_key=?", ("listing:"+url,)).fetchone()
                if old:
                    c.execute("INSERT OR IGNORE INTO contacts VALUES (?,?,?,?,?,?)",("profile:"+profile,old["seller_name"],old["listing_url"],old["vehicle"],old["message"],old["contacted_at"]))
                    c.execute("DELETE FROM contacts WHERE seller_key=?",("listing:"+url,))

def live_search_worker(cfg):
    try:
        import importlib.util, builtins
        spec = importlib.util.spec_from_file_location("car_engine", BASE / "car_finder_v6.py")
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        engine.MIN_PRICE = int(cfg["min_price"]); engine.MAX_PRICE = int(cfg["max_price"])
        engine.RADIUS = int(cfg["radius"]); engine.LAT = float(cfg["latitude"]); engine.LON = float(cfg["longitude"])
        engine.SEARCHES = list(cfg["models"])
        for model_name in cfg["models"]:
            engine.MODELS.setdefault(model_name.split()[-1], re.escape(model_name.split()[-1]))
        def dashboard_print(*args, **kwargs):
            msg = " ".join(str(x) for x in args)
            add_activity(msg, "progress")
            with lock: state["status"] = msg
            builtins.print(*args, **kwargs)
        engine.print = dashboard_print
        add_activity("Search started: " + ", ".join(cfg["models"]), "success")
        accepted = set()
        processed = set()
        excluded = [w.strip().lower() for w in cfg.get("exclude_words", []) if w.strip()]
        def process(raw):
            key = raw.get("url")
            if key in processed: return
            processed.add(key)
            title = str(raw.get("title", "Unknown vehicle"))
            text = (title + " " + str(raw.get("description", ""))).lower()
            if cfg.get("exclude_general_parts") and re.search(r"\b(car parts|auto parts|for parts|parting out|parts only)\b", text):
                add_activity("Excluded parts: " + title, "warning"); return
            if any(w in text for w in excluded):
                add_activity("Excluded keyword: " + title, "warning"); return
            item = engine.parse(raw)
            if not item:
                add_activity("Did not pass filters: " + title, "warning"); return
            if not year_allowed(item, cfg):
                add_activity("Outside model year range or year unknown: " + title, "warning"); return
            if item.get("mileage") and item["mileage"] > int(cfg["max_mileage"]):
                add_activity("Over mileage limit: " + title, "warning"); return
            estimated=distance_for(item,cfg)
            if estimated is None:
                add_activity("Location unknown; cannot verify radius: "+title,"warning"); return
            if estimated > float(cfg['radius']):
                add_activity(f"Outside radius ({estimated} mi): {title}","warning"); return
            item["distance"] = estimated
            item["seller_profile"] = raw.get("seller_profile")
            upsert_listings([item])
            accepted.add(key)
            add_activity(f"Saved {title} — {len(accepted)} accepted this search", "success")
        raw_rows, logs = engine.collect(on_detail=process, on_event=add_activity)
        for raw in raw_rows:
            if raw.get("detail_checked") != "yes": add_activity("Using preliminary card details: "+str(raw.get("title","Unknown")),"warning")
            process(raw)
        stopped = any("Stopped" in line for line in logs)
        summary = f"{'Search stopped early' if stopped else 'Search complete'}: {len(accepted)} listings passed filters."
        add_activity(summary, "warning" if stopped else "success")
        with lock:
            state["logs"] = logs
            state["status"] = summary
            state["last_search"] = datetime.now().isoformat(timespec="seconds")
    except Exception as e:
        add_activity(f"Search failed: {type(e).__name__}: {e}", "error")
        with lock:
            state["status"] = f"Search failed: {type(e).__name__}: {e}"
            state["logs"].append(traceback.format_exc(limit=3))
    finally:
        with lock: state["running"] = False

def canonical_listing_url(value):
    from urllib.parse import urlsplit
    u=urlsplit(str(value or ""))
    m=re.fullmatch(r"/marketplace/item/(\d+)/?",u.path)
    if u.scheme == "https" and u.netloc.lower() in ("facebook.com","www.facebook.com","m.facebook.com") and m:
        return "https://www.facebook.com/marketplace/item/"+m[1]+"/"
    return None

def seller_key_for(row):
    profile=str(row.get("seller_profile") or "")
    if re.fullmatch(r"[0-9]+", profile): return "profile:"+profile
    return "listing:" + (canonical_listing_url(row.get("url")) or row.get("url") or str(row.get("id")))

def contact_lookup(rows, contacts):
    """Link old listing-level records to a known profile only when directly observed."""
    index={r["seller_key"]:r for r in contacts}
    by_url={canonical_listing_url(r.get("listing_url")) or r.get("listing_url"):r for r in contacts}
    for row in rows:
        old=by_url.get(canonical_listing_url(row.get("url")) or row.get("url"))
        if old and seller_key_for(row).startswith("profile:"):
            index.setdefault(seller_key_for(row),old)
    return index,by_url

def contact_for(row,index,by_url):
    return index.get(seller_key_for(row)) or by_url.get(canonical_listing_url(row.get("url")) or row.get("url"))

@app.get("/")
def index():
    return render_template("index.html", config=load_config())

@app.get("/api/listings")
def api_listings():
    rows = get_listings()
    with connect() as c: contacts=[dict(r) for r in c.execute("SELECT * FROM contacts")]
    index,by_url=contact_lookup(rows,contacts)
    cfg=load_config()
    visible=[]
    for r in rows:
        if not year_allowed(r, cfg): continue
        r["already_messaged"]=bool(contact_for(r,index,by_url))
        r["distance"]=distance_for(r,cfg)
        r["distance_estimated"]=r["distance"] is not None
        if valid_location(cfg) and (r["distance"] is None or r["distance"]>float(cfg['radius'])):continue
        r["score"]=score_vehicle(r.get("price"),r.get("mileage"),r.get("year"),r.get("distance"),r.get("title_status"),r.get("flags") or "",cfg["max_price"],cfg["radius"])
        visible.append(r)
    rows=visible
    return jsonify({"listings": rows, "total": len(rows),
                    "selected": sum(1 for r in rows if r["selected"]), "messaged":sum(r["already_messaged"] for r in rows), "history":contacts})

@app.get("/api/config")
def api_config():
    return jsonify(load_config())

@app.post("/api/config")
def api_save_config():
    data = request.get_json(force=True)
    with lock:
        if state['running']:return jsonify({'error':'Finish the current search before changing settings.'}),409
    previous=load_config()
    cfg={**previous,**data}
    try:
        for key in ('min_year', 'max_year'):
            value = cfg[key]
            if isinstance(value, bool) or not re.fullmatch(r'\d{4}', str(value)):
                raise ValueError('Enter valid four-digit model years.')
            cfg[key] = int(value)
        if not 1980 <= cfg['min_year'] <= cfg['max_year'] <= datetime.now().year + 1:
            raise ValueError('Model years must be in ascending order, from 1980 through next year.')
        radius=int(cfg['radius'])
        if not 1<=radius<=250:raise ValueError('Radius must be between 1 and 250 miles.')
        cfg['radius']=radius
        text=str(cfg.get('location_text') or '').strip()
        if not text:raise ValueError('Enter a US address or ZIP code.')
        cfg['location_text']=text
        if text!=previous.get('resolved_input') or not valid_location(previous):
            lat,lon,label=geo_distance.geocode(text)
            cfg.update(latitude=lat,longitude=lon,resolved_location=label,resolved_input=text)
        else:
            for key in ('latitude','longitude','resolved_location','resolved_input'):cfg[key]=previous[key]
        if not valid_location(cfg):raise ValueError('Invalid location returned by lookup.')
    except ValueError as e:return jsonify({'error':str(e)}),400
    except Exception:return jsonify({'error':'Location lookup failed. Check your internet connection and try a valid US ZIP or full address.'}),400
    cfg=save_config(cfg)
    return jsonify({"ok": True, "config": cfg})

@app.post("/api/select")
def api_select():
    data = request.get_json(force=True)
    with connect() as c:
        c.execute("UPDATE listings SET selected=? WHERE id=?", (1 if data.get("selected") else 0, int(data["id"])))
    return jsonify({"ok": True})

@app.post("/api/select-many")
def api_select_many():
    data = request.get_json(force=True)
    with connect() as c: c.executemany("UPDATE listings SET selected=? WHERE id=?", [(int(bool(data.get("selected"))),int(x)) for x in data.get("ids",[])])
    return jsonify({"ok": True})

@app.get("/api/status")
def api_status():
    with lock:
        return jsonify({**state, "total": len(get_listings())})

@app.post("/api/search")
def api_search():
    cfg = load_config()
    if not cfg.get("marketplace_authorized"):
        return jsonify({"error":"Live search is locked. Confirm in Settings that you have the required permission for automated Marketplace access."}), 403
    if not cfg.get("models"):
        return jsonify({"error":"Select at least one vehicle model."}), 400
    if not valid_location(cfg) or not cfg.get('resolved_input') or cfg.get('resolved_input')!=cfg.get('location_text'):
        return jsonify({"error":"Enter an address or ZIP in Search settings and save it first."}), 400
    if not geo_distance.places():
        return jsonify({"error":"City distance data is unavailable. Run install.bat again before searching."}), 400
    with lock:
        if state["running"]: return jsonify({"error":"A search is already running."}), 409
        if draft_process is not None and draft_process.poll() is None: return jsonify({"error":"Close the visible draft browser before searching."}),409
        state["running"] = True
        state["status"] = "Starting authorized search…"
        state["logs"] = []
    threading.Thread(target=live_search_worker, args=(cfg,), daemon=True).start()
    return jsonify({"ok":True})


@app.get("/api/activity")
def api_activity():
    with lock: return jsonify({"events": list(state["activity"]), "running": state["running"], "status": state["status"]})

@app.get("/api/messages")
def api_messages():
    rows=get_listings()
    with connect() as c: contacts=[dict(r) for r in c.execute("SELECT * FROM contacts")]
    index,by_url=contact_lookup(rows,contacts)
    out=[]
    for row in rows:
        key=seller_key_for(row); contact=contact_for(row,index,by_url)
        out.append({**row,"contact_key":key,"already_messaged":bool(contact),"contacted_at":contact["contacted_at"] if contact else None})
    return jsonify({"listings":out,"total":len(out),"messaged":sum(1 for r in out if r["already_messaged"]), "history":contacts,"message_template":load_config().get("message_template","")})

@app.post("/api/message-template")
def api_message_template():
    cfg=load_config(); cfg["message_template"]=str(request.get_json(force=True).get("message",""))[:5000]
    save_config(cfg); return jsonify({"ok":True})

@app.post("/api/contact/mark-sent")
def api_mark_sent():
    data=request.get_json(force=True)
    if data.get("manual_confirmation") is not True:
        return jsonify({"error":"Confirm only after you personally sent the message in Facebook."}),400
    all_rows=get_listings()
    rows=[r for r in all_rows if r["id"]==int(data["id"])]
    if not rows:return jsonify({"error":"Listing not found"}),404
    row=rows[0]; key=seller_key_for(row); now=datetime.now().isoformat(timespec="seconds")
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        contacts=[dict(r) for r in c.execute("SELECT * FROM contacts")]
        index,by_url=contact_lookup(all_rows,contacts)
        if contact_for(row,index,by_url): return jsonify({"ok":True,"already_messaged":True})
        c.execute("INSERT OR IGNORE INTO contacts VALUES (?,?,?,?,?,?)",(key,row.get("seller") or "Unknown",canonical_listing_url(row.get("url")) or row.get("url"),row.get("title"),str(data.get("message",""))[:5000],now))
    add_activity("Manually confirmed sent: "+str(row.get("title") or "listing"),"success", "messages")
    return jsonify({"ok":True})

draft_process = None

def draft_monitor(proc, title):
    global draft_process
    try:
        for line in proc.stdout:
            line=line.strip()
            if line: add_activity(line,"info","messages")
        code=proc.wait()
        if code: add_activity("Draft browser ended with an error. Use the ordinary listing link.","warning","messages")
    finally:
        with lock:
            if draft_process is proc: draft_process=None

@app.post("/api/contact/prepare-draft")
def api_prepare_draft():
    global draft_process
    data=request.get_json(force=True)
    if data.get("manual_confirmation") is not True:
        return jsonify({"error":"Enable manual review and choose an individual listing."}),400
    if not load_config().get("marketplace_authorized"):
        return jsonify({"error":"Authorized browser access must be enabled in Search settings."}),403
    rows=get_listings(); row=next((r for r in rows if r["id"]==int(data["id"])),None)
    if not row: return jsonify({"error":"Listing no longer exists."}),404
    target=canonical_listing_url(row.get("url")); message=str(data.get("message", "")).strip()
    if not target or not message or len(message)>5000: return jsonify({"error":"A valid listing and message (up to 5,000 characters) are required."}),400
    with connect() as c: contacts=[dict(r) for r in c.execute("SELECT * FROM contacts")]
    index,by_url=contact_lookup(rows,contacts)
    if contact_for(row,index,by_url): return jsonify({"error":"Already messaged; no draft opened."}),409
    with lock:
        if state["running"]: return jsonify({"error":"Finish the search first so the browser profile is available."}),409
        if draft_process is not None and draft_process.poll() is None: return jsonify({"error":"Close the previous visible draft browser first."}),409
        try:
            proc=subprocess.Popen([sys.executable,"-u",str(BASE/"draft_browser.py")],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",cwd=str(BASE))
            draft_process=proc
            proc.stdin.write(json.dumps({"url":target,"message":message})); proc.stdin.close()
        except Exception as e: return jsonify({"error":"Could not open draft browser: "+str(e)}),500
    threading.Thread(target=draft_monitor,args=(proc,row.get("title")),daemon=True).start()
    return jsonify({"ok":True})

@app.post("/api/listings/delete")
def api_delete_listings():
    ids=[int(x) for x in request.get_json(force=True).get("ids",[])]
    with connect() as c:c.executemany("DELETE FROM listings WHERE id=?",[(x,) for x in ids])
    add_activity(f"Deleted {len(ids)} listing(s).","warning")
    return jsonify({"ok":True,"deleted":len(ids)})

@app.post("/api/contacts/delete")
def api_delete_contacts():
    data=request.get_json(force=True)
    with connect() as c:
        if data.get("all"):c.execute("DELETE FROM contacts")
        else:c.executemany("DELETE FROM contacts WHERE seller_key=?",[(str(k),) for k in data.get("keys",[])])
    add_activity("Contact history updated/deleted.","warning", "messages")
    return jsonify({"ok":True})
if __name__ == "__main__":
    init_db()
    import webbrowser, threading as th, time
    th.Timer(1.1, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
