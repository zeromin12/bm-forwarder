import os, time, random, logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import asyncio, httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI, Depends, Header, HTTPException
from pydantic import BaseModel
from telethon import TelegramClient, errors
from telethon.sessions import StringSession

E = os.environ
ALLOWED = {x.strip().lower() for x in E.get("ALLOWED_EMAILS", "").split(",") if x.strip()}
app = FastAPI()

def url(): return E["SUPABASE_URL"].rstrip("/")
def admin():
    k = E["SUPABASE_SERVICE_KEY"]
    return {"apikey": k, "Authorization": f"Bearer {k}"}
def enc(s): return Fernet(E["SESSION_KEY"]).encrypt(s.encode()).decode()
def dec(s): return Fernet(E["SESSION_KEY"]).decrypt(s.encode()).decode()
def client(session=""):
    return TelegramClient(StringSession(session), int(E["TG_API_ID"]), E["TG_API_HASH"])

async def db(method, path, **kw):
    h = {**admin(), "Prefer": "return=representation,resolution=merge-duplicates"}
    async with httpx.AsyncClient() as c:
        r = await c.request(method, f"{url()}/rest/v1/{path}", headers=h, **kw)
    r.raise_for_status()
    return r.json() if r.content else []

async def account(uid):
    rows = await db("GET", f"tg_accounts?user_id=eq.{uid}")
    return rows[0] if rows else None

async def user(authorization: str = Header("")):
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{url()}/auth/v1/user", headers={"apikey": E["SUPABASE_ANON_KEY"], "Authorization": authorization})
    if r.status_code != 200: raise HTTPException(401, "Sesi habis, silakan masuk lagi")
    u = r.json()
    if ALLOWED and u["email"].lower() not in ALLOWED: raise HTTPException(403, "Email ini tidak diizinkan")
    return u["id"]

@asynccontextmanager
async def tg(uid, wait=15):
    """Satu koneksi per akun pada satu waktu, agar sesi tidak dicabut Telegram."""
    end = time.time() + wait
    while True:
        now = int(time.time())
        got = await db("PATCH", f"tg_accounts?user_id=eq.{uid}&ready=is.true&locked_until=lt.{now}", json={"locked_until": now + 90})
        if got: break
        if time.time() > end: raise HTTPException(409, "Akun sedang sibuk atau belum terhubung, coba lagi")
        await asyncio.sleep(1)
    c = None
    try:
        c = client(dec(got[0]["session"]))
        await c.connect()
        await c.get_dialogs()
        yield c
    finally:
        if c: await c.disconnect()
        await db("PATCH", f"tg_accounts?user_id=eq.{uid}", json={"locked_until": 0})

class Cred(BaseModel): email: str; password: str
class Phone(BaseModel): phone: str
class Code(BaseModel): code: str = ""; password: str = ""
class Rule(BaseModel):
    source: str; dest: str; source_name: str; dest_name: str
    include: str = ""; exclude: str = ""; replace_from: str = ""; replace_to: str = ""
    delay: int = 0; start_hour: int = 0; end_hour: int = 0
class Active(BaseModel): active: bool

@app.get("/api/config")
def config(): return {"url": url(), "anon": E["SUPABASE_ANON_KEY"]}

@app.post("/api/register")
async def register(d: Cred):
    email = d.email.strip().lower()
    if ALLOWED and email not in ALLOWED: raise HTTPException(403, "Email ini tidak diizinkan mendaftar")
    if len(d.password) < 8: raise HTTPException(400, "Kata sandi minimal 8 karakter")
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{url()}/auth/v1/admin/users", headers=admin(),
                         json={"email": email, "password": d.password, "email_confirm": True})
    if r.status_code >= 300: raise HTTPException(400, r.json().get("msg", "Pendaftaran gagal"))
    return {}

@app.get("/api/status")
async def status(uid=Depends(user)):
    a = await account(uid)
    return {"connected": bool(a and a["ready"])}

@app.post("/api/tg/code")
async def send_code(p: Phone, uid=Depends(user)):
    a = await account(uid)
    if a and a["ready"]: raise HTTPException(400, "Putuskan Telegram yang lama dulu")
    c = client()
    await c.connect()
    try:
        sent = await c.send_code_request(p.phone)
        await db("POST", "tg_accounts", json={"user_id": uid, "session": enc(c.session.save()),
                 "phone": p.phone, "code_hash": sent.phone_code_hash, "ready": False})
    except errors.RPCError as e: raise HTTPException(400, str(e))
    finally: await c.disconnect()
    return {}

@app.post("/api/tg/login")
async def login(d: Code, uid=Depends(user)):
    a = await account(uid)
    if not a or a["ready"]: raise HTTPException(400, "Minta kode dulu")
    c = client(dec(a["session"]))
    await c.connect()
    try:
        if d.password: await c.sign_in(password=d.password)
        else: await c.sign_in(a["phone"], d.code, phone_code_hash=a["code_hash"])
        await db("PATCH", f"tg_accounts?user_id=eq.{uid}", json={"session": enc(c.session.save()),
                 "ready": True, "phone": None, "code_hash": None})
    except errors.SessionPasswordNeededError:
        await db("PATCH", f"tg_accounts?user_id=eq.{uid}", json={"session": enc(c.session.save())})
        return {"need_password": True}
    except errors.RPCError as e: raise HTTPException(400, str(e))
    finally: await c.disconnect()
    return {}

