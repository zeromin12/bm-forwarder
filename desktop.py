import os, sys, time, secrets, threading, webbrowser
import httpx, uvicorn
from fastapi.responses import FileResponse

folder = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
env = os.path.join(folder, ".env")
if not os.path.exists(env):
    input("File .env belum ada di samping aplikasi. Tekan Enter untuk keluar."); sys.exit(1)
for line in open(env, encoding="utf-8-sig"):
    if "=" in line and not line.startswith("#"):
        k, v = line.strip().split("=", 1); os.environ[k] = v.strip()
os.environ["CRON_SECRET"] = key = secrets.token_hex(16)

from api.index import app
page = os.path.join(getattr(sys, "_MEIPASS", folder), "index.html")
app.get("/")(lambda: FileResponse(page))
BASE = "http://127.0.0.1:8765"

def loop():   # pengganti cron: cek pesan baru tiap 5 detik
    time.sleep(3); webbrowser.open(BASE)
    while True:
        try: httpx.get(f"{BASE}/api/cron", params={"key": key}, timeout=60)
        except Exception as e: print("Gagal cek pesan:", type(e).__name__)
        time.sleep(5)

threading.Thread(target=loop, daemon=True).start()
print("BM Forwarder berjalan. Jangan tutup jendela ini.")
uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
