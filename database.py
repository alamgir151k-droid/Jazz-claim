import os, sqlite3, threading
from datetime import datetime, timezone

DB_PATH = os.environ.get("DATABASE_PATH", "jazz_bot.db")
_lock = threading.RLock()


def now():
    return datetime.now(timezone.utc).isoformat()


def q(sql, args=(), one=False, write=False):
    with _lock:
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        try:
            cur = c.execute(sql, args)
            if write:
                c.commit()
                return cur.rowcount
            rows = [dict(r) for r in cur.fetchall()]
            return (rows[0] if rows else None) if one else rows
        finally:
            c.close()


def init_db():
    q("""CREATE TABLE IF NOT EXISTS users (
        chat_id INTEGER PRIMARY KEY, username TEXT DEFAULT '',
        joined INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT)""", write=True)
    q("""CREATE TABLE IF NOT EXISTS accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
        number TEXT NOT NULL, msisdn TEXT DEFAULT '', label TEXT DEFAULT '',
        auto_claim INTEGER DEFAULT 0, claim_hour INTEGER DEFAULT 0,
        claim_minute INTEGER DEFAULT 0, total_claims INTEGER DEFAULT 0,
        last_reward TEXT DEFAULT '', last_claim_at TEXT, created_at TEXT,
        updated_at TEXT, UNIQUE(chat_id, number))""", write=True)
    q("""CREATE TABLE IF NOT EXISTS otp_steps (
        chat_id INTEGER PRIMARY KEY, number TEXT, step TEXT, extra TEXT,
        created_at TEXT, updated_at TEXT)""", write=True)
    q("""CREATE TABLE IF NOT EXISTS claim_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
        account_id INTEGER, number TEXT, reward TEXT,
        source TEXT DEFAULT 'manual', claimed_at TEXT)""", write=True)


def upsert_user(chat_id, username=""):
    t = now()
    q("""INSERT INTO users (chat_id, username, joined, created_at, updated_at)
         VALUES (?,?,1,?,?) ON CONFLICT(chat_id) DO UPDATE SET
         username=excluded.username, updated_at=excluded.updated_at""",
      (int(chat_id), username, t, t), write=True)


def add_account(chat_id, number, msisdn=""):
    if q("SELECT 1 FROM accounts WHERE chat_id=? AND number=?", (chat_id, number), one=True):
        return True, "Number pehle se added hai"
    n = q("SELECT COUNT(*) AS n FROM accounts WHERE chat_id=?", (chat_id,), one=True)["n"]
    if n >= 10:
        return False, "Maximum 10 numbers"
    t = now()
    q("""INSERT INTO accounts (chat_id, number, msisdn, created_at, updated_at)
         VALUES (?,?,?,?,?)""", (chat_id, number, msisdn, t, t), write=True)
    return True, "Number add ho gaya"


def get_accounts(chat_id):
    return q("SELECT * FROM accounts WHERE chat_id=? ORDER BY id", (int(chat_id),))


def get_account(chat_id, account_id):
    return q("SELECT * FROM accounts WHERE chat_id=? AND id=?", (int(chat_id), account_id), one=True)


def remove_account(chat_id, account_id):
    return q("DELETE FROM accounts WHERE chat_id=? AND id=?", (int(chat_id), account_id), write=True) > 0


def toggle_auto_claim(chat_id, account_id):
    q("""UPDATE accounts SET auto_claim = 1 - auto_claim, updated_at=?
         WHERE chat_id=? AND id=?""", (now(), int(chat_id), account_id), write=True)


def set_schedule(chat_id, account_id, hour, minute):
    q("""UPDATE accounts SET claim_hour=?, claim_minute=?, updated_at=?
         WHERE chat_id=? AND id=?""", (hour, minute, now(), int(chat_id), account_id), write=True)


def set_label(chat_id, account_id, label):
    q("UPDATE accounts SET label=?, updated_at=? WHERE chat_id=? AND id=?",
      (label, now(), int(chat_id), account_id), write=True)


def bump_claim(chat_id, account_id, reward, source="manual"):
    t = now()
    a = q("SELECT number FROM accounts WHERE id=?", (account_id,), one=True)
    q("""UPDATE accounts SET total_claims = total_claims + 1, last_reward=?,
         last_claim_at=?, updated_at=? WHERE id=?""", (reward, t, t, account_id), write=True)
    q("""INSERT INTO claim_logs (chat_id, account_id, number, reward, source, claimed_at)
         VALUES (?,?,?,?,?,?)""",
      (int(chat_id), account_id, a["number"] if a else "", reward, source, t), write=True)


def get_claim_logs(chat_id, limit=50):
    return q("SELECT * FROM claim_logs WHERE chat_id=? ORDER BY id DESC LIMIT ?",
             (int(chat_id), limit))


def user_stats(chat_id):
    a = q("""SELECT COUNT(*) AS total, COALESCE(SUM(total_claims),0) AS claims
             FROM accounts WHERE chat_id=?""", (int(chat_id),), one=True)
    l = q("SELECT COUNT(*) AS logs FROM claim_logs WHERE chat_id=?", (int(chat_id),), one=True)
    return {"total": a["total"], "claims": a["claims"], "logs": l["logs"]}


def all_active_accounts():
    return q("SELECT * FROM accounts WHERE auto_claim=1 ORDER BY claim_hour, claim_minute, id")


# ---------------- admin ----------------
def admin_summary():
    one = lambda s: q(s, one=True)["n"] or 0
    return {
        "users": one("SELECT COUNT(*) AS n FROM users"),
        "accounts": one("SELECT COUNT(*) AS n FROM accounts"),
        "auto_claim": one("SELECT COUNT(*) AS n FROM accounts WHERE auto_claim=1"),
        "claims": one("SELECT COALESCE(SUM(total_claims),0) AS n FROM accounts"),
        "logs": one("SELECT COUNT(*) AS n FROM claim_logs"),
        "pending": one("SELECT COUNT(*) AS n FROM otp_steps WHERE step IS NOT NULL AND step!=''"),
    }


def admin_users(limit=100):
    return q("""SELECT u.chat_id, u.username, u.created_at, COUNT(a.id) AS accounts,
                COALESCE(SUM(a.total_claims),0) AS claims
                FROM users u LEFT JOIN accounts a ON a.chat_id=u.chat_id
                GROUP BY u.chat_id ORDER BY u.created_at DESC LIMIT ?""", (limit,))


def admin_accounts(limit=200):
    return q("SELECT * FROM accounts ORDER BY updated_at DESC LIMIT ?", (limit,))


def admin_get_account(account_id):
    return q("SELECT * FROM accounts WHERE id=?", (account_id,), one=True)


def admin_toggle_auto(account_id):
    q("UPDATE accounts SET auto_claim = 1 - auto_claim, updated_at=? WHERE id=?",
      (now(), account_id), write=True)


def admin_remove_account(account_id):
    return q("DELETE FROM accounts WHERE id=?", (account_id,), write=True) > 0


def admin_claim_logs(limit=60):
    return q("SELECT * FROM claim_logs ORDER BY id DESC LIMIT ?", (limit,))