@app.delete("/api/tg")
async def logout(uid=Depends(user)):
    a = await account(uid)
    if a and a["ready"]:
        async with tg(uid) as c: await c.log_out()
    await db("DELETE", f"tg_accounts?user_id=eq.{uid}")
    return {}

@app.get("/api/chats")
async def chats(uid=Depends(user)):
    a = await account(uid)
    if not a or not a["ready"]: return []
    async with tg(uid) as c:
        return [{"id": str(d.id), "name": d.name} for d in await c.get_dialogs()]

@app.get("/api/rules")
async def get_rules(uid=Depends(user)):
    return await db("GET", f"rules?user_id=eq.{uid}&order=id")

@app.post("/api/rules")
async def add_rule(r: Rule, uid=Depends(user)):
    edges = {}
    for x in await get_rules(uid): edges.setdefault(x["source"], []).append(x["dest"])
    todo, seen = [r.dest], set()
    while todo:   # cegah pesan berputar (A→B→A)
        n = todo.pop()
        if n == r.source: raise HTTPException(400, "Aturan ini membuat pesan berputar terus")
        if n not in seen: seen.add(n); todo += edges.get(n, [])
    async with tg(uid) as c:
        last = await c.get_messages(int(r.source), limit=1)
    return await db("POST", "rules", json={**r.model_dump(), "user_id": uid, "last_id": last[0].id if last else 0})

@app.patch("/api/rules/{rid}")
async def toggle(rid: int, a: Active, uid=Depends(user)):
    body = {"active": a.active}
    if a.active: body["last_id"] = None   # pesan selama berhenti tidak dikirim
    return await db("PATCH", f"rules?id=eq.{rid}&user_id=eq.{uid}", json=body)

@app.delete("/api/rules/{rid}")
async def delete(rid: int, uid=Depends(user)):
    return await db("DELETE", f"rules?id=eq.{rid}&user_id=eq.{uid}")

def wanted(r, text):
    t = text.lower()
    words = lambda s: [w.strip().lower() for w in s.split(",") if w.strip()]
    if r["include"] and not any(w in t for w in words(r["include"])): return False
    if any(w in t for w in words(r["exclude"])): return False
    a, b, h = r["start_hour"], r["end_hour"], datetime.now(ZoneInfo("Asia/Jakarta")).hour
    return a == b or (a <= h < b if a < b else h >= a or h < b)

async def run_rule(c, r, deadline):
    src, dest = int(r["source"]), int(r["dest"])
    mark = lambda i: db("PATCH", f"rules?id=eq.{r['id']}", json={"last_id": i})
    if r["last_id"] is None:
        last = await c.get_messages(src, limit=1)
        return await mark(last[0].id if last else 0)
    groups = []
    for m in await c.get_messages(src, min_id=r["last_id"], reverse=True, limit=50):
        if groups and m.grouped_id and groups[-1][0].grouped_id == m.grouped_id: groups[-1].append(m)
        else: groups.append([m])
    for g in groups:
        if time.time() > deadline: break
        if (datetime.now(timezone.utc) - g[-1].date).total_seconds() < r["delay"]: break
        msgs = [m for m in g if not m.action]
        if msgs and wanted(r, " ".join(m.raw_text for m in msgs)):
            old, m = r["replace_from"], msgs[0]
            try:
                if old and len(msgs) == 1 and old in m.raw_text:
                    m.text = m.text.replace(old, r["replace_to"])
                    await c.send_message(dest, m)
                else: await c.forward_messages(dest, msgs)
            except errors.FloodWaitError: break   # dicoba lagi pada cron berikutnya
            except errors.ChatForwardsRestrictedError: pass
        await mark(g[-1].id)

@app.get("/api/cron")
async def cron(key: str = "", authorization: str = Header("")):
    secret = E.get("CRON_SECRET")
    if not secret or (key != secret and authorization != f"Bearer {secret}"):
        raise HTTPException(401, "Kunci salah")
    deadline = time.time() + 25
    rules = await db("GET", "rules?active=is.true")
    users = list({r["user_id"] for r in rules})
    random.shuffle(users)
    for uid in users:
        if time.time() > deadline: break
        try:
            async with tg(uid, wait=0) as c:
                for r in [x for x in rules if x["user_id"] == uid]:
                    try:
                        fresh = await db("GET", f"rules?id=eq.{r['id']}&active=is.true")
                        if fresh: await run_rule(c, fresh[0], deadline)
                    except Exception as e: logging.warning("Aturan %s gagal: %s", r["id"], e)
        except Exception as e: logging.warning("Akun dilewati: %s", e)
    return {"ok": True}
