import hmac, time, re
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import wraps
from flask import Flask, jsonify, request, session, send_from_directory
from apscheduler.schedulers.background import BackgroundScheduler
import config, api, database as db

app = Flask(__name__, static_folder="static")
app.secret_key = config.SECRET_KEY
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
db.init_db()

REWARDS = [("Day 1", "25 MB"), ("Day 2", "50 MB"), ("Day 3", "100 MB"), ("Day 4", "120 MB"),
           ("Day 5", "150 MB"), ("Day 6", "175 MB"), ("Day 7", "200 MB")]
_hits = {}

def limited(key, n, secs):
    t = time.time()
    h = [x for x in _hits.get(key, []) if t - x < secs]
    if len(h) >= n:
        _hits[key] = h
        return True
    h.append(t); _hits[key] = h
    return False

def out(ok=True, msg="", data=None, code=200):
    return jsonify(success=ok, message=msg, data=data), code

def norm(num):
    n = re.sub(r"\D", "", num or "")
    if n.startswith("92") and len(n) == 12: n = "0" + n[2:]
    return n if re.fullmatch(r"03\d{9}", n) else None

def user_req(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("uid"): return out(False, "Please login first", code=401)
        return f(*a, **k)
    return w

def admin_req(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"): return out(False, "Admin login required", code=401)
        return f(*a, **k)
    return w

def acc_or_404(aid):
    return db.get_account(session["uid"], aid)

@app.get("/")
def home(): return send_from_directory("static", "index.html")

# ---------------- user auth ----------------
@app.post("/api/otp/send")
def otp_send():
    num = norm((request.json or {}).get("number"))
    if not num: return out(False, "Valid Jazz number likho (03XXXXXXXXX)", code=400)
    if limited(("otp", request.remote_addr), 5, 600): return out(False, "Bohat zyada koshish, 10 minute baad try karo", code=429)
    r = api.send_otp(num)
    return out(bool(r.get("success")), r.get("message", ""))

@app.post("/api/otp/verify")
def otp_verify():
    j = request.json or {}
    num, otp = norm(j.get("number")), str(j.get("otp", "")).strip()
    if not num or not re.fullmatch(r"\d{4,6}", otp): return out(False, "Number ya OTP ghalat hai", code=400)
    if limited(("ver", request.remote_addr), 10, 600): return out(False, "Bohat zyada koshish", code=429)
    r = api.verify_otp(num, otp)
    if not r.get("success"): return out(False, r.get("message", "OTP verify nahi hua"))
    uid = session.get("uid") or int(num)
    db.upsert_user(uid, "web")
    ok, msg = db.add_account(uid, num, (r.get("data") or {}).get("msisdn", ""))
    session.permanent = True
    session["uid"] = uid
    return out(True, "Login successful" if ok else msg)

@app.post("/api/logout")
def logout():
    session.clear(); return out()

@app.get("/api/me")
def me():
    return out(True, "", {"user": bool(session.get("uid")), "admin": bool(session.get("admin"))})

# ---------------- user features ----------------
@app.get("/api/rewards")
def rewards(): return out(True, "", [{"day": d, "reward": r} for d, r in REWARDS])

@app.get("/api/accounts")
@user_req
def accounts():
    return out(True, "", {"accounts": db.get_accounts(session["uid"]), "stats": db.user_stats(session["uid"]),
                          "logs": db.get_claim_logs(session["uid"], 20), "max": config.MAX_ACCOUNTS})

@app.post("/api/accounts/<int:aid>/<action>")
@user_req
def account_action(aid, action):
    a = acc_or_404(aid)
    if not a: return out(False, "Number nahi mila", code=404)
    j = request.json or {}
    if action == "check":
        r = api.check_rewards(a["number"]); return out(bool(r.get("success")), r.get("message", ""), r.get("data"))
    if action == "claim":
        r = api.claim_reward(a["number"])
        if r.get("success"):
            db.bump_claim(a["chat_id"], aid, (r.get("data") or {}).get("reward", "—"), "manual")
        return out(bool(r.get("success")), r.get("message", ""), r.get("data"))
    if action == "toggle":
        db.toggle_auto_claim(a["chat_id"], aid); return out(True, "Auto-claim updated")
    if action == "schedule":
        h, m = int(j.get("hour", 0)), int(j.get("minute", 0))
        if not (0 <= h < 24 and 0 <= m < 60): return out(False, "Ghalat time", code=400)
        db.set_schedule(a["chat_id"], aid, h, m); return out(True, "Time saved")
    if action == "label":
        db.set_label(a["chat_id"], aid, str(j.get("label", ""))[:30]); return out(True, "Name saved")
    if action == "remove":
        api.logout(a["number"]); db.remove_account(a["chat_id"], aid); return out(True, "Number logout ho gaya")
    return out(False, "Unknown action", code=404)

# ---------------- admin ----------------
@app.post("/api/admin/login")
def admin_login():
    if not config.ADMIN_CODE: return out(False, "Server par ADMIN_CODE set nahi hai", code=503)
    if limited(("adm", request.remote_addr), 5, 900): return out(False, "Bohat zyada koshish, 15 minute baad try karo", code=429)
    code = str((request.json or {}).get("code", ""))
    if not hmac.compare_digest(code.encode(), config.ADMIN_CODE.encode()): return out(False, "Ghalat code", code=403)
    session["admin"] = True; return out(True, "Welcome Admin")

@app.post("/api/admin/logout")
def admin_logout():
    session.pop("admin", None); return out()

@app.get("/api/admin/overview")
@admin_req
def admin_overview():
    return out(True, "", {"summary": db.admin_summary(), "users": db.admin_users(100),
                          "accounts": db.admin_accounts(200), "logs": db.admin_claim_logs(60)})

@app.post("/api/admin/accounts/<int:aid>/<action>")
@admin_req
def admin_account(aid, action):
    a = db.admin_get_account(aid)
    if not a: return out(False, "Number nahi mila", code=404)
    if action == "toggle": db.admin_toggle_auto(aid); return out(True, "Auto-claim updated")
    if action == "remove": db.admin_remove_account(aid); return out(True, "Number remove ho gaya")
    if action == "check":
        r = api.check_rewards(a["number"]); return out(bool(r.get("success")), r.get("message", ""), r.get("data"))
    if action == "claim":
        r = api.claim_reward(a["number"])
        if r.get("success"): db.bump_claim(a["chat_id"], aid, (r.get("data") or {}).get("reward", "—"), "admin")
        return out(bool(r.get("success")), r.get("message", ""), r.get("data"))
    return out(False, "Unknown action", code=404)

# ---------------- auto-claim scheduler ----------------
def tick():
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    for a in db.all_active_accounts():
        if a["claim_hour"] == now.hour and a["claim_minute"] == now.minute:
            r = api.claim_reward(a["number"])
            if r.get("success"):
                db.bump_claim(a["chat_id"], a["id"], (r.get("data") or {}).get("reward", "—"), "auto")

sched = BackgroundScheduler(timezone=config.TIMEZONE)
sched.add_job(tick, "cron", minute="*", id="tick", max_instances=1, coalesce=True)
sched.start()

if __name__ == "__main__":
    app.run("0.0.0.0", config.PORT)
