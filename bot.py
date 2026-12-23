# AniZeo anime bot — faqat Python standart kutubxonasi (hech narsa o'rnatilmaydi)
import os, re, json, time, html, sqlite3, threading, uuid, traceback
import urllib.request, urllib.error, urllib.parse
from datetime import datetime, timedelta, timezone

# ───────── SOZLAMALAR ─────────
TOKEN = os.getenv("BOT_TOKEN", "")          # faqat Railway Variables ichida!
OWNER_ID = 8975803698
OWNER_USERNAME = "sheyxoga"
BOT_USERNAME = "AniZeoo_bot"
CHANNEL = "@AniZero_Anime"
DATA_DIR = os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "."
DB_PATH = os.path.join(DATA_DIR, "anizeo.db")
MAX_EP, PAGE = 1000, 25
TZ = timezone(timedelta(hours=5))

# ───────── BAZA ─────────
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
lock = threading.RLock()

def q(sql, *a):
    with lock:
        cur = db.execute(sql, a)
        rows = cur.fetchall()
        db.commit()
        return rows

def one(sql, *a):
    r = q(sql, *a)
    return r[0] if r else None

def val(sql, *a):
    r = one(sql, *a)
    return r[0] if r else None

db.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT,username TEXT,joined TEXT,seen TEXT,blocked INT DEFAULT 0,banned INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS anime(id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT UNIQUE,name TEXT,descr TEXT,genre TEXT,photo TEXT,done INT DEFAULT 0,created TEXT);
CREATE TABLE IF NOT EXISTS episodes(anime_id INT,num INT,file_id TEXT,kind TEXT,PRIMARY KEY(anime_id,num));
CREATE TABLE IF NOT EXISTS saved(user_id INT,anime_id INT,PRIMARY KEY(user_id,anime_id));
CREATE TABLE IF NOT EXISTS views(user_id INT,anime_id INT,num INT,ts TEXT);
CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS channels(chat TEXT PRIMARY KEY,link TEXT,title TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);
""")

def setting(k, default=""):
    v = val("SELECT v FROM settings WHERE k=?", k)
    return default if v is None else v

def set_setting(k, v):
    q("INSERT OR REPLACE INTO settings VALUES(?,?)", k, str(v))

def now():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")

# ───────── TELEGRAM API ─────────
class TgError(Exception):
    def __init__(self, code, desc):
        super().__init__(f"{code}: {desc}")
        self.code, self.desc = code, desc

def api(method, _files=None, **p):
    p = {k: v for k, v in p.items() if v is not None}
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    if _files:
        b = uuid.uuid4().hex
        body = b""
        for k, v in p.items():
            body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, (fname, data) in _files.items():
            body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\n\r\n'.encode() + data + b"\r\n"
        body += f"--{b}--\r\n".encode()
        ctype = f"multipart/form-data; boundary={b}"
    else:
        body, ctype = json.dumps(p).encode(), "application/json"
    for _ in range(4):
        try:
            req = urllib.request.Request(url, body, {"Content-Type": ctype})
            with urllib.request.urlopen(req, timeout=70) as r:
                return json.load(r)["result"]
        except urllib.error.HTTPError as e:
            data = json.loads(e.read() or b"{}")
            if e.code == 429:
                time.sleep(data.get("parameters", {}).get("retry_after", 3) + 1)
                continue
            raise TgError(e.code, data.get("description", ""))
    raise TgError(429, "Telegram limit")

def send(chat, text, kb=None):
    return api("sendMessage", chat_id=chat, text=text, parse_mode="HTML",
               reply_markup=kb, link_preview_options={"is_disabled": True})

def esc(s):
    return html.escape(str(s or ""))

# ───────── TUGMALAR ─────────
COLORS = {"primary": "🔵 Ko‘k", "success": "🟢 Yashil", "danger": "🔴 Qizil", "none": "⚪️ Oddiy"}
DEFAULT_COLOR = {"watch": "primary", "share": "success", "save": "danger"}

def color(key):
    return setting("color_" + key, DEFAULT_COLOR[key])

def btn(text, data=None, url=None, style=None):
    b = {"text": text}
    if data: b["callback_data"] = data
    if url: b["url"] = url
    if style and style != "none": b["style"] = style
    return b

def ikb(*rows):
    return {"inline_keyboard": [r for r in rows if r]}

def menu(uid):
    rows = [["🔎 Qidirish", "🆕 Yangilar"], ["🔥 Top animelar", "🎲 Tasodifiy"],
            ["🔖 Saqlanganlar", "⏯ Davom ettirish"], ["📝 Anime so‘rash", "ℹ️ Yordam"]]
    return {"keyboard": [[{"text": t} for t in r] for r in rows], "resize_keyboard": True}

CANCEL = {"keyboard": [[{"text": "❌ Bekor qilish", "style": "danger"}]], "resize_keyboard": True}
DONE = {"keyboard": [[{"text": "✅ Tayyor", "style": "success"}, {"text": "❌ Bekor qilish", "style": "danger"}]], "resize_keyboard": True}

def is_owner(uid): return uid == OWNER_ID
def is_admin(uid): return is_owner(uid) or one("SELECT 1 FROM admins WHERE id=?", uid) is not None

# ───────── ANIME KARTASI ─────────
def deep(a): return f"https://t.me/{BOT_USERNAME}?start={a['code']}"

def share_url(a):
    return "https://t.me/share/url?" + urllib.parse.urlencode(
        {"url": deep(a), "text": f"🍿 {a['name']} animesini ko‘r!"}, quote_via=urllib.parse.quote)

def caption(a, head=""):
    downloads = val("SELECT COUNT(*) FROM views WHERE anime_id=?", a["id"])
    d = a["descr"] or ""
    if len(d) > 600: d = d[:600] + "…"
    return (f"{head}🎬 <b>{esc(a['name'][:100])}</b>\n— — — — — — — — — —\n{esc(d)}\n"
            f"🎭 Janr: {esc(a['genre'][:100])}\n🍿 Film kodi: <code>{a['code']}</code>\n"
            f"📥 Yuklangan: {downloads} marta\n\n📱 {CHANNEL} | Obuna bo‘ling!")

TEMPLATE = "Nomi: Qora klever\nSifat: 720p\nTil: O‘zbek\nJanr: Fantastik\nKod: 0"

def parse_card(text):
    data = {}
    for line in (text or "").splitlines():
        key, sep, value = line.partition(":")
        key = re.sub(r"[^a-z]", "", key.lower())
        if sep and value.strip(): data[key] = value.strip()
    return data

def card_kb(a, channel=False):
    watch = btn("▶️ Ko‘rish", url=f"https://t.me/{BOT_USERNAME}?start=play_{a['code']}", style=color("watch")) if channel else btn("▶️ Ko‘rish", f"w:{a['id']}", style=color("watch"))
    row = [btn("📤 Do‘stlarga ulashish", url=share_url(a), style=color("share"))]
    if not channel:
        row.append(btn("🔖 Saqlab qo‘yish", f"s:{a['id']}", style=color("save")))
    return ikb([watch], *([[b] for b in row]))

def send_card(chat, a, head="", channel=False):
    return api("sendPhoto", chat_id=chat, photo=a["photo"], caption=caption(a, head),
               parse_mode="HTML", reply_markup=card_kb(a, channel))

def get_anime(aid): return one("SELECT * FROM anime WHERE id=?", aid)
def by_code(code): return one("SELECT * FROM anime WHERE code=? COLLATE NOCASE", code)

def anime_list(chat, rows, title, prefix="a"):
    if not rows: return send(chat, f"{title}\n\nHozircha bo‘sh 🙂")
    send(chat, title, ikb(*[[btn(f"🎬 {r['name'][:40]} [{r['code']}]", f"{prefix}:{r['id']}")] for r in rows[:50]]))

def ep_kb(aid, page, cur=None):
    nums = [r["num"] for r in q("SELECT num FROM episodes WHERE anime_id=? ORDER BY num", aid)]
    pages = max(1, (len(nums) + PAGE - 1) // PAGE)
    page = max(0, min(page, pages - 1))
    part = nums[page * PAGE:(page + 1) * PAGE]
    rows = [[btn(f"· {n} ·" if n == cur else str(n), f"e:{aid}:{n}", style="success" if n == cur else color("watch")) for n in part[i:i + 5]] for i in range(0, len(part), 5)]
    if pages > 1:
        rows.append([btn("⬅️", f"p:{aid}:{(page - 1) % pages}:{cur or 0}"), btn(f"{page + 1}/{pages}", "x"), btn("➡️", f"p:{aid}:{(page + 1) % pages}:{cur or 0}")])
    return ikb(*rows)

def send_episode(uid, aid, num):
    a = get_anime(aid)
    e = one("SELECT * FROM episodes WHERE anime_id=? AND num=?", aid, num)
    if not a or not e: return send(uid, "❗️ Bu qism topilmadi.")
    index = val("SELECT COUNT(*) FROM episodes WHERE anime_id=? AND num<?", aid, num)
    kb = ep_kb(aid, index // PAGE, num)
    kb["inline_keyboard"].append([btn("🔖 Saqlash", f"s:{aid}", style=color("save"))])
    kind = e["kind"]
    api("sendVideo" if kind == "video" else "sendDocument", chat_id=uid, **{kind: e["file_id"]},
        caption=f"🎬 <b>{esc(a['name'][:100])}</b>\n📺 {num}-qism", parse_mode="HTML",
        protect_content=setting("protect", "0") == "1",
        reply_markup=kb)
    q("INSERT INTO views VALUES(?,?,?,?)", uid, aid, num, now())

def play(uid, a):
    """Ko‘rish bosilganda birdan birinchi qism yuboriladi."""
    first = val("SELECT MIN(num) FROM episodes WHERE anime_id=?", a["id"])
    if first is None: return False
    send_episode(uid, a["id"], first)
    return True

# ───────── MAJBURIY OBUNA ─────────
def missing_channels(uid):
    if is_admin(uid): return []
    out = []
    for c in q("SELECT * FROM channels"):
        try:
            m = api("getChatMember", chat_id=c["chat"], user_id=uid)
            if m["status"] in ("left", "kicked") or (m["status"] == "restricted" and not m.get("is_member")):
                out.append(c)
        except TgError as e:
            print("Obuna tekshirib bo'lmadi (bot kanalda adminmi?):", c["chat"], e)
    return out

def ask_sub(uid, channels):
    rows = [[btn(f"📢 {c['title']}", url=c["link"], style="primary")] for c in channels]
    rows.append([btn("✅ Tekshirish", "check", style="success")])
    send(uid, "🔐 Botdan foydalanish uchun kanallarga obuna bo‘ling:", ikb(*rows))

# ───────── XABAR TARQATISH ─────────
def broadcast(admin, fn):
    def run():
        ok = bad = 0
        for u in q("SELECT id FROM users WHERE blocked=0 AND banned=0"):
            try:
                fn(u["id"]); ok += 1
            except TgError as e:
                bad += 1
                if e.code == 403: q("UPDATE users SET blocked=1 WHERE id=?", u["id"])
            except Exception:
                bad += 1
            time.sleep(0.05)
        send(admin, f"📨 Tarqatildi\n✅ Yetdi: {ok}\n❌ Yetmadi: {bad}")
    threading.Thread(target=run, daemon=True).start()
    send(admin, "⏳ Tarqatish boshlandi…")

def publish(admin, a, users):
    try:
        send_card(CHANNEL, a, "🆕 <b>Yangi anime joylandi!</b>\n\n", channel=True)
        send(admin, f"✅ {CHANNEL} kanaliga joylandi.")
    except TgError as e:
        send(admin, f"❗️ Kanalga joylanmadi (bot kanalda adminmi?)\n{esc(e.desc)}")
    if users:
        broadcast(admin, lambda uid: send_card(uid, a, "🆕 <b>Yangi anime qo‘shildi!</b>\n\n"))

# ───────── ADMIN PANEL ─────────
state = {}   # uid -> {"step": ..., ma'lumotlar}

# pastki tugma matni -> (buyruq, rang, faqat ega)
ADMIN_BUTTONS = {
    "➕ Anime qo‘shish": ("add", "success", False), "📥 Qism qo‘shish": ("eps", "success", False),
    "📚 Anime ro‘yxati": ("list", "primary", False), "📊 Status": ("stat", "primary", False),
    "📨 Xabar yuborish": ("bc", None, False), "🚫 Ban / Unban": ("ban", None, False),
    "👮 Adminlar": ("admins", None, True), "📢 Majburiy obuna": ("ch", None, True),
    "🎨 Tugma ranglari": ("col", None, True), "💾 Zaxira (backup)": ("backup", None, True),
    "🛡 Video himoyasi": ("protect", None, True),
}
EXIT = "⬅️ Chiqish"

def panel_kb(uid):
    items = [(t, st) for t, (_, st, owner) in ADMIN_BUTTONS.items() if is_owner(uid) or not owner]
    rows = [[{"text": t, **({"style": st} if st else {})} for t, st in items[i:i + 2]] for i in range(0, len(items), 2)]
    rows.append([{"text": EXIT, "style": "danger"}])
    return {"keyboard": rows, "resize_keyboard": True}

def panel(uid, text="👑 <b>Admin panel</b>"):
    send(uid, text, panel_kb(uid))

def stats(uid):
    day, week = now()[:10], (datetime.now(TZ) - timedelta(days=7)).strftime("%Y-%m-%d")
    t = (f"📊 <b>Statistika</b>\n\n👥 Jami foydalanuvchi: {val('SELECT COUNT(*) FROM users')}\n"
         f"🆕 Bugun qo‘shilgan: {val('SELECT COUNT(*) FROM users WHERE joined>=?', day)}\n"
         f"🟢 Bugun faol: {val('SELECT COUNT(*) FROM users WHERE seen>=?', day)}\n"
         f"📅 7 kunda faol: {val('SELECT COUNT(*) FROM users WHERE seen>=?', week)}\n"
         f"⛔️ Botni bloklagan (tarqatishda aniqlangan): {val('SELECT COUNT(*) FROM users WHERE blocked=1')}\n"
         f"🎬 Anime: {val('SELECT COUNT(*) FROM anime')} | 📺 Qism: {val('SELECT COUNT(*) FROM episodes')}\n"
         f"👁 Jami ko‘rish: {val('SELECT COUNT(*) FROM views')}\n\n<b>Eng ko‘p ko‘rilgan:</b>\n")
    for i, r in enumerate(q("SELECT a.name,COUNT(v.ts) c,COUNT(DISTINCT v.user_id) u FROM anime a LEFT JOIN views v ON v.anime_id=a.id GROUP BY a.id ORDER BY c DESC LIMIT 20"), 1):
        t += f"{i}. {esc(r['name'][:40])} — {r['c']} marta, {r['u']} kishi\n"
    t += "\n<b>So‘nggi faol foydalanuvchilar:</b>\n"
    for u in q("SELECT * FROM users ORDER BY seen DESC LIMIT 10"):
        t += f"• {esc(u['name'][:25])} {'@' + u['username'] if u['username'] else ''} <code>{u['id']}</code>\n"
    send(uid, t)

def admin_anime(uid, a):
    n = val("SELECT COUNT(*) FROM episodes WHERE anime_id=?", a["id"])
    saves = val("SELECT COUNT(*) FROM saved WHERE anime_id=?", a["id"])
    views = val("SELECT COUNT(*) FROM views WHERE anime_id=?", a["id"])
    i = a["id"]
    send(uid, f"🎬 <b>{esc(a['name'])}</b>\nKod: <code>{a['code']}</code>\nQismlar: {n} | 👁 {views} | 🔖 {saves}", ikb(
        [btn("📥 Qism qo‘shish", f"ad:eps:{i}", style="success")],
        [btn("📢 Kanal + foydalanuvchilar", f"ad:pub:{i}", style="primary")],
        [btn("📢 Faqat kanalga", f"ad:pubc:{i}"), btn("🔔 Saqlaganlarga xabar", f"ad:notify:{i}")],
        [btn("✏️ Nomi", f"ad:ed:name:{i}"), btn("✏️ Tavsifi", f"ad:ed:descr:{i}")],
        [btn("✏️ Janri", f"ad:ed:genre:{i}"), btn("🖼 Rasmi", f"ad:ed:photo:{i}")],
        [btn("📌 Holatini almashtirish", f"ad:done:{i}"), btn("✂️ Qism o‘chirish", f"ad:delep:{i}")],
        [btn("🗑 Animeni o‘chirish", f"ad:del:{i}", style="danger")]))

def colors_menu(uid):
    names = {"watch": "▶️ Ko‘rish", "share": "📤 Ulashish", "save": "🔖 Saqlash"}
    send(uid, "🎨 Rangni almashtirish uchun bosing:",
         ikb(*[[btn(f"{names[k]}: {COLORS[color(k)]}", f"ad:setc:{k}", style=color(k))] for k in names]))

def ask(uid, step, text, kb=CANCEL, **data):
    state[uid] = {"step": step, **data}
    send(uid, text, kb)

def start_eps(uid, a):
    ask(uid, "eps", f"📥 <b>{esc(a['name'])}</b>\nQism videolarini yuboring (bir nechtasini birga ham bo‘ladi, 1000 tagacha).\n"
        "Izohda «5-qism» deb yozilsa o‘sha raqam olinadi, yozilmasa yuborilgan tartibda raqamlanadi.\nHammasi yuklangach ✅ Tayyor.",
        DONE, aid=a["id"], files=[])

def parse_num(text):
    text = (text or "").strip().lower()
    m = (re.search(r"(\d{1,4})\s*[-–—]?\s*(?:qism|қисм|серия|episode)", text)
         or re.search(r"(?:qism|episode|\bep)\s*[-:#№]?\s*(\d{1,4})", text)
         or re.fullmatch(r"(\d{1,4})", text))
    n = int(m.group(1)) if m else 0
    return n if 1 <= n <= MAX_EP else None

def save_eps(uid, s):
    aid, files = s["aid"], sorted(s["files"])          # message_id bo'yicha tartib
    used = {r["num"] for r in q("SELECT num FROM episodes WHERE anime_id=?", aid)}
    explicit = {f[3] for f in files if f[3]}
    added, skipped = [], 0
    start = max(used, default=0) + 1
    nxt = start
    for _, fid, kind, num in files:
        if not num:
            while nxt in used or nxt in explicit: nxt += 1
            num = nxt
        if num > MAX_EP:
            skipped += 1; continue
        q("INSERT OR REPLACE INTO episodes VALUES(?,?,?,?)", aid, num, fid, kind)
        used.add(num); added.append(num)
    state.pop(uid, None)
    total = val("SELECT COUNT(*) FROM episodes WHERE anime_id=?", aid)
    gaps = [n for n in range(1, max(used, default=0) + 1) if n not in used]
    t = f"✅ {len(set(added))} ta qism saqlandi. Jami: {total}"
    if skipped: t += f"\n⚠️ {skipped} tasi {MAX_EP} limitidan oshdi"
    if gaps: t += f"\n⚠️ Yetishmayotgan qismlar: {', '.join(map(str, gaps[:30]))}"
    send(uid, t, panel_kb(uid))
    admin_anime(uid, get_anime(aid))

def admin_callback(uid, data):
    parts = data.split(":")
    cmd = parts[1]
    if cmd in ("admins", "adm_add", "adm_del", "ch", "ch_add", "ch_del", "col", "setc", "backup", "protect") and not is_owner(uid):
        return send(uid, "⛔️ Bu faqat ega uchun.")
    state.pop(uid, None)
    if cmd == "add": return ask(uid, "photo", "🖼 <b>Rasm</b> yuboring va izohiga shuni to‘ldirib yozing:\n\n<code>" + TEMPLATE + "</code>\n\nKod: 0 bo‘lsa, bot o‘zi beradi.")
    if cmd == "list": return anime_list(uid, q("SELECT * FROM anime ORDER BY id DESC"), f"📚 Anime ro‘yxati ({val('SELECT COUNT(*) FROM anime')} ta). Eski animeni kod yozib toping.", "ad:open")
    if cmd == "eps":
        if len(parts) > 2: return start_eps(uid, get_anime(parts[2]))
        return ask(uid, "pick", "🔢 Qaysi animega? Kodini yuboring:")
    if cmd == "stat": return stats(uid)
    if cmd == "bc": return ask(uid, "bc", "📨 Tarqatiladigan xabarni yuboring (matn, rasm, video…):")
    if cmd == "ban": return ask(uid, "ban", "Foydalanuvchi ID raqamini yuboring (ban bo‘lsa ochiladi):")
    if cmd == "admins":
        rows = [[btn(f"❌ {r['id']}", f"ad:adm_del:{r['id']}")] for r in q("SELECT id FROM admins")]
        return send(uid, "👮 Adminlar:", ikb(*rows, [btn("➕ Admin qo‘shish", "ad:adm_add", style="success")]))
    if cmd == "adm_add": return ask(uid, "adm", "Yangi admin ID raqamini yuboring (yoki uning xabarini forward qiling):")
    if cmd == "adm_del":
        q("DELETE FROM admins WHERE id=?", int(parts[2])); return send(uid, "✅ Admin o‘chirildi.")
    if cmd == "ch":
        rows = [[btn(f"❌ {c['title']}", f"ad:ch_del:{c['chat']}")] for c in q("SELECT * FROM channels")]
        return send(uid, "📢 Majburiy obuna kanallari:", ikb(*rows, [btn("➕ Kanal qo‘shish", "ad:ch_add", style="success")]))
    if cmd == "ch_add": return ask(uid, "ch", "Botni kanalga admin qiling, so‘ng yuboring:\n• ochiq kanal: <code>@kanal</code>\n• yopiq kanal: <code>-100123... https://t.me/+havola</code>")
    if cmd == "ch_del":
        q("DELETE FROM channels WHERE chat=?", parts[2]); return send(uid, "✅ Kanal o‘chirildi.")
    if cmd == "col": return colors_menu(uid)
    if cmd == "setc":
        order = list(COLORS)
        set_setting("color_" + parts[2], order[(order.index(color(parts[2])) + 1) % len(order)])
        return colors_menu(uid)
    if cmd == "protect":
        set_setting("protect", "0" if setting("protect", "0") == "1" else "1")
        return panel(uid, "🛡 Video himoyasi: " + ("YONIQ" if setting("protect") == "1" else "o‘chiq"))
    if cmd == "backup":
        with lock:
            db.commit()
            with open(DB_PATH, "rb") as f: blob = f.read()
        return api("sendDocument", _files={"document": ("anizeo_backup.db", blob)}, chat_id=uid)
    a = get_anime(parts[-1])
    if not a: return send(uid, "Anime topilmadi.")
    i = a["id"]
    if cmd == "open": return admin_anime(uid, a)
    if cmd in ("pub", "pubc"):
        if not val("SELECT COUNT(*) FROM episodes WHERE anime_id=?", i): return send(uid, "❗️ Avval qism qo‘shing.")
        return publish(uid, a, cmd == "pub")
    if cmd == "notify":
        users = [r["user_id"] for r in q("SELECT user_id FROM saved WHERE anime_id=?", i)]
        def run():
            for u in users:
                try: send_card(u, a, "🔔 <b>Saqlagan animengizga yangi qism!</b>\n\n")
                except Exception: pass
                time.sleep(0.05)
            send(uid, f"✅ {len(users)} kishiga yuborish tugadi.")
        return threading.Thread(target=run, daemon=True).start()
    if cmd == "ed": return ask(uid, "edit", "Yangi qiymatni yuboring:", aid=i, field=parts[2])
    if cmd == "done":
        q("UPDATE anime SET done=1-done WHERE id=?", i); return admin_anime(uid, get_anime(i))
    if cmd == "delep": return ask(uid, "delep", "O‘chiriladigan qism raqamini yuboring:", aid=i)
    if cmd == "del":
        return send(uid, f"«{esc(a['name'])}» butunlay o‘chirilsinmi?", ikb([btn("🗑 Ha, o‘chirilsin", f"ad:delok:{i}", style="danger")]))
    if cmd == "delok":
        for t in ("episodes", "saved", "views"): q(f"DELETE FROM {t} WHERE anime_id=?", i)
        q("DELETE FROM anime WHERE id=?", i)
        return send(uid, "✅ O‘chirildi.")

def admin_step(uid, m):
    s = state[uid]; step = s["step"]; text = (m.get("text") or "").strip()
    photo = m["photo"][-1]["file_id"] if m.get("photo") else None
    if step == "eps":
        if text == "✅ Tayyor":
            return save_eps(uid, s) if s["files"] else send(uid, "Hali video kelmadi.")
        media = m.get("video") or m.get("document")
        if not media: return send(uid, "Video yuboring yoki ✅ Tayyor bosing.")
        if len(s["files"]) >= MAX_EP: return send(uid, f"Limit {MAX_EP} ta. ✅ Tayyor bosing.")
        s["files"].append((m["message_id"], media["file_id"], "video" if m.get("video") else "document", parse_num(m.get("caption"))))
        if len(s["files"]) % 20 == 1: send(uid, f"📥 Qabul qilinyapti… ({len(s['files'])})\nTugagach ✅ Tayyor bosing.")
        return
    if step == "photo":
        d = parse_card(m.get("caption"))
        if not photo or not d.get("nomi"):
            return send(uid, "Rasmni izoh bilan bitta xabarda yuboring:\n\n<code>" + TEMPLATE + "</code>")
        code = d.get("kod", "0")
        if code == "0":
            n = (val("SELECT MAX(id) FROM anime") or 0) + 1
            while by_code(str(n)): n += 1
            code = str(n)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", code) or by_code(code):
            return send(uid, "Bu kod noto‘g‘ri yoki band. Rasmni boshqa kod bilan qayta yuboring.")
        descr = f"📹 Sifat: {d.get('sifat', '720p')[:50]}\n🎙 Til: {d.get('til', 'O‘zbek')[:50]}"
        q("INSERT INTO anime(code,name,descr,genre,photo,created) VALUES(?,?,?,?,?,?)",
          code, d["nomi"][:100], descr, d.get("janr", "Noma’lum")[:100], photo, now())
        send(uid, f"✅ Anime qo‘shildi. Kod: <code>{code}</code>")
        return start_eps(uid, by_code(code))
    if step == "bc":
        state.pop(uid); send(uid, "Qabul qilindi.", panel_kb(uid))
        return broadcast(uid, lambda to: api("copyMessage", chat_id=to, from_chat_id=uid, message_id=m["message_id"]))
    if step == "edit" and s["field"] == "photo":
        if not photo: return send(uid, "Rasm yuboring.")
        text = photo
    if step == "adm":
        fwd = (m.get("forward_origin") or {}).get("sender_user", {}).get("id")
        new = fwd or (int(text) if text.isdigit() else None)
        if not new: return send(uid, "ID raqam yuboring.")
        q("INSERT OR IGNORE INTO admins VALUES(?)", new)
        state.pop(uid); return send(uid, "✅ Admin qo‘shildi.", panel_kb(uid))
    if not text: return send(uid, "Matn yuboring.")
    if step == "pick":
        a = by_code(text)
        return start_eps(uid, a) if a else send(uid, "Bunday kod yo‘q.")
    if step == "edit":
        field = s["field"]
        if field not in ("name", "descr", "genre", "photo"): return
        q(f"UPDATE anime SET {field}=? WHERE id=?", text if field == "photo" else text[:800 if field == "descr" else 100], s["aid"])
        state.pop(uid); send(uid, "✅ Yangilandi.", panel_kb(uid)); return admin_anime(uid, get_anime(s["aid"]))
    if step == "delep":
        if not text.isdigit(): return send(uid, "Raqam yuboring.")
        q("DELETE FROM episodes WHERE anime_id=? AND num=?", s["aid"], int(text))
        state.pop(uid); return send(uid, "✅ Qism o‘chirildi.", panel_kb(uid))
    if step == "ban":
        if not text.isdigit() or is_admin(int(text)): return send(uid, "Noto‘g‘ri ID.")
        if not one("SELECT 1 FROM users WHERE id=?", int(text)): return send(uid, "Bunday foydalanuvchi yo‘q.")
        q("UPDATE users SET banned=1-banned WHERE id=?", int(text))
        state.pop(uid)
        return send(uid, "🚫 Ban qilindi." if val("SELECT banned FROM users WHERE id=?", int(text)) else "✅ Bandan ochildi.", panel_kb(uid))
    if step == "ch":
        p = text.split()
        try:
            info = api("getChat", chat_id=p[0])
            me = api("getMe")
            if api("getChatMember", chat_id=p[0], user_id=me["id"])["status"] != "administrator":
                return send(uid, "Bot bu kanalda admin emas.")
        except TgError as e:
            return send(uid, f"Kanal topilmadi: {esc(e.desc)}")
        link = p[1] if len(p) > 1 else (f"https://t.me/{info['username']}" if info.get("username") else None)
        if not link or not link.startswith("https://t.me/"): return send(uid, "Yopiq kanal uchun havolani ham yozing.")
        q("INSERT OR REPLACE INTO channels VALUES(?,?,?)", p[0], link, info.get("title", p[0]))
        state.pop(uid); return send(uid, "✅ Majburiy obunaga qo‘shildi.", panel_kb(uid))

# ───────── FOYDALANUVCHI ─────────
def touch(u):
    q("INSERT OR IGNORE INTO users(id,name,joined) VALUES(?,?,?)", u["id"], u.get("first_name", ""), now())
    q("UPDATE users SET name=?,username=?,seen=?,blocked=0 WHERE id=?", u.get("first_name", ""), u.get("username"), now(), u["id"])
    return val("SELECT banned FROM users WHERE id=?", u["id"]) and not is_admin(u["id"])

pending = {}   # obunadan oldin so'ralgan kod
MENU_TEXTS = {"🔎 Qidirish", "🆕 Yangilar", "🔥 Top animelar", "🎲 Tasodifiy", "🔖 Saqlanganlar",
              "⏯ Davom ettirish", "📝 Anime so‘rash", "ℹ️ Yordam"}

def open_code(uid, code):
    a = by_code(code)
    if not a and code.startswith("play_"):
        a = by_code(code[5:])
        if a and play(uid, a): return
    if a: return send_card(uid, a)
    like = f"%{code}%"
    rows = q("SELECT * FROM anime WHERE name LIKE ? OR genre LIKE ? LIMIT 30", like, like)
    if rows: return anime_list(uid, rows, "🔎 Topildi:")
    send(uid, "😕 Topilmadi. Kodni yoki nomni tekshiring.")

def on_message(m):
    if m["chat"]["type"] != "private": return
    u = m["from"]; uid = u["id"]; text = (m.get("text") or "").strip()
    if touch(u): return
    if text == "❌ Bekor qilish":
        old = state.pop(uid, None)
        kb = panel_kb(uid) if is_admin(uid) and old and old["step"] != "request" else menu(uid)
        return send(uid, "Bekor qilindi.", kb)
    if text.startswith("/start") or text in MENU_TEXTS:
        state.pop(uid, None)
    if is_admin(uid):          # maxfiy panel: faqat ega va adminlar
        if text == "/admin":
            state.pop(uid, None); return panel(uid)
        if text == EXIT:
            state.pop(uid, None); return send(uid, "Bosh menyu", menu(uid))
        if text in ADMIN_BUTTONS:
            state.pop(uid, None); return admin_callback(uid, "ad:" + ADMIN_BUTTONS[text][0])
    if uid in state:
        if state[uid]["step"] == "request":
            if not text: return send(uid, "Matn yozing.")
            state.pop(uid)
            send(OWNER_ID, f"📝 So‘rov: <b>{esc(text[:500])}</b>\nKimdan: {esc(u.get('first_name'))} <code>{uid}</code>")
            return send(uid, "✅ So‘rovingiz yuborildi.", menu(uid))
        if is_admin(uid): return admin_step(uid, m)
        state.pop(uid)
    start_arg = text.split(maxsplit=1)[1] if text.startswith("/start ") else None
    need = missing_channels(uid)
    if need:
        if start_arg: pending[uid] = start_arg
        elif text and not text.startswith("/") and text not in MENU_TEXTS: pending[uid] = text
        return ask_sub(uid, need)
    if text.startswith("/start"):
        send(uid, f"👋 Salom, {esc(u.get('first_name'))}!\nAnime kodini yoki nomini yuboring 🍿", menu(uid))
        if start_arg: open_code(uid, start_arg)
        return
    if text == "🔎 Qidirish": return send(uid, "🔎 Kod, nom yoki janr yozing:")
    if text == "🆕 Yangilar": return anime_list(uid, q("SELECT * FROM anime ORDER BY id DESC LIMIT 10"), "🆕 Yangi animelar:")
    if text == "🔥 Top animelar":
        return anime_list(uid, q("SELECT a.* FROM anime a LEFT JOIN views v ON v.anime_id=a.id GROUP BY a.id ORDER BY COUNT(v.ts) DESC LIMIT 10"), "🔥 Eng ko‘p ko‘rilganlar:")
    if text == "🎲 Tasodifiy":
        a = one("SELECT * FROM anime ORDER BY RANDOM() LIMIT 1")
        return send_card(uid, a) if a else send(uid, "Hozircha anime yo‘q.")
    if text == "🔖 Saqlanganlar":
        rows = q("SELECT a.* FROM saved s JOIN anime a ON a.id=s.anime_id WHERE s.user_id=?", uid)
        return anime_list(uid, rows, "🔖 Ko‘rmoqchi bo‘lgan animelaringiz:")
    if text == "⏯ Davom ettirish":
        v = one("SELECT * FROM views WHERE user_id=? ORDER BY rowid DESC LIMIT 1", uid)
        if not v: return send(uid, "Hali anime ko‘rmagansiz.")
        a = get_anime(v["anime_id"])
        return send(uid, f"⏯ {esc(a['name'])} — {v['num']}-qism", ikb([btn("▶️ Davom ettirish", f"e:{a['id']}:{v['num']}", style=color("watch"))]))
    if text == "📝 Anime so‘rash": return ask(uid, "request", "Qaysi animeni qo‘shishimizni xohlaysiz?")
    if text == "ℹ️ Yordam":
        return send(uid, f"Anime kodini yoki nomini yuboring.\nKanal: {CHANNEL}\nMurojaat: @{OWNER_USERNAME}")
    if text: return open_code(uid, text)

def on_callback(c):
    uid = c["from"]["id"]; data = c.get("data", ""); note = None; alert = False
    if touch(c["from"]): return api("answerCallbackQuery", callback_query_id=c["id"])
    try:
        if data.startswith("ad:"):
            if is_admin(uid): admin_callback(uid, data)
            return
        need = missing_channels(uid)
        if need:
            note, alert = "Avval barcha kanallarga obuna bo‘ling!", True
            if data != "check": ask_sub(uid, need)
            return
        p = data.split(":")
        if p[0] == "check":
            send(uid, "✅ Rahmat! Anime kodini yuboring.", menu(uid))
            if uid in pending: open_code(uid, pending.pop(uid))
        elif p[0] == "a":
            a = get_anime(p[1])
            if a: send_card(uid, a)
        elif p[0] == "w":
            a = get_anime(p[1])
            if not a or not play(uid, a): note, alert = "Hali qism yuklanmagan.", True
        elif p[0] == "p":
            api("editMessageReplyMarkup", chat_id=uid, message_id=c["message"]["message_id"], reply_markup={"inline_keyboard": ep_kb(int(p[1]), int(p[2]), int(p[3]) or None if len(p) > 3 else None)["inline_keyboard"]
                + ([[btn("🔖 Saqlash", f"s:{p[1]}", style=color("save"))]] if "video" in c["message"] or "document" in c["message"] else [])})
        elif p[0] == "e":
            send_episode(uid, int(p[1]), int(p[2]))
        elif p[0] == "s" and get_anime(p[1]):
            if one("SELECT 1 FROM saved WHERE user_id=? AND anime_id=?", uid, int(p[1])):
                q("DELETE FROM saved WHERE user_id=? AND anime_id=?", uid, int(p[1])); note = "🗑 Saqlanganlardan olib tashlandi"
            else:
                q("INSERT INTO saved VALUES(?,?)", uid, int(p[1])); note = "🔖 Saqlandi!"
    finally:
        api("answerCallbackQuery", callback_query_id=c["id"], text=note, show_alert=alert)

def handle(update):
    if "message" in update: on_message(update["message"])
    elif "callback_query" in update: on_callback(update["callback_query"])

def main():
    if not TOKEN: raise SystemExit("BOT_TOKEN o'zgaruvchisi qo'yilmagan!")
    global BOT_USERNAME
    BOT_USERNAME = api("getMe")["username"]
    print("Bot username:", BOT_USERNAME)
    api("deleteWebhook")
    print("Bot ishga tushdi. Baza:", DB_PATH)
    offset = 0
    while True:
        try:
            for up in api("getUpdates", offset=offset, timeout=50, allowed_updates=["message", "callback_query"]):
                offset = up["update_id"] + 1
                try: handle(up)
                except Exception: traceback.print_exc()
        except Exception as e:
            print("Aloqa xatosi:", e); time.sleep(5)

if __name__ == "__main__":
    main()
