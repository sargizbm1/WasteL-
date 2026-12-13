import os, sqlite3, threading, time, requests
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from telethon.sync import TelegramClient
from telethon.errors import SessionPasswordNeededError

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "control_center.db")
SESSION_FILE = os.path.join(BASE, "telegram_user")
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "replace-this-secret-before-deployment")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-me-now")
API_ID = os.environ.get("TELEGRAM_API_ID", "")
API_HASH = os.environ.get("TELEGRAM_API_HASH", "")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

pending_client = None
pending_phone = None
db_lock = threading.Lock()

def db():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS schedules(
          id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, destination TEXT NOT NULL,
          message TEXT NOT NULL, run_at TEXT NOT NULL, repeat_seconds INTEGER DEFAULT 0,
          status TEXT DEFAULT 'scheduled', last_error TEXT DEFAULT '')""")
        c.execute("""CREATE TABLE IF NOT EXISTS activity(
          id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, category TEXT, detail TEXT, status TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS destinations(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, chat_id TEXT UNIQUE, kind TEXT DEFAULT 'bot')""")
        c.execute("""CREATE TABLE IF NOT EXISTS automations(
          id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT, reply TEXT, enabled INTEGER DEFAULT 1)""")

def log(category, detail, status="info"):
    with db() as c:
        c.execute("INSERT INTO activity(created_at,category,detail,status) VALUES(?,?,?,?)",
                  (datetime.now(timezone.utc).isoformat(), category, detail, status))

def authorized(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return jsonify({"error":"Please log in first."}), 401
        return fn(*args, **kwargs)
    return wrapper

def get_user_client():
    if not API_ID or not API_HASH:
        raise RuntimeError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH in your .env file first.")
    client = TelegramClient(SESSION_FILE, int(API_ID), API_HASH)
    client.connect()
    return client

def send_message(account, destination, message):
    if account == "personal":
        client = get_user_client()
        try:
            if not client.is_user_authorized():
                raise RuntimeError("Personal Telegram account is not connected yet.")
            client.send_message(destination, message)
        finally:
            client.disconnect()
    elif account == "bot":
        if not BOT_TOKEN:
            raise RuntimeError("Set TELEGRAM_BOT_TOKEN in your .env file first.")
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                          json={"chat_id": destination, "text": message}, timeout=20)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram Bot API error"))
    else:
        raise RuntimeError("Unknown Telegram account type.")

def scheduler_loop():
    while True:
        now = datetime.now(timezone.utc)
        with db() as c:
            due = c.execute("SELECT * FROM schedules WHERE status='scheduled' AND run_at<=?",
                            (now.isoformat(),)).fetchall()
        for item in due:
            try:
                send_message(item["account"], item["destination"], item["message"])
                if item["repeat_seconds"] and int(item["repeat_seconds"]) > 0:
                    next_time = datetime.now(timezone.utc).timestamp() + int(item["repeat_seconds"])
                    next_iso = datetime.fromtimestamp(next_time, timezone.utc).isoformat()
                    with db() as c:
                        c.execute("UPDATE schedules SET run_at=?, last_error='' WHERE id=?",
                                  (next_iso, item["id"]))
                else:
                    with db() as c:
                        c.execute("UPDATE schedules SET status='sent', last_error='' WHERE id=?",
                                  (item["id"],))
                log("Scheduler", f"Sent scheduled {item['account']} message to {item['destination']}", "success")
            except Exception as e:
                with db() as c:
                    c.execute("UPDATE schedules SET status='error', last_error=? WHERE id=?",
                              (str(e)[:500], item["id"]))
                log("Scheduler", f"Message #{item['id']}: {e}", "error")
        time.sleep(10)

@app.route("/")
def index():
    return render_template("index.html")

@app.post("/api/login")
def login():
    data = request.get_json(force=True)
    if data.get("password") == ADMIN_PASSWORD:
        session["logged_in"] = True
        return jsonify({"ok": True})
    return jsonify({"error":"Incorrect password."}), 403

@app.post("/api/logout")
@authorized
def logout():
    session.clear()
    return jsonify({"ok": True})

@app.get("/api/status")
@authorized
def status():
    user_connected = False
    if API_ID and API_HASH and os.path.exists(SESSION_FILE + ".session"):
        try:
            cl = get_user_client()
            user_connected = cl.is_user_authorized()
            cl.disconnect()
        except Exception:
            pass
    with db() as c:
        scheduled = c.execute("SELECT COUNT(*) n FROM schedules WHERE status='scheduled'").fetchone()["n"]
        sent = c.execute("SELECT COUNT(*) n FROM schedules WHERE status='sent'").fetchone()["n"]
        auto_count = c.execute("SELECT COUNT(*) n FROM automations WHERE enabled=1").fetchone()["n"]
    return jsonify({"personal_connected":user_connected, "bot_configured":bool(BOT_TOKEN),
                    "scheduled":scheduled, "sent":sent, "automations":auto_count,
                    "api_configured":bool(API_ID and API_HASH)})

@app.post("/api/connect/request-code")
@authorized
def request_code():
    global pending_client, pending_phone
    data = request.get_json(force=True)
    phone = (data.get("phone") or "").strip()
    if not phone:
        return jsonify({"error":"Enter your phone number in international format."}), 400
    try:
        if not API_ID or not API_HASH:
            raise RuntimeError("Add TELEGRAM_API_ID and TELEGRAM_API_HASH to .env first.")
        pending_client = TelegramClient(SESSION_FILE, int(API_ID), API_HASH)
        pending_client.connect()
        pending_client.send_code_request(phone)
        pending_phone = phone
        return jsonify({"ok":True, "message":"Login code requested. Check Telegram or SMS."})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.post("/api/connect/verify")
@authorized
def verify_code():
    global pending_client, pending_phone
    data = request.get_json(force=True)
    if not pending_client or not pending_phone:
        return jsonify({"error":"Request a login code first."}), 400
    try:
        pending_client.sign_in(phone=pending_phone, code=(data.get("code") or "").strip())
        pending_client.disconnect()
        pending_client = None
        pending_phone = None
        log("Account", "Personal Telegram account connected", "success")
        return jsonify({"ok":True})
    except SessionPasswordNeededError:
        return jsonify({"needs_password":True})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.post("/api/connect/2fa")
@authorized
def verify_2fa():
    global pending_client, pending_phone
    try:
        pending_client.sign_in(password=request.get_json(force=True).get("password",""))
        pending_client.disconnect()
        pending_client = None
        pending_phone = None
        log("Account", "Personal Telegram account connected with 2-step verification", "success")
        return jsonify({"ok":True})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.get("/api/dialogs")
@authorized
def dialogs():
    try:
        cl = get_user_client()
        if not cl.is_user_authorized():
            cl.disconnect()
            return jsonify({"error":"Connect your personal account first."}), 400
        result = []
        for d in cl.iter_dialogs(limit=80):
            result.append({"name":d.name or str(d.id), "id":str(d.id), "username":getattr(d.entity,"username",None)})
        cl.disconnect()
        return jsonify({"dialogs":result})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.post("/api/send")
@authorized
def send_now():
    data = request.get_json(force=True)
    try:
        send_message(data.get("account"), str(data.get("destination","")).strip(), data.get("message",""))
        log("Message", f"Sent {data.get('account')} message to {data.get('destination')}", "success")
        return jsonify({"ok":True})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.get("/api/schedules")
@authorized
def schedules():
    with db() as c:
        rows = c.execute("SELECT * FROM schedules ORDER BY run_at DESC LIMIT 100").fetchall()
    return jsonify({"items":[dict(r) for r in rows]})

@app.post("/api/schedules")
@authorized
def add_schedule():
    data = request.get_json(force=True)
    try:
        account = data["account"]
        destination = str(data["destination"]).strip()
        message = data["message"].strip()
        run_at = datetime.fromisoformat(data["run_at"].replace("Z","+00:00"))
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=timezone.utc)
        repeat = max(0, min(int(data.get("repeat_seconds") or 0), 31536000))
        if account not in ("personal","bot") or not destination or not message:
            raise ValueError("Choose an account, destination and message.")
        with db() as c:
            cur = c.execute("INSERT INTO schedules(account,destination,message,run_at,repeat_seconds) VALUES(?,?,?,?,?)",
                            (account,destination,message,run_at.astimezone(timezone.utc).isoformat(),repeat))
            sid = cur.lastrowid
        log("Scheduler", f"Scheduled message #{sid}", "success")
        return jsonify({"ok":True,"id":sid})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.delete("/api/schedules/<int:sid>")
@authorized
def delete_schedule(sid):
    with db() as c:
        c.execute("UPDATE schedules SET status='cancelled' WHERE id=? AND status='scheduled'", (sid,))
    return jsonify({"ok":True})

@app.get("/api/destinations")
@authorized
def destinations():
    with db() as c:
        rows = c.execute("SELECT * FROM destinations ORDER BY name").fetchall()
    return jsonify({"items":[dict(r) for r in rows]})

@app.post("/api/destinations")
@authorized
def add_destination():
    data = request.get_json(force=True)
    try:
        with db() as c:
            c.execute("INSERT INTO destinations(name,chat_id,kind) VALUES(?,?,?)",
                      (data.get("name","").strip(), str(data.get("chat_id","")).strip(), data.get("kind","bot")))
        return jsonify({"ok":True})
    except Exception as e:
        return jsonify({"error":str(e)}), 400

@app.get("/api/automations")
@authorized
def automations():
    with db() as c:
        rows = c.execute("SELECT * FROM automations ORDER BY id DESC").fetchall()
    return jsonify({"items":[dict(r) for r in rows]})

@app.post("/api/automations")
@authorized
def add_automation():
    data = request.get_json(force=True)
    keyword, reply = data.get("keyword","").strip(), data.get("reply","").strip()
    if not keyword or not reply:
        return jsonify({"error":"Enter a keyword and reply."}), 400
    with db() as c:
        c.execute("INSERT INTO automations(keyword,reply) VALUES(?,?)",(keyword,reply))
    log("Automation", f"Created keyword rule: {keyword}", "success")
    return jsonify({"ok":True, "note":"Rule saved. Incoming-message processing is a next integration step; this starter currently stores rules only."})

@app.get("/api/activity")
@authorized
def activity():
    with db() as c:
        rows = c.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 30").fetchall()
    return jsonify({"items":[dict(r) for r in rows]})

if __name__ == "__main__":
    init_db()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)), debug=False)
