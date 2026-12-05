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
        safe_redirect = REDIRECT_URI if REDIRECT_URI.endswith('/callback') else REDIRECT_URI.rstrip('/') + '/callback'
        auth_url = f"https://discord.com/api/oauth2/authorize?client_id={CLIENT_ID}&redirect_uri={safe_redirect}&response_type=code&scope=identify"
        
        return HTMLResponse(f'''
            <!DOCTYPE html>
            <html lang="en">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>EXP Luck | Login</title>
                <script src="https://cdn.tailwindcss.com"></script>
                <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;600;800;900&display=swap" rel="stylesheet">
                <style>
                    body {{ 
                        background-color: #0a0c10; 
                        color: white; 
                        font-family: 'Outfit', sans-serif; 
                        display: flex; 
                        justify-content: center; 
                        align-items: center; 
                        height: 100vh; 
                        margin: 0; 
                        overflow: hidden;
                        background-image: radial-gradient(circle at 50% 0%, #10b98122 0%, transparent 50%), radial-gradient(circle at 100% 100%, #ef444422 0%, transparent 50%);
                    }}
                    .orb {{ position: absolute; border-radius: 50%; filter: blur(80px); z-index: 0; animation: float 8s infinite ease-in-out; }}
                    .orb-1 {{ width: 400px; height: 400px; background: rgba(16, 185, 129, 0.15); top: -100px; left: -100px; }}
                    .orb-2 {{ width: 300px; height: 300px; background: rgba(239, 68, 68, 0.1); bottom: -50px; right: -50px; animation-delay: -4s; }}
                    
                    @keyframes float {{
                        0% {{ transform: translate(0, 0) scale(1); }}
                        50% {{ transform: translate(30px, 50px) scale(1.1); }}
                        100% {{ transform: translate(0, 0) scale(1); }}
                    }}
                    .glass-card {{
                        background: rgba(18, 21, 28, 0.7);
                        backdrop-filter: blur(20px);
                        border: 1px solid rgba(255, 255, 255, 0.08);
                        border-radius: 32px;
                        padding: 60px 40px;
                        text-align: center;
                        position: relative;
                        z-index: 10;
                        box-shadow: 0 20px 50px rgba(0,0,0,0.5);
                        animation: slideUp 0.8s cubic-bezier(0.16, 1, 0.3, 1) forwards;
                    }}
                    @keyframes slideUp {{
                        from {{ opacity: 0; transform: translateY(40px); }}
                        to {{ opacity: 1; transform: translateY(0); }}
                    }}
                    .logo-glow {{
                        font-size: 5rem;
                        font-weight: 900;
                        background: linear-gradient(135deg, #10b981 0%, #047857 100%);
                        -webkit-background-clip: text;
                        -webkit-text-fill-color: transparent;
                        text-shadow: 0 0 40px rgba(16, 185, 129, 0.4);
                        margin-bottom: 10px;
                        animation: pulse-glow 3s infinite;
                    }}
                    @keyframes pulse-glow {{
                        0%, 100% {{ filter: drop-shadow(0 0 15px rgba(16,185,129,0.5)); }}
                        50% {{ filter: drop-shadow(0 0 30px rgba(16,185,129,0.8)); }}
                    }}
                    .btn-discord {{
                        background: #5865F2;
                        color: white;
                        padding: 16px 40px;
                        border-radius: 16px;
                        font-size: 1.2rem;
                        font-weight: 800;
                        text-decoration: none;
                        display: inline-flex;
                        align-items: center;
                        justify-content: center;
                        gap: 12px;
                        width: 100%;
                        transition: all 0.3s cubic-bezier(0.175, 0.885, 0.32, 1.275);
                        box-shadow: 0 10px 30px rgba(88, 101, 242, 0.4);
                    }}
                    .btn-discord:hover {{
                        background: #4752C4;
                        transform: translateY(-4px) scale(1.02);
                        box-shadow: 0 15px 40px rgba(88, 101, 242, 0.6);
                    }}
                </style>
            </head>
            <body>
                <div class="orb orb-1"></div>
                <div class="orb orb-2"></div>
                <div class="glass-card">
                    <div class="logo-glow">GL</div>
                    <h1 style="font-size: 2rem; font-weight: 800; margin-bottom: 8px;">Welcome to EXP Luck</h1>
                    <p style="color: #94a3b8; margin-bottom: 40px; font-size: 1.1rem;">The ultimate PS99 Casino experience.</p>
                    <a href="{auth_url}" class="btn-discord">
                        <svg width="28" height="28" viewBox="0 0 127.14 96.36" fill="currentColor"><path d="M107.7,8.07A105.15,105.15,0,0,0,81.47,0a72.06,72.06,0,0,0-3.36,6.83A97.68,97.68,0,0,0,49,6.83,72.37,72.37,0,0,0,45.64,0,105.89,105.89,0,0,0,19.39,8.09C2.79,32.65-1.71,56.6.54,80.21h0A105.73,105.73,0,0,0,32.71,96.36,77.7,77.7,0,0,0,39.6,85.25a68.42,68.42,0,0,1-10.85-5.18c.91-.66,1.8-1.34,2.66-2a75.57,75.57,0,0,0,64.32,0c.87.71,1.76,1.39,2.66,2a68.68,68.68,0,0,1-10.87,5.19,77,77,0,0,0,6.89,11.1,105.25,105.25,0,0,0,32.19-16.14c2.64-27.38-4.51-51.11-19.2-72.15ZM42.45,65.69C36.18,65.69,31,60,31,53s5-12.74,11.43-12.74S54,46,53.89,53,48.84,65.69,42.45,65.69Zm42.24,0C78.41,65.69,73.31,60,73.31,53s5-12.74,11.43-12.74S96.2,46,96.12,53,91.08,65.69,84.69,65.69Z"/></svg>
                        Login with Discord
                    </a>
                    <p style="margin-top: 30px; font-size: 0.9rem; color: #64748b;">By logging in, you agree to our Terms of Service.</p>
                </div>
            </body>
            </html>
        ''')
    
    tax = get_setting("pvp_tax", "10")
    # Fixed the TemplateResponse format here
    return templates.TemplateResponse(request=request, name="index.html", context={"user": user, "tax": tax, "owner_id": OWNER_ID})

@app.get("/callback")
async def callback(request: Request, code: str):
    try:
        async with httpx.AsyncClient() as client:
            data = {
                "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI
            }
            r = await client.post("https://discord.com/api/oauth2/token", data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
            token_data = r.json()
            
            if "access_token" not in token_data:
                return HTMLResponse(f"Authentication failed. Error: {token_data}. Check your Client Secret and Redirect URI in Render Environment Variables.", status_code=400)
                
            user_r = await client.get("https://discord.com/api/users/@me", headers={"Authorization": f"Bearer {token_data['access_token']}"})
            user_data = user_r.json()
            uid = int(user_data["id"])
            uname = user_data["username"]

        db.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (uid, uname))
        
        response = RedirectResponse("/")
        response.set_cookie("user_id", str(uid), httponly=True, max_age=86400*7)
        return response
    except Exception as e:
        print(f"CALLBACK ERROR: {e}")
        return HTMLResponse(f"Internal Server Error during login: {e}", status_code=500)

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
    
    return templates.TemplateResponse(request=request, name="admin.html", context={"user": user, "users": users, "txs": txs, "tax": get_setting("pvp_tax", "10"), "owner_id": OWNER_ID})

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
