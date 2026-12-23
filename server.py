#!/usr/bin/env python3
"""Сайт Minecraft-сервера с чатом. Только стандартная библиотека Python 3.8+."""
import hashlib, hmac, json, os, re, secrets, sqlite3, sys, threading, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "site.db"))
OWNER = "glitch"
SESSION_TTL = 30 * 86400
FRAMES = {"none", "gold", "neon", "ice", "fire", "rainbow", "emerald"}
FILES = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
         "/app.js": ("app.js", "application/javascript")}

lock = threading.RLock()
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS privileges(id INTEGER PRIMARY KEY, name TEXT UNIQUE, icon TEXT, color TEXT,
  frame TEXT, price TEXT, description TEXT, can_delete INTEGER, can_mute INTEGER);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, nick TEXT UNIQUE COLLATE NOCASE, pw TEXT,
  color TEXT DEFAULT '#7dd3fc', priv_id INTEGER, muted_until REAL DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires REAL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
""")

def q(sql, args=()):
    with lock:
        cur = db.execute(sql, args)
        rows = cur.fetchall()
        db.commit()
        return rows

def one(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return salt.hex() + ":" + h.hex()

def check_pw(pw, stored):
    return hmac.compare_digest(hash_pw(pw, bytes.fromhex(stored.split(":")[0])), stored)

def init_owner(reset=False):
    exists = one("SELECT id FROM users WHERE nick=?", (OWNER,))
    if exists and not reset:
        return
    pw = os.environ.get("OWNER_PASSWORD") or secrets.token_urlsafe(10)
    if exists:
        q("UPDATE users SET pw=? WHERE id=?", (hash_pw(pw), exists["id"]))
        q("DELETE FROM sessions WHERE user_id=?", (exists["id"],))
    else:
        q("INSERT INTO users(nick,pw,color,created) VALUES(?,?,?,?)", (OWNER, hash_pw(pw), "#c084fc", time.time()))
    if not os.environ.get("OWNER_PASSWORD"):
        with open(os.path.join(BASE, "owner_password.txt"), "w", encoding="utf-8") as f:
            f.write(f"Ник: {OWNER}\nПароль: {pw}\n")
        print(f"\n  АККАУНТ СОЗДАТЕЛЯ -> ник: {OWNER}  пароль: {pw}\n  (записан в owner_password.txt)\n")

hits = {}
def limited(key, count, per):
    now = time.time()
    with lock:
        if len(hits) > 5000:
            hits.clear()
        recent = [t for t in hits.get(key, []) if now - t < per]
        hits[key] = recent + [now] if len(recent) < count else recent
        return len(recent) >= count

class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code

def public_user(u):
    p = one("SELECT * FROM privileges WHERE id=?", (u["priv_id"],)) if u["priv_id"] else None
    owner = u["nick"].lower() == OWNER
    return {"id": u["id"], "nick": u["nick"], "color": u["color"], "owner": owner,
            "priv": dict(p) if p else None,
            "can_delete": owner or bool(p and p["can_delete"]),
            "can_mute": owner or bool(p and p["can_mute"]),
            "muted_until": u["muted_until"]}

def need(user):
    if not user:
        raise ApiError("Сначала войди в аккаунт", 401)
    return user

def need_owner(user):
    if need(user)["nick"].lower() != OWNER:
        raise ApiError("Только для создателя", 403)

def valid_color(c):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(c)):
        raise ApiError("Неверный цвет")
    return c

def text_field(d, key, limit, required=False):
    v = str(d.get(key, "")).strip()[:limit]
    if required and not v:
        raise ApiError("Заполни все обязательные поля")
    return v

def can_moderate(actor, target):
    """Создателя не трогает никто; модераторы не трогают друг друга."""
    if actor["nick"].lower() == OWNER:
        return target["nick"].lower() != OWNER
    t = public_user(target)
    return not (t["owner"] or t["can_delete"] or t["can_mute"])

def new_session(uid):
    token = secrets.token_urlsafe(32)
    q("DELETE FROM sessions WHERE expires<?", (time.time(),))
    q("INSERT INTO sessions VALUES(?,?,?)", (token, uid, time.time() + SESSION_TTL))
    return token

def api(method, path, data, user, ip, params):
    """Возвращает (ответ, новый_токен_или_None)."""
    if method == "GET" and path == "/api/state":
        settings = {r["key"]: r["value"] for r in q("SELECT * FROM settings")}
        return {"me": public_user(user) if user else None,
                "site": {"name": settings.get("name", "GLITCH CRAFT"), "ip": settings.get("ip", "play.example.com")},
                "privileges": [dict(r) for r in q("SELECT * FROM privileges ORDER BY id")]}, None
    if method == "GET" and path == "/api/chat":
        rows = q("SELECT m.id mid, m.text, m.created, u.* FROM messages m JOIN users u ON u.id=m.user_id "
                 "ORDER BY m.id DESC LIMIT 80")
        return {"messages": [{"id": r["mid"], "text": r["text"], "time": r["created"],
                              "user": public_user(r)} for r in reversed(rows)]}, None
    if method == "GET" and path == "/api/users":
        search = "%" + params.get("q", [""])[0][:20] + "%"
        return {"users": [public_user(r) for r in
                          q("SELECT * FROM users WHERE nick LIKE ? ORDER BY created LIMIT 100", (search,))]}, None
    if method != "POST":
        raise ApiError("Не найдено", 404)

    if path == "/api/register":
        if limited(("reg", ip), 20, 3600):
            raise ApiError("Слишком много регистраций, подожди", 429)
        nick, pw = str(data.get("nick", "")), str(data.get("password", ""))
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", nick):
            raise ApiError("Ник: 3-16 символов, латиница, цифры и _")
        if not 6 <= len(pw) <= 100:
            raise ApiError("Пароль: от 6 символов")
        try:
            q("INSERT INTO users(nick,pw,created) VALUES(?,?,?)", (nick, hash_pw(pw), time.time()))
        except sqlite3.IntegrityError:
            raise ApiError("Этот ник уже занят")
        return {"ok": True}, new_session(one("SELECT id FROM users WHERE nick=?", (nick,))["id"])
    if path == "/api/login":
        nick = str(data.get("nick", ""))[:16]
        if limited(("login", ip, nick.lower()), 8, 300):
            raise ApiError("Слишком много попыток, подожди 5 минут", 429)
        u = one("SELECT * FROM users WHERE nick=?", (nick,))
        if not u or not check_pw(str(data.get("password", ""))[:100], u["pw"]):
            raise ApiError("Неверный ник или пароль", 401)
        return {"ok": True}, new_session(u["id"])

    need(user)
    if path == "/api/logout":
        q("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        return {"ok": True}, ""
    if path == "/api/color":
        q("UPDATE users SET color=? WHERE id=?", (valid_color(data.get("color")), user["id"]))
    elif path == "/api/password":
        pw = str(data.get("password", ""))
        if not 6 <= len(pw) <= 100:
            raise ApiError("Пароль: от 6 символов")
        if not check_pw(str(data.get("old", ""))[:100], user["pw"]):
            raise ApiError("Старый пароль неверный")
        q("UPDATE users SET pw=? WHERE id=?", (hash_pw(pw), user["id"]))
        q("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        return {"ok": True}, new_session(user["id"])
    elif path == "/api/send":
        if user["muted_until"] > time.time():
            raise ApiError(f"Ты в муте ещё {int((user['muted_until'] - time.time()) / 60) + 1} мин.", 403)
        if limited(("msg", user["id"]), 5, 8):
            raise ApiError("Не так быстро!", 429)
        q("INSERT INTO messages(user_id,text,created) VALUES(?,?,?)",
          (user["id"], text_field(data, "text", 300, True), time.time()))
    elif path == "/api/delete":
        if not public_user(user)["can_delete"]:
            raise ApiError("Нет прав", 403)
        m = one("SELECT * FROM messages WHERE id=?", (data.get("id"),))
        if m:
            author = one("SELECT * FROM users WHERE id=?", (m["user_id"],))
            if author["id"] != user["id"] and not can_moderate(user, author):
                raise ApiError("Нельзя удалить это сообщение", 403)
            q("DELETE FROM messages WHERE id=?", (m["id"],))
    elif path == "/api/mute":
        if not public_user(user)["can_mute"]:
            raise ApiError("Нет прав", 403)
        target = one("SELECT * FROM users WHERE id=?", (data.get("user_id"),))
        if not target or not can_moderate(user, target):
            raise ApiError("Этого игрока нельзя замутить", 403)
        minutes = max(0, min(int(data.get("minutes", 10)), 10080))
        q("UPDATE users SET muted_until=? WHERE id=?", (time.time() + minutes * 60, target["id"]))
    elif path == "/api/privilege":
        need_owner(user)
        frame = data.get("frame", "none")
        if frame not in FRAMES:
            raise ApiError("Неизвестная рамка")
        values = (text_field(data, "name", 20, True), text_field(data, "icon", 4), valid_color(data.get("color")),
                  frame, text_field(data, "price", 20), text_field(data, "description", 200),
                  int(bool(data.get("can_delete"))), int(bool(data.get("can_mute"))))
        try:
            if data.get("id"):
                q("UPDATE privileges SET name=?,icon=?,color=?,frame=?,price=?,description=?,can_delete=?,can_mute=? "
                  "WHERE id=?", values + (data["id"],))
            else:
                q("INSERT INTO privileges(name,icon,color,frame,price,description,can_delete,can_mute) "
                  "VALUES(?,?,?,?,?,?,?,?)", values)
        except sqlite3.IntegrityError:
            raise ApiError("Привилегия с таким названием уже есть")
    elif path == "/api/privilege/delete":
        need_owner(user)
        q("UPDATE users SET priv_id=NULL WHERE priv_id=?", (data.get("id"),))
        q("DELETE FROM privileges WHERE id=?", (data.get("id"),))
    elif path == "/api/assign":
        need_owner(user)
        priv = data.get("priv_id") or None
        if priv and not one("SELECT id FROM privileges WHERE id=?", (priv,)):
            raise ApiError("Нет такой привилегии")
        q("UPDATE users SET priv_id=? WHERE id=?", (priv, data.get("user_id")))
    elif path == "/api/settings":
        need_owner(user)
        for key, limit in (("name", 30), ("ip", 60)):
            q("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, text_field(data, key, limit, True)))
    else:
        raise ApiError("Не найдено", 404)
    return {"ok": True}, None

class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass

    def reply(self, code, body, ctype="application/json", token=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if token is not None:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            age = SESSION_TTL if token else 0
            self.send_header("Set-Cookie", f"sid={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{secure}")
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self, method):
        url = urlparse(self.path)
        if method == "GET" and url.path in FILES:
            name, ctype = FILES[url.path]
            with open(os.path.join(STATIC, name), "rb") as f:
                return self.reply(200, f.read(), ctype)
        try:
            data = {}
            if method == "POST":
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 <= size <= 4096 or "application/json" not in self.headers.get("Content-Type", ""):
                    raise ApiError("Плохой запрос")
                data = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(data, dict):
                    raise ApiError("Плохой запрос")
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            user = None
            if "sid" in cookie:
                user = one("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                           (cookie["sid"].value, time.time()))
            result, token = api(method, url.path, data, user, self.client_address[0], parse_qs(url.query))
            self.reply(200, json.dumps(result).encode(), token=token)
        except ApiError as e:
            self.reply(e.code, json.dumps({"error": str(e)}).encode())
        except (ValueError, TypeError, OverflowError, sqlite3.InterfaceError, sqlite3.ProgrammingError):
            self.reply(400, json.dumps({"error": "Плохой запрос"}).encode())

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

if __name__ == "__main__":
    init_owner(reset="--reset-owner" in sys.argv)
    port = int(os.environ.get("PORT", 8000))
    print(f"Сайт запущен: http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
