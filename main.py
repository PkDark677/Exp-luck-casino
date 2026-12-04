import os
import time
import secrets
import sqlite3
from typing import Optional
from fastapi import FastAPI, Request, Response, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import httpx
import uvicorn
from dotenv import load_dotenv

load_dotenv()

# ================= CONFIG =================
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI", "http://localhost:8000/callback")
SECRET_KEY = os.getenv("SECRET_KEY", secrets.token_hex(32))
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

# ================= DATABASE =================
# Using /tmp/ for Render free tier (Note: Data resets on restart)
db_path = "/tmp/webcasino.db" if os.getenv("RENDER") else "webcasino.db"
db = sqlite3.connect(db_path, check_same_thread=False, timeout=20)
db.row_factory = sqlite3.Row

db.executescript("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    balance INTEGER DEFAULT 1000000,
    is_admin INTEGER DEFAULT 0,
    is_banned INTEGER DEFAULT 0,
    last_daily INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
INSERT OR IGNORE INTO settings (key, value) VALUES ('pvp_tax', '10');
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    type TEXT,
    amount INTEGER,
    status TEXT DEFAULT 'pending',
    created_at INTEGER
);
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prize INTEGER,
    host_id INTEGER,
    ends_at INTEGER,
    winner_id INTEGER DEFAULT 0
);
""")

def now() -> int: return int(time.time())

def get_setting(key: str, default: str):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default

def set_setting(key: str, value: str):
    db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))

app = FastAPI()
templates = Jinja2Templates(directory="templates")

def format_number(value):
    return f"{value:,}"
templates.env.filters['format_number'] = format_number

# Create static folder if it doesn't exist
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

def get_current_user(request: Request) -> Optional[dict]:
    user_id = request.cookies.get("user_id")
    if not user_id: return None
    row = db.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
    return dict(row) if row else None

@app.get("/")
async def index(request: Request):
    user = get_current_user(request)
    if not user:
        auth_url = f"https://discord.com/api/oauth2/authorize?client_id={CLIENT_ID}&redirect_uri={REDIRECT_URI}&response_type=code&scope=identify"
        return HTMLResponse(f'''
            <body style="background:#0f1115; color:white; display:flex; justify-content:center; align-items:center; height:100vh; font-family:sans-serif; margin:0;">
                <div style="text-align:center;">
                    <h1 style="font-size:3rem; margin-bottom:20px; font-weight:800; color:#10b981;">EXP LUCK</h1>
                    <a href="{auth_url}" style="background:#5865F2; padding:15px 40px; border-radius:8px; text-decoration:none; color:white; font-size:20px; font-weight:bold; display:inline-block; transition:0.2s;" onmouseover="this.style.background='#4752C4'" onmouseout="this.style.background='#5865F2'">Login with Discord</a>
                </div>
            </body>
        ''')
    
    tax = get_setting("pvp_tax", "10")
    return templates.TemplateResponse("index.html", {"request": request, "user": user, "tax": tax, "owner_id": OWNER_ID})

@app.get("/callback")
async def callback(request: Request, code: str):
    async with httpx.AsyncClient() as client:
        data = {
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI
        }
        r = await client.post("https://discord.com/api/oauth2/token", data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
        token_data = r.json()
        
        if "access_token" not in token_data:
            return HTMLResponse("Authentication failed. Check your Client Secret and Redirect URI in Render Environment Variables.", status_code=400)
            
        user_r = await client.get("https://discord.com/api/users/@me", headers={"Authorization": f"Bearer {token_data['access_token']}"})
        user_data = user_r.json()
        uid = int(user_data["id"])
        uname = user_data["username"]

    db.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (uid, uname))
    
    response = RedirectResponse("/")
    response.set_cookie("user_id", str(uid), httponly=True, max_age=86400*7)
    return response

@app.get("/logout")
async def logout():
    response = RedirectResponse("/")
    response.delete_cookie("user_id")
    return response

# ================= API =================
@app.post("/api/daily")
async def claim_daily(request: Request):
    user = get_current_user(request)
    if not user: raise HTTPException(status_code=401)
    
    if now() - user["last_daily"] < 86400:
        return JSONResponse({"error": "Already claimed today"}, status_code=400)
        
    reward = 5000000
    db.execute("UPDATE users SET balance = balance + ?, last_daily = ? WHERE user_id = ?", (reward, now(), user["user_id"]))
    return {"success": True, "reward": reward}

@app.post("/api/transaction")
async def create_transaction(request: Request, type: str = Form(...), amount: int = Form(...), username: str = Form(...)):
    user = get_current_user(request)
    if not user: raise HTTPException(status_code=401)
    
    if amount < 1000000:
        return JSONResponse({"error": "Minimum is 1M"}, status_code=400)
        
    db.execute("INSERT INTO transactions (user_id, type, amount, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
               (user["user_id"], type, amount, now()))
    return RedirectResponse("/", status_code=303)

# ================= ADMIN =================
@app.get("/admin")
async def admin_panel(request: Request):
    user = get_current_user(request)
    if not user or (user["user_id"] != OWNER_ID and user["is_admin"] == 0):
        raise HTTPException(status_code=403)
        
    users = [dict(r) for r in db.execute("SELECT * FROM users").fetchall()]
    txs = [dict(r) for r in db.execute("SELECT * FROM transactions WHERE status = 'pending'").fetchall()]
    return templates.TemplateResponse("admin.html", {"request": request, "user": user, "users": users, "txs": txs, "tax": get_setting("pvp_tax", "10"), "owner_id": OWNER_ID})

@app.post("/api/admin/set_tax")
async def set_tax(request: Request, tax: int = Form(...)):
    user = get_current_user(request)
    if user["user_id"] != OWNER_ID: raise HTTPException(status_code=403)
    set_setting("pvp_tax", str(tax))
    return RedirectResponse("/admin", status_code=303)

@app.post("/api/admin/edit_balance")
async def edit_balance(request: Request, target_id: int = Form(...), amount: int = Form(...)):
    user = get_current_user(request)
    if user["user_id"] != OWNER_ID and user["is_admin"] == 0: raise HTTPException(status_code=403)
    db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, target_id))
    return RedirectResponse("/admin", status_code=303)

@app.post("/api/admin/make_admin")
async def make_admin(request: Request, target_id: int = Form(...)):
    user = get_current_user(request)
    if user["user_id"] != OWNER_ID: raise HTTPException(status_code=403)
    db.execute("UPDATE users SET is_admin = 1 WHERE user_id = ?", (target_id,))
    return RedirectResponse("/admin", status_code=303)

@app.post("/api/admin/approve_tx")
async def approve_tx(request: Request, tx_id: int = Form(...)):
    user = get_current_user(request)
    if user["user_id"] != OWNER_ID and user["is_admin"] == 0: raise HTTPException(status_code=403)
    
    tx = db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    if tx and tx["status"] == "pending":
        if tx["type"] == "deposit":
            db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (tx["amount"], tx["user_id"]))
        elif tx["type"] == "withdraw":
            db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (tx["amount"], tx["user_id"]))
            
        db.execute("UPDATE transactions SET status = 'approved' WHERE id = ?", (tx_id,))
    return RedirectResponse("/admin", status_code=303)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
