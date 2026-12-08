import os
import zipfile
import shutil
import py_compile

base_dir = "ExpenseTrack_Portable"

dirs = [
    base_dir,
    os.path.join(base_dir, "expensetrack"),
    os.path.join(base_dir, "static"),
    os.path.join(base_dir, "templates"),
    os.path.join(base_dir, "scripts"),
]
for d in dirs:
    os.makedirs(d, exist_ok=True)

# 1. .env & .env.example
env_content = """# Add your Gemini API key in Account > AI Settings.
AI_PROVIDER=gemini
AI_API_KEY=
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
AI_MODEL=gemini-2.5-flash
DEMO_MODE=1
COOKIE_SECURE=0
"""

env_path = os.path.join(base_dir, ".env")
if not os.path.exists(env_path):
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(env_content)
else:
    with open(env_path, "r", encoding="utf-8") as f:
        existing_env = f.read()
    existing_env = existing_env.replace(
        "[https://generativelanguage.googleapis.com/v1beta]",
        "https://generativelanguage.googleapis.com/v1beta",
    )
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(existing_env)

with open(os.path.join(base_dir, ".env.example"), "w", encoding="utf-8") as f:
    f.write(env_content)

# 2. expensetrack/__init__.py
with open(os.path.join(base_dir, "expensetrack", "__init__.py"), "w", encoding="utf-8") as f:
    f.write('"""ExpenseTrack - Automated Personal Expense Management (OCR & AI)."""\n')

# 3. expensetrack/storage.py
storage_py = '''import sqlite3
import csv
import io
import hashlib
from datetime import datetime

DB_NAME = "expenses_web.db"

CATEGORIES = [
    "Food & Drinks",
    "Groceries",
    "Healthcare",
    "Entertainment",
    "Transportation",
    "Other"
]

DEFAULT_BUDGETS = {
    "Food & Drinks": 3000000,
    "Groceries": 2000000,
    "Healthcare": 1000000,
    "Entertainment": 1000000,
    "Transportation": 1000000,
    "Other": 1000000,
}


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_conn(db_path=DB_NAME):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            store_name TEXT NOT NULL,
            date TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            note TEXT DEFAULT '',
            raw_text TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            month TEXT NOT NULL,
            limit_amount REAL NOT NULL,
            UNIQUE(user_id, category, month),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cur.execute("SELECT id FROM users WHERE username = 'demo'")
    row = cur.fetchone()
    if not row:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO users (username, full_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("demo", "Demo Admin", hash_password("123456"), now)
        )
        demo_id = cur.lastrowid
        seed_demo_data(conn, demo_id)
    conn.commit()
    conn.close()


def ensure_budgets_for_month(conn, user_id: int, month: str):
    cur = conn.cursor()
    for cat, limit_val in DEFAULT_BUDGETS.items():
        cur.execute(
            "INSERT OR IGNORE INTO budgets (user_id, category, month, limit_amount) VALUES (?, ?, ?, ?)",
            (user_id, cat, month, limit_val)
        )


def seed_demo_data(conn, user_id: int):
    month = datetime.now().strftime("%Y-%m")
    ensure_budgets_for_month(conn, user_id, month)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    samples = [
        ("Highlands Coffee", f"{month}-02", 125000, "Food & Drinks", "Iced Milk Coffee + Lotus Tea"),
        ("Co.opmart", f"{month}-05", 850000, "Groceries", "Rice, fresh milk, vegetables"),
        ("Pharmacity", f"{month}-12", 320000, "Healthcare", "Paracetamol + Vitamin C"),
        ("WinMart", f"{month}-16", 850000, "Groceries", "Household goods & week 3 groceries"),
        ("Lotte Cinema", f"{month}-19", 780000, "Entertainment", "4 2D tickets + Popcorn combo"),
        ("CGV Cinemas", f"{month}-23", 350000, "Entertainment", "2 weekend movie tickets"),
        ("GrabCar", f"{month}-25", 132000, "Transportation", "City ride"),
    ]
    cur = conn.cursor()
    for store, dt, amt, cat, note in samples:
        cur.execute(
            "INSERT INTO expenses (user_id, store_name, date, amount, category, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, store, dt, amt, cat, note, now)
        )


def create_user(username: str, full_name: str, password: str, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO users (username, full_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (username.strip().lower(), full_name.strip(), hash_password(password), now)
        )
        user_id = cur.lastrowid
        ensure_budgets_for_month(conn, user_id, datetime.now().strftime("%Y-%m"))
        conn.commit()
        return user_id, None
    except sqlite3.IntegrityError:
        return None, "Username already exists."
    finally:
        conn.close()


def authenticate_user(username: str, password: str, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, username, full_name FROM users WHERE username = ? AND password_hash = ?",
        (username.strip().lower(), hash_password(password))
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id: int, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute("SELECT id, username, full_name, created_at FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def add_expense(user_id: int, store_name: str, date_str: str, amount: float, category: str, note="", raw_text="", db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ensure_budgets_for_month(conn, user_id, date_str[:7])
    cur.execute(
        "INSERT INTO expenses (user_id, store_name, date, amount, category, note, raw_text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, store_name, date_str, amount, category, note, raw_text, now)
    )
    expense_id = cur.lastrowid
    conn.commit()
    conn.close()
    return expense_id


def delete_expense(user_id: int, expense_id: int, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id))
    conn.commit()
    conn.close()


def get_expenses(user_id: int, month=None, category=None, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    query = "SELECT id, store_name, date, amount, category, note FROM expenses WHERE user_id = ?"
    params = [user_id]
    if month and month != "All":
        query += " AND strftime('%Y-%m', date) = ?"
        params.append(month)
    if category and category != "All":
        query += " AND category = ?"
        params.append(category)
    query += " ORDER BY date DESC, id DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def set_budget(user_id: int, category: str, month: str, limit_amount: float, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO budgets (user_id, category, month, limit_amount)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, category, month) DO UPDATE SET limit_amount = excluded.limit_amount
    """, (user_id, category, month, limit_amount))
    conn.commit()
    conn.close()


def get_budget_status(user_id: int, month: str, db_path=DB_NAME):
    conn = get_conn(db_path)
    ensure_budgets_for_month(conn, user_id, month)
    conn.commit()
    cur = conn.cursor()
    results = []
    for cat in CATEGORIES:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE user_id = ? AND category = ? AND strftime('%Y-%m', date) = ?",
            (user_id, cat, month)
        )
        spent = cur.fetchone()[0]
        cur.execute(
            "SELECT limit_amount FROM budgets WHERE user_id = ? AND category = ? AND month = ?",
            (user_id, cat, month)
        )
        row = cur.fetchone()
        limit_val = row[0] if row else 0
        percent = (spent / limit_val * 100) if limit_val > 0 else 0
        if percent >= 100:
            level = "danger"
            label = "DANGER (Exceeded)"
        elif percent >= 80:
            level = "warning"
            label = "WARNING (Near Limit)"
        else:
            level = "safe"
            label = "SAFE"
        results.append({
            "category": cat,
            "spent": spent,
            "limit": limit_val,
            "percent": round(percent, 1),
            "level": level,
            "label": label,
        })
    conn.close()
    return results


def get_weekly_spending(user_id: int, month: str, db_path=DB_NAME):
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute(
        "SELECT date, amount FROM expenses WHERE user_id = ? AND strftime('%Y-%m', date) = ?",
        (user_id, month)
    )
    rows = cur.fetchall()
    conn.close()
    weeks = {"Week 1": 0, "Week 2": 0, "Week 3": 0, "Week 4": 0}
    for r in rows:
        try:
            day = int(r["date"].split("-")[2])
            if day <= 7:
                weeks["Week 1"] += r["amount"]
            elif day <= 14:
                weeks["Week 2"] += r["amount"]
            elif day <= 21:
                weeks["Week 3"] += r["amount"]
            else:
                weeks["Week 4"] += r["amount"]
        except Exception:
            continue
    return weeks


def export_expenses_csv_string(user_id: int, month=None, db_path=DB_NAME) -> str:
    rows = get_expenses(user_id, month=month, db_path=db_path)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Store Name", "Date", "Amount (VND)", "Category", "Note"])
    for r in rows:
        writer.writerow([r["id"], r["store_name"], r["date"], int(r["amount"]), r["category"], r["note"]])
    return "\ufeff" + buf.getvalue()
'''

with open(os.path.join(base_dir, "expensetrack", "storage.py"), "w", encoding="utf-8") as f:
    f.write(storage_py)

# 4. expensetrack/vision.py (Gemini Vision API + Tesseract OCR + Keyword Categorizer)
vision_py = r'''import base64
import json
import re
import urllib.request
from datetime import datetime
from io import BytesIO

try:
    from PIL import Image, ImageOps, ImageEnhance
except ImportError:
    Image = None

try:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
except ImportError:
    pytesseract = None


CATEGORY_KEYWORDS = {
    "Food & Drinks": [
        "highlands", "starbucks", "phuc long", "the coffee house", "trà sữa",
        "cafe", "coffee", "cà phê", "nhà hàng", "quán ăn", "phở", "bún", "cơm",
        "pizza", "kfc", "lotteria", "jollibee", "bánh mì", "ăn uống", "restaurant", "tea"
    ],
    "Groceries": [
        "co.opmart", "coopmart", "winmart", "vinmart", "bach hoa xanh", "bách hóa xanh",
        "circle k", "gs25", "7-eleven", "big c", "go!", "aeon", "siêu thị", "tạp hóa", "mart", "supermarket"
    ],
    "Healthcare": [
        "nhà thuốc", "long châu", "pharmacity", "an khang", "paracetamol",
        "bệnh viện", "phòng khám", "thuốc", "y tế", "vitamin", "khẩu trang", "pharmacy", "hospital", "clinic"
    ],
    "Entertainment": [
        "cgv", "lotte cinema", "galaxy", "bhd", "vé xem phim", "cinema",
        "karaoke", "game", "netflix", "spotify", "khu vui chơi", "movie", "ticket"
    ],
    "Transportation": [
        "grab", "be", "xanh sm", "petrolimex", "xăng", "gửi xe", "vé xe", "taxi", "uber", "parking", "fuel"
    ]
}


def auto_categorize(text: str) -> str:
    lower_text = (text or "").lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in lower_text:
                return category
    return "Other"


def parse_receipt_text(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    store_name = "Unknown"
    for line in lines[:5]:
        if len(line) >= 3 and not re.match(r"^[\d\W]+$", line):
            store_name = line
            break

    date_str = datetime.now().strftime("%Y-%m-%d")
    date_match = re.search(r"(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})", text)
    if date_match:
        d, m, y = date_match.groups()
        if len(y) == 2:
            y = "20" + y
        try:
            date_str = datetime(int(y), int(m), int(d)).strftime("%Y-%m-%d")
        except ValueError:
            pass

    total_amount = 0.0
    total_keywords = ["tổng cộng", "tổng tiền", "tổng số tiền", "thanh toán", "total", "tổng", "cộng", "amount due"]
    candidates = []

    for line in lines:
        lower_line = line.lower()
        numbers = re.findall(r"\d{1,3}(?:[.,]\d{3})+|\d{4,}", line)
        for num_str in numbers:
            clean_num = float(re.sub(r"[.,]", "", num_str))
            if 1000 <= clean_num <= 100000000:
                if any(kw in lower_line for kw in total_keywords):
                    total_amount = max(total_amount, clean_num)
                candidates.append(clean_num)

    if total_amount == 0.0 and candidates:
        total_amount = max(candidates)

    return {
        "store_name": store_name,
        "date": date_str,
        "amount": int(total_amount),
        "category": auto_categorize(text),
        "raw_text": text,
    }


def scan_with_gemini(image_bytes: bytes, mime_type: str, ai_config: dict) -> dict:
    api_key = ai_config.get("AI_API_KEY", "").strip().strip("[]")
    base_url = ai_config.get("AI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").strip().strip("[]").rstrip("/")
    model = ai_config.get("AI_MODEL", "gemini-2.5-flash").strip()

    if not api_key:
        raise ValueError("AI_API_KEY is not configured")

    b64_img = base64.b64encode(image_bytes).decode("utf-8")
    prompt = (
        "Read this receipt image and return ONLY a valid JSON object with these fields: "
        '{"store_name": "store name", "date": "YYYY-MM-DD", "amount": 125000, '
        '"category": "one of: Food & Drinks, Groceries, Healthcare, Entertainment, Transportation, Other", '
        '"note": "short summary of main items", "raw_text": "full receipt text"}. '
        "Do not add markdown or explanations."
    )

    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": mime_type, "data": b64_img}}
            ]
        }]
    }

    url = f"{base_url}/models/{model}:generateContent?key={api_key}"
    headers = {"Content-Type": "application/json"}
    if not api_key.startswith("AIza"):
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    parsed = json.loads(text)
    parsed["engine"] = f"Gemini Vision ({model})"
    return parsed


def scan_with_tesseract(image_bytes: bytes) -> dict:
    if Image is None or pytesseract is None:
        raise RuntimeError("Missing Pillow or pytesseract library.")
    img = Image.open(BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)
    max_width = 1600
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
    img = ImageOps.grayscale(img)
    img = ImageOps.autocontrast(img)
    img = ImageEnhance.Contrast(img).enhance(1.8)
    img = ImageEnhance.Sharpness(img).enhance(2.0)
    try:
        raw_text = pytesseract.image_to_string(img, lang="vie+eng", config="--psm 6")
    except Exception:
        raw_text = pytesseract.image_to_string(img, lang="eng", config="--psm 6")
    parsed = parse_receipt_text(raw_text)
    parsed["note"] = ""
    parsed["engine"] = "Tesseract-OCR"
    return parsed


def scan_receipt(image_bytes: bytes, mime_type: str, ai_config: dict) -> dict:
    if ai_config.get("AI_API_KEY", "").strip():
        try:
            return scan_with_gemini(image_bytes, mime_type, ai_config)
        except Exception as e:
            print(f"[Gemini Vision fallback to Tesseract]: {e}")

    try:
        return scan_with_tesseract(image_bytes)
    except Exception as e:
        raise RuntimeError(f"Unable to scan image (No Gemini Key and Tesseract error: {e})")
'''

with open(os.path.join(base_dir, "expensetrack", "vision.py"), "w", encoding="utf-8") as f:
    f.write(vision_py)

# 5. expensetrack/assistant.py (AI Financial Assistant)
assistant_py = '''import json
import urllib.request
import urllib.error


def _call_gemini_endpoint(url: str, payload: dict, api_key: str) -> str:
    data_bytes = json.dumps(payload).encode("utf-8")
    full_url = f"{url}?key={api_key}"
    headers = {"Content-Type": "application/json"}
    if not api_key.startswith("AIza"):
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(full_url, data=data_bytes, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def ask_financial_assistant(question: str, budget_status: list, expenses: list, ai_config: dict) -> str:
    api_key = ai_config.get("AI_API_KEY", "").strip().strip("[]")
    base_url = ai_config.get("AI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").strip().strip("[]").rstrip("/")
    model = ai_config.get("AI_MODEL", "gemini-2.5-flash").strip()

    total_spent = sum(item["spent"] for item in budget_status)
    total_limit = sum(item["limit"] for item in budget_status)
    over_cats = [b for b in budget_status if b["percent"] >= 100]
    warn_cats = [b for b in budget_status if 80 <= b["percent"] < 100]

    api_error_note = ""
    if api_key:
        context = (
            "You are a concise, helpful personal finance assistant for ExpenseTrack OCR. "
            "Reply in the SAME language as the user's question (Vietnamese if asked in Vietnamese, English if asked in English).\\n"
            f"Total spent this month: {total_spent:,.0f} VND / Total budget: {total_limit:,.0f} VND.\\n"
            f"Budget breakdown: {json.dumps(budget_status, ensure_ascii=False)}\\n"
            f"5 most recent transactions: {json.dumps(expenses[:5], ensure_ascii=False)}\\n"
            f"User question: {question}"
        )
        payload = {"contents": [{"parts": [{"text": context}]}]}
        url = f"{base_url}/models/{model}:generateContent"
        try:
            return _call_gemini_endpoint(url, payload, api_key)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:180]
            except Exception:
                pass
            print(f"[Gemini API HTTP {e.code}]: {err_body}")
            api_error_note = f"(Gemini API HTTP {e.code} — please check API Key AIza... in Tab 6)"
        except Exception as e:
            print(f"[Gemini API Error]: {e}")
            api_error_note = f"(AI Connection Error: {e})"

    lines = [f"📊 Monthly Overview: You have spent {total_spent:,.0f} VND / {total_limit:,.0f} VND."]
    if over_cats:
        names = ", ".join(f"{c['category']} ({c['percent']}%)" for c in over_cats)
        lines.append(f"🚨 RED Alert (Exceeded): {names}. Consider pausing spending in these categories.")
    if warn_cats:
        names = ", ".join(f"{c['category']} ({c['percent']}%)" for c in warn_cats)
        lines.append(f"⚠️ YELLOW Warning (Near limit): {names}. Watch your upcoming purchases.")
    if not over_cats and not warn_cats:
        lines.append("✅ Great job! All categories are currently in the SAFE zone (under 80%).")
    if api_error_note:
        lines.append(f"ℹ️ {api_error_note}")
    else:
        lines.append("💡 Tip: Add a valid Gemini API Key (AIza...) in Account > AI Settings for deeper AI financial advice.")
    return "\\n".join(lines)
'''

with open(os.path.join(base_dir, "expensetrack", "assistant.py"), "w", encoding="utf-8") as f:
    f.write(assistant_py)

# 6. app.py (Flask Backend)
app_py = r'''import os
import re
import sys
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, Response

from expensetrack import storage, vision, assistant


def get_base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = get_base_dir()
ENV_PATH = os.path.join(BASE_DIR, ".env")
DB_PATH = os.path.join(BASE_DIR, "expenses_web.db")

template_folder = os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "templates")
static_folder = os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "static")

app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
app.secret_key = os.environ.get("SECRET_KEY", "expensetrack-local-secret-2026")


def load_env_config():
    cfg = {
        "AI_PROVIDER": "gemini",
        "AI_API_KEY": "",
        "AI_BASE_URL": "https://generativelanguage.googleapis.com/v1beta",
        "AI_MODEL": "gemini-2.5-flash",
        "DEMO_MODE": "1",
        "COOKIE_SECURE": "0",
    }
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip("[]")
    return cfg


def save_env_config(updates: dict):
    cfg = load_env_config()
    for k, v in updates.items():
        cfg[k] = str(v).strip().strip("[]")
    lines = ["# Add your Gemini API key in Account > AI Settings."]
    for k, v in cfg.items():
        lines.append(f"{k}={v}")
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return cfg


storage.init_db(DB_PATH)


def current_user_id():
    return session.get("user_id")


@app.route("/")
def index():
    if not current_user_id():
        return redirect(url_for("auth_page"))
    user = storage.get_user_by_id(current_user_id(), DB_PATH)
    if not user:
        session.clear()
        return redirect(url_for("auth_page"))
    return render_template(
        "index.html",
        user=user,
        categories=storage.CATEGORIES,
        current_month=datetime.now().strftime("%Y-%m"),
        ai_config=load_env_config(),
    )


@app.route("/auth")
def auth_page():
    if current_user_id():
        return redirect(url_for("index"))
    cfg = load_env_config()
    return render_template("auth.html", demo_mode=(cfg.get("DEMO_MODE") == "1"))


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(force=True)
    user = storage.authenticate_user(data.get("username", ""), data.get("password", ""), DB_PATH)
    if not user:
        return jsonify({"ok": False, "error": "Invalid username or password."}), 401
    session["user_id"] = user["id"]
    return jsonify({"ok": True, "user": user})


@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(force=True)
    username = data.get("username", "").strip()
    full_name = data.get("full_name", "").strip() or username
    password = data.get("password", "")
    if len(username) < 3 or len(password) < 4:
        return jsonify({"ok": False, "error": "Username must be >= 3 chars and password >= 4 chars."}), 400
    uid, err = storage.create_user(username, full_name, password, DB_PATH)
    if err:
        return jsonify({"ok": False, "error": err}), 400
    session["user_id"] = uid
    return jsonify({"ok": True})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/scan", methods=["POST"])
def api_scan():
    if not current_user_id():
        return jsonify({"ok": False, "error": "Not logged in"}), 401
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "No receipt image selected"}), 400
    f = request.files["file"]
    img_bytes = f.read()
    mime_type = f.mimetype or "image/png"
    try:
        result = vision.scan_receipt(img_bytes, mime_type, load_env_config())
        return jsonify({"ok": True, "data": result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/expenses", methods=["GET", "POST"])
def api_expenses():
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401

    if request.method == "GET":
        month = request.args.get("month") or None
        category = request.args.get("category") or None
        rows = storage.get_expenses(uid, month=month, category=category, db_path=DB_PATH)
        return jsonify({"ok": True, "items": rows})

    data = request.get_json(force=True)
    store = data.get("store_name", "").strip()
    date_str = data.get("date", "").strip()
    digits = re.sub(r"[^\d]", "", str(data.get("amount", "")))
    category = data.get("category", "Other")
    note = data.get("note", "").strip()
    raw_text = data.get("raw_text", "")

    if not store or not digits:
        return jsonify({"ok": False, "error": "Please enter Store Name and Amount."}), 400
    try:
        date_str = datetime.strptime(date_str, "%Y-%m-%d").strftime("%Y-%m-%d")
        amount = float(digits)
        if amount <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"ok": False, "error": "Invalid date (YYYY-MM-DD) or amount."}), 400

    expense_id = storage.add_expense(uid, store, date_str, amount, category, note, raw_text, DB_PATH)
    month = date_str[:7]
    statuses = storage.get_budget_status(uid, month, DB_PATH)
    alert = next((s for s in statuses if s["category"] == category), None)
    return jsonify({"ok": True, "id": expense_id, "alert": alert})


@app.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
def api_delete_expense(expense_id):
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401
    storage.delete_expense(uid, expense_id, DB_PATH)
    return jsonify({"ok": True})


@app.route("/api/budgets", methods=["GET", "POST"])
def api_budgets():
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401

    if request.method == "GET":
        month = request.args.get("month") or datetime.now().strftime("%Y-%m")
        return jsonify({"ok": True, "items": storage.get_budget_status(uid, month, DB_PATH)})

    data = request.get_json(force=True)
    month = data.get("month", datetime.now().strftime("%Y-%m")).strip()
    category = data.get("category", "")
    digits = re.sub(r"[^\d]", "", str(data.get("limit", "")))
    if not category or not digits:
        return jsonify({"ok": False, "error": "Invalid budget details."}), 400
    storage.set_budget(uid, category, month, float(digits), DB_PATH)
    return jsonify({"ok": True, "items": storage.get_budget_status(uid, month, DB_PATH)})


@app.route("/api/analytics", methods=["GET"])
def api_analytics():
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401
    month = request.args.get("month") or datetime.now().strftime("%Y-%m")
    budgets = storage.get_budget_status(uid, month, DB_PATH)
    weekly = storage.get_weekly_spending(uid, month, DB_PATH)
    return jsonify({"ok": True, "budgets": budgets, "weekly": weekly})


@app.route("/api/export.csv")
def api_export_csv():
    uid = current_user_id()
    if not uid:
        return redirect(url_for("auth_page"))
    month = request.args.get("month") or None
    csv_data = storage.export_expenses_csv_string(uid, month=month, db_path=DB_PATH)
    filename = f"expenses_{month or 'all'}.csv"
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.route("/api/chat", methods=["POST"])
def api_chat():
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401
    data = request.get_json(force=True)
    month = data.get("month") or datetime.now().strftime("%Y-%m")
    q = data.get("message", "").strip()
    budgets = storage.get_budget_status(uid, month, DB_PATH)
    expenses = storage.get_expenses(uid, month=month, db_path=DB_PATH)
    reply = assistant.ask_financial_assistant(q, budgets, expenses, load_env_config())
    return jsonify({"ok": True, "reply": reply})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    uid = current_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Not logged in"}), 401
    user = storage.get_user_by_id(uid, DB_PATH)
    if not user or user["username"] != "demo":
        return jsonify({"ok": False, "error": "Only the demo admin account can edit AI settings."}), 403
    if request.method == "GET":
        return jsonify({"ok": True, "config": load_env_config()})
    data = request.get_json(force=True)
    allowed = {k: str(data[k]).strip() for k in ("AI_PROVIDER", "AI_API_KEY", "AI_BASE_URL", "AI_MODEL") if k in data}
    cfg = save_env_config(allowed)
    return jsonify({"ok": True, "config": cfg})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False)
'''

with open(os.path.join(base_dir, "app.py"), "w", encoding="utf-8") as f:
    f.write(app_py)

# 7. scripts/launch_expensetrack.py
launcher_py = '''import socket
import threading
import time
import webbrowser
from app import app


def find_free_port(default=5050):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", default)) != 0:
            return default
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def open_browser(url):
    time.sleep(1.2)
    webbrowser.open(url)


if __name__ == "__main__":
    port = find_free_port(5050)
    url = f"http://127.0.0.1:{port}"
    threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    print(f"ExpenseTrack is running at {url} (Close this window to exit)")
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
'''

with open(os.path.join(base_dir, "scripts", "launch_expensetrack.py"), "w", encoding="utf-8") as f:
    f.write(launcher_py)

# 8. Start_ExpenseTrack.bat (cho bản chạy thử nhanh)
bat_content = """@echo off
cd /d "%~dp0"
python -m scripts.launch_expensetrack
pause
"""
with open(os.path.join(base_dir, "Start_ExpenseTrack.bat"), "w", encoding="utf-8") as f:
    f.write(bat_content)

# 9. static/style.css, templates/auth.html, templates/index.html, static/app.js
style_css = '''* { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', system-ui, sans-serif; }
body { background: #f3f6fb; color: #1e293b; min-height: 100vh; }
.auth-body { display: flex; align-items: center; justify-content: center; background: linear-gradient(135deg, #0f172a, #1e3a8a); }
.auth-card { background: #fff; width: 100%; max-width: 420px; border-radius: 16px; padding: 32px; box-shadow: 0 20px 50px rgba(0,0,0,0.25); }
.brand-row { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
.brand-logo { width: 42px; height: 42px; border-radius: 12px; background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 20px; }
.auth-tabs { display: flex; gap: 8px; margin-bottom: 18px; }
.auth-tabs button { flex: 1; padding: 10px; border: 1px solid #cbd5e1; background: #f8fafc; border-radius: 8px; cursor: pointer; font-weight: 600; }
.auth-tabs button.active { background: #2563eb; color: #fff; border-color: #2563eb; }
.app-shell { display: flex; min-height: 100vh; }
.sidebar { width: 250px; background: #0f172a; color: #e2e8f0; padding: 20px 16px; display: flex; flex-direction: column; gap: 8px; }
.sidebar .brand-row { color: #fff; padding-bottom: 16px; border-bottom: 1px solid #1e293b; margin-bottom: 8px; }
.nav-btn { text-align: left; padding: 12px 14px; border: none; border-radius: 10px; background: transparent; color: #cbd5e1; font-size: 14px; font-weight: 600; cursor: pointer; transition: 0.15s; }
.nav-btn:hover { background: #1e293b; color: #fff; }
.nav-btn.active { background: #2563eb; color: #fff; }
.sidebar-footer { margin-top: auto; padding-top: 16px; border-top: 1px solid #1e293b; font-size: 13px; }
.logout-btn { width: 100%; margin-top: 10px; padding: 9px; border: 1px solid #475569; background: transparent; color: #f87171; border-radius: 8px; cursor: pointer; font-weight: 600; }
.logout-btn:hover { background: #ef4444; color: #fff; border-color: #ef4444; }
.main-content { flex: 1; padding: 26px 32px; overflow-y: auto; }
.screen { display: none; }
.screen.active { display: block; }
.page-title { font-size: 22px; font-weight: 700; margin-bottom: 18px; color: #0f172a; }
.grid-2 { display: grid; grid-template-columns: 1fr 1.15fr; gap: 20px; }
.card { background: #fff; border-radius: 14px; padding: 20px; box-shadow: 0 4px 16px rgba(15,23,42,0.06); margin-bottom: 18px; }
.card h3 { font-size: 16px; margin-bottom: 14px; color: #0f172a; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; font-weight: 600; color: #475569; margin-bottom: 6px; }
.form-group input, .form-group select, .form-group textarea {
    width: 100%; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px; outline: none;
}
.form-group input:focus, .form-group select:focus { border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37,99,235,0.12); }
.money-wrap { display: flex; align-items: center; gap: 8px; }
.money-wrap input { font-weight: 700; color: #0f172a; }
.money-unit { font-weight: 700; color: #2563eb; white-space: nowrap; }
.btn { padding: 10px 16px; border: none; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 14px; }
.btn-primary { background: #2563eb; color: #fff; }
.btn-primary:hover { background: #1d4ed8; }
.btn-success { background: #16a34a; color: #fff; }
.btn-danger { background: #ef4444; color: #fff; }
.btn-outline { background: #fff; border: 1px solid #cbd5e1; color: #334155; }
.preview-box { border: 2px dashed #cbd5e1; border-radius: 12px; min-height: 290px; display: flex; align-items: center; justify-content: center; background: #f8fafc; overflow: hidden; margin-top: 12px; }
.preview-box img { max-width: 100%; max-height: 360px; object-fit: contain; }
.toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 14px; }
.toolbar input, .toolbar select { padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td { padding: 11px 12px; border-bottom: 1px solid #e2e8f0; text-align: left; }
th { background: #f8fafc; color: #475569; font-weight: 700; }
.budget-item { border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; background: #fff; }
.budget-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; font-weight: 600; }
.badge { padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; color: #fff; }
.badge.safe { background: #16a34a; }
.badge.warning { background: #f59e0b; }
.badge.danger { background: #ef4444; }
.progress-track { height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }
.progress-fill { height: 100%; border-radius: 999px; transition: width 0.3s; }
.progress-fill.safe { background: #16a34a; }
.progress-fill.warning { background: #f59e0b; }
.progress-fill.danger { background: #ef4444; }
.chat-log { height: 340px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; background: #f8fafc; margin-bottom: 12px; display: flex; flex-direction: column; gap: 10px; }
.msg { padding: 10px 14px; border-radius: 12px; max-width: 82%; white-space: pre-line; font-size: 14px; line-height: 1.5; }
.msg.user { align-self: flex-end; background: #2563eb; color: #fff; }
.msg.bot { align-self: flex-start; background: #fff; border: 1px solid #cbd5e1; color: #0f172a; }
.toast { position: fixed; top: 20px; right: 20px; padding: 14px 18px; border-radius: 10px; color: #fff; font-weight: 600; box-shadow: 0 10px 25px rgba(0,0,0,0.2); z-index: 999; display: none; max-width: 380px; }
.toast.safe { background: #16a34a; }
.toast.warning { background: #f59e0b; }
.toast.danger { background: #ef4444; }
@media (max-width: 900px) {
    .app-shell { flex-direction: column; }
    .sidebar { width: 100%; flex-direction: row; flex-wrap: wrap; }
    .grid-2 { grid-template-columns: 1fr; }
}
'''
with open(os.path.join(base_dir, "static", "style.css"), "w", encoding="utf-8") as f:
    f.write(style_css)

auth_html = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sign In - ExpenseTrack OCR</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body class="auth-body">
    <div class="auth-card">
        <div class="brand-row">
            <div class="brand-logo">ET</div>
            <div>
                <h2 style="font-size:20px;">ExpenseTrack OCR</h2>
                <p style="font-size:13px;color:#64748b;">Smart Expense Management with OCR & AI</p>
            </div>
        </div>
        <div class="auth-tabs">
            <button id="tab-login" class="active" onclick="switchAuth('login')">Sign In</button>
            <button id="tab-reg" onclick="switchAuth('register')">Sign Up</button>
        </div>
        <form id="auth-form">
            <div class="form-group" id="fullname-wrap" style="display:none;">
                <label>Full Name</label>
                <input type="text" id="full_name" placeholder="e.g. John Doe">
            </div>
            <div class="form-group">
                <label>Username</label>
                <input type="text" id="username" required value="{{ 'demo' if demo_mode else '' }}">
            </div>
            <div class="form-group">
                <label>Password</label>
                <input type="password" id="password" required value="{{ '123456' if demo_mode else '' }}">
            </div>
            <p id="auth-err" style="color:#ef4444;font-size:13px;margin-bottom:10px;"></p>
            <button type="submit" class="btn btn-primary" style="width:100%;" id="submit-btn">Sign In</button>
        </form>
    </div>
    <script>
        let mode = 'login';
        function switchAuth(m) {
            mode = m;
            document.getElementById('tab-login').classList.toggle('active', m === 'login');
            document.getElementById('tab-reg').classList.toggle('active', m === 'register');
            document.getElementById('fullname-wrap').style.display = m === 'register' ? 'block' : 'none';
            document.getElementById('submit-btn').innerText = m === 'login' ? 'Sign In' : 'Create Account';
            document.getElementById('auth-err').innerText = '';
        }
        document.getElementById('auth-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const payload = {
                username: document.getElementById('username').value,
                password: document.getElementById('password').value,
                full_name: document.getElementById('full_name').value
            };
            const url = mode === 'login' ? '/api/login' : '/api/register';
            const res = await fetch(url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (data.ok) {
                window.location.href = '/';
            } else {
                document.getElementById('auth-err').innerText = data.error || 'An error occurred.';
            }
        });
    </script>
</body>
</html>
'''
with open(os.path.join(base_dir, "templates", "auth.html"), "w", encoding="utf-8") as f:
    f.write(auth_html)

index_html = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ExpenseTrack OCR - Personal Expense Manager</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
<div id="toast" class="toast"></div>
<div class="app-shell">
    <aside class="sidebar">
        <div class="brand-row">
            <div class="brand-logo">ET</div>
            <div>
                <div style="font-weight:700;font-size:16px;">ExpenseTrack</div>
                <div style="font-size:12px;color:#94a3b8;">OCR & AI Finance</div>
            </div>
        </div>
        <button class="nav-btn active" onclick="showScreen('scan', this)">📷 1. Scan & Add Receipt</button>
        <button class="nav-btn" onclick="showScreen('history', this)">📋 2. Expense History</button>
        <button class="nav-btn" onclick="showScreen('budget', this)">🚦 3. Budgets & Alerts</button>
        <button class="nav-btn" onclick="showScreen('analysis', this)">📊 4. Reports & Charts</button>
        <button class="nav-btn" onclick="showScreen('chat', this)">🤖 5. AI Financial Assistant</button>
        {% if user.username == 'demo' %}
        <button class="nav-btn" onclick="showScreen('account', this)">⚙️ 6. Account & AI Settings</button>
        {% endif %}
        <div class="sidebar-footer">
            <div>👤 <b>{{ user.full_name }}</b> (@{{ user.username }})</div>
            <button class="logout-btn" onclick="logout()">Sign Out</button>
        </div>
    </aside>

    <main class="main-content">
        <section id="screen-scan" class="screen active">
            <h1 class="page-title">Automated Receipt Scanner (OCR / Gemini Vision)</h1>
            <div class="grid-2">
                <div class="card">
                    <h3>Receipt Image</h3>
                    <div style="display:flex; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
                        <input type="file" id="receipt-file" accept="image/*" style="display:none;">
                        <button type="button" class="btn btn-outline" onclick="document.getElementById('receipt-file').click()">🖼️ Choose Image</button>
                        <button type="button" class="btn btn-primary" id="btn-open-cam" onclick="openCamera()">📸 Open Camera</button>
                        <button type="button" class="btn btn-danger" id="btn-snap" onclick="capturePhoto()" style="display:none;">⭕ Capture</button>
                        <button type="button" class="btn btn-outline" id="btn-close-cam" onclick="closeCamera()" style="display:none;">✖️ Close Cam</button>
                        <button type="button" class="btn btn-success" onclick="scanReceipt()">🔍 Scan OCR</button>
                    </div>
                    <span id="scan-status" style="font-size:13px; color:#2563eb;"></span>
                    <div id="camera-wrap" style="display:none; margin-top:10px; text-align:center;">
                        <video id="camera-video" autoplay playsinline style="width:100%; max-height:340px; border-radius:10px; background:#000;"></video>
                        <canvas id="camera-canvas" style="display:none;"></canvas>
                    </div>
                    <div class="preview-box" id="preview-box">
                        <span style="color:#94a3b8;">No receipt image selected</span>
                    </div>
                </div>

                <div class="card">
                    <h3>Extracted Details (Editable)</h3>
                    <div class="form-group">
                        <label>Store Name</label>
                        <input type="text" id="ent-store" placeholder="e.g. Highlands Coffee">
                    </div>
                    <div class="form-group">
                        <label>Transaction Date (YYYY-MM-DD)</label>
                        <input type="date" id="ent-date">
                    </div>
                    <div class="form-group">
                        <label>Total Amount (auto-formatted with dots)</label>
                        <div class="money-wrap">
                            <input type="text" id="ent-amount" placeholder="e.g. 125.000" oninput="formatMoneyInput(this)">
                            <span class="money-unit">VND</span>
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Category (Auto-classified)</label>
                        <select id="ent-category">
                            {% for cat in categories %}
                            <option value="{{ cat }}">{{ cat }}</option>
                            {% endfor %}
                        </select>
                    </div>
                    <div class="form-group">
                        <label>Note</label>
                        <input type="text" id="ent-note" placeholder="Optional note">
                    </div>
                    <button class="btn btn-success" style="width:100%;" onclick="saveExpense()">💾 Confirm & Save Expense</button>
                    <div class="form-group" style="margin-top:14px;">
                        <label>Raw OCR Text</label>
                        <textarea id="ent-raw" rows="5" readonly style="background:#f8fafc;font-family:Consolas,monospace;font-size:12px;"></textarea>
                    </div>
                </div>
            </div>
        </section>

        <section id="screen-history" class="screen">
            <h1 class="page-title">Expense History</h1>
            <div class="card">
                <div class="toolbar">
                    <label>Month:</label>
                    <input type="month" id="filter-month" value="{{ current_month }}">
                    <label>Category:</label>
                    <select id="filter-category">
                        <option value="All">All</option>
                        {% for cat in categories %}
                        <option value="{{ cat }}">{{ cat }}</option>
                        {% endfor %}
                    </select>
                    <button class="btn btn-primary" onclick="loadHistory()">🔍 Filter</button>
                    <button class="btn btn-outline" style="margin-left:auto;" onclick="exportCsv()">📤 Export CSV</button>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Store</th>
                            <th>Date</th>
                            <th>Amount</th>
                            <th>Category</th>
                            <th>Note</th>
                            <th>Action</th>
                        </tr>
                    </thead>
                    <tbody id="history-tbody"></tbody>
                </table>
            </div>
        </section>

        <section id="screen-budget" class="screen">
            <h1 class="page-title">Budget Management & 3-Level Alerts</h1>
            <div class="card">
                <h3>Set Monthly Limit</h3>
                <div class="toolbar">
                    <input type="month" id="budget-month" value="{{ current_month }}" onchange="loadBudgets()">
                    <select id="budget-category">
                        {% for cat in categories %}
                        <option value="{{ cat }}">{{ cat }}</option>
                        {% endfor %}
                    </select>
                    <input type="text" id="budget-limit" placeholder="Limit (e.g. 3.000.000)" oninput="formatMoneyInput(this)">
                    <button class="btn btn-primary" onclick="saveBudget()">Update Budget</button>
                </div>
            </div>
            <div class="card">
                <h3>Spending Status (Green &lt;80% | Yellow 80–99% | Red &ge;100%)</h3>
                <div id="budget-list"></div>
            </div>
        </section>

        <section id="screen-analysis" class="screen">
            <h1 class="page-title">Visual Reports & Analytics</h1>
            <div class="card">
                <div class="toolbar">
                    <label>Select Month:</label>
                    <input type="month" id="report-month" value="{{ current_month }}">
                    <button class="btn btn-primary" onclick="loadAnalytics()">📊 Refresh Charts</button>
                </div>
            </div>
            <div class="grid-2">
                <div class="card">
                    <h3>Spending by Category</h3>
                    <canvas id="pie-chart" width="420" height="300"></canvas>
                    <div id="pie-legend" style="margin-top:10px;font-size:13px;"></div>
                </div>
                <div class="card">
                    <h3>Weekly Spending Comparison (Thousand VND)</h3>
                    <canvas id="bar-chart" width="440" height="300"></canvas>
                </div>
            </div>
        </section>

        <section id="screen-chat" class="screen">
            <h1 class="page-title">Personal AI Financial Assistant</h1>
            <div class="card">
                <div class="chat-log" id="chat-log">
                    <div class="msg bot">Hello! Ask me anything about your spending this month (e.g., "Am I close to exceeding any budget?").</div>
                </div>
                <div class="toolbar" style="margin-bottom:0;">
                    <input type="text" id="chat-input" style="flex:1;" placeholder="Type your question...">
                    <button class="btn btn-primary" onclick="sendChat()">Send</button>
                </div>
            </div>
        </section>

        {% if user.username == 'demo' %}
        <section id="screen-account" class="screen">
            <h1 class="page-title">Account Profile & AI Settings (.env)</h1>
            <div class="card" style="max-width:600px;">
                <h3>Gemini AI Configuration (Saved directly to .env)</h3>
                <div class="form-group">
                    <label>AI Provider</label>
                    <input type="text" id="cfg-provider" value="{{ ai_config.AI_PROVIDER }}">
                </div>
                <div class="form-group">
                    <label>Gemini API Key (leave blank to use offline Tesseract-OCR)</label>
                    <input type="password" id="cfg-apikey" value="{{ ai_config.AI_API_KEY }}" placeholder="AIzaSy...">
                </div>
                <div class="form-group">
                    <label>AI Base URL</label>
                    <input type="text" id="cfg-baseurl" value="{{ ai_config.AI_BASE_URL }}">
                </div>
                <div class="form-group">
                    <label>AI Model</label>
                    <input type="text" id="cfg-model" value="{{ ai_config.AI_MODEL }}">
                </div>
                <button class="btn btn-primary" onclick="saveSettings()">💾 Save AI Settings</button>
            </div>
        </section>
        {% endif %}
    </main>
</div>
<script src="/static/app.js"></script>
</body>
</html>
'''
with open(os.path.join(base_dir, "templates", "index.html"), "w", encoding="utf-8") as f:
    f.write(index_html)

app_js = """function formatDots(num) {
    const n = Math.round(Number(num) || 0);
    const re = new RegExp("\\\\B(?=(\\\\d{3})+(?!\\\\d))", "g");
    return n.toString().replace(re, ".");
}

function formatMoneyInput(el) {
    const re = new RegExp("[^\\\\d]", "g");
    const digits = el.value.replace(re, "");
    el.value = digits ? formatDots(digits) : "";
}

function showToast(msg, level = "safe") {
    const t = document.getElementById("toast");
    if (!t) return;
    t.className = "toast " + level;
    t.innerText = msg;
    t.style.display = "block";
    clearTimeout(window._toastTimer);
    window._toastTimer = setTimeout(() => { t.style.display = "none"; }, 4200);
}

function showScreen(name, btn) {
    document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
    document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("active"));
    const target = document.getElementById("screen-" + name);
    if (target) target.classList.add("active");
    if (btn) btn.classList.add("active");
    if (name === "history") loadHistory();
    if (name === "budget") loadBudgets();
    if (name === "analysis") loadAnalytics();
}

async function logout() {
    await fetch("/api/logout", { method: "POST" });
    window.location.href = "/auth";
}

let selectedReceiptFile = null;
let cameraStream = null;

function handleFileSelect(e) {
    const file = e.target.files[0];
    if (!file) return;
    closeCamera();
    selectedReceiptFile = file;
    const url = URL.createObjectURL(file);
    document.getElementById("preview-box").innerHTML = `<img src="${url}" alt="Receipt">`;
}

async function openCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        showToast("Your browser does not support direct camera access!", "danger");
        return;
    }
    try {
        cameraStream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: "environment" },
            audio: false
        });
        const video = document.getElementById("camera-video");
        video.srcObject = cameraStream;
        document.getElementById("camera-wrap").style.display = "block";
        document.getElementById("preview-box").style.display = "none";
        document.getElementById("btn-open-cam").style.display = "none";
        document.getElementById("btn-snap").style.display = "inline-block";
        document.getElementById("btn-close-cam").style.display = "inline-block";
    } catch (err) {
        showToast("Unable to open camera (please allow Camera permission in your browser).", "danger");
    }
}

function capturePhoto() {
    const video = document.getElementById("camera-video");
    const canvas = document.getElementById("camera-canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob((blob) => {
        selectedReceiptFile = new File([blob], "receipt_cam.jpg", { type: "image/jpeg" });
        const url = URL.createObjectURL(blob);
        document.getElementById("preview-box").innerHTML = `<img src="${url}" alt="Captured Receipt">`;
        closeCamera();
        showToast("Photo captured! Click 'Scan OCR' to read it.", "safe");
    }, "image/jpeg", 0.92);
}

function closeCamera() {
    if (cameraStream) {
        cameraStream.getTracks().forEach(t => t.stop());
        cameraStream = null;
    }
    document.getElementById("camera-wrap").style.display = "none";
    document.getElementById("preview-box").style.display = "flex";
    document.getElementById("btn-open-cam").style.display = "inline-block";
    document.getElementById("btn-snap").style.display = "none";
    document.getElementById("btn-close-cam").style.display = "none";
}

document.addEventListener("DOMContentLoaded", () => {
    const today = new Date().toISOString().slice(0, 10);
    const dtEl = document.getElementById("ent-date");
    if (dtEl) dtEl.value = today;
    const fileEl = document.getElementById("receipt-file");
    if (fileEl) fileEl.addEventListener("change", handleFileSelect);
});

async function scanReceipt() {
    if (!selectedReceiptFile) {
        showToast("Please choose or capture a receipt image first!", "warning");
        return;
    }
    const statusEl = document.getElementById("scan-status");
    statusEl.innerText = "Scanning OCR...";
    const fd = new FormData();
    fd.append("file", selectedReceiptFile);

    const res = await fetch("/api/scan", { method: "POST", body: fd });
    const data = await res.json();
    statusEl.innerText = "";

    if (!data.ok) {
        showToast(data.error || "Failed to scan receipt", "danger");
        return;
    }
    const d = data.data;
    document.getElementById("ent-store").value = d.store_name || "";
    document.getElementById("ent-date").value = d.date || new Date().toISOString().slice(0, 10);
    document.getElementById("ent-amount").value = d.amount ? formatDots(d.amount) : "";
    document.getElementById("ent-category").value = d.category || "Other";
    document.getElementById("ent-note").value = d.note || "";
    document.getElementById("ent-raw").value = d.raw_text || "";
    showToast(`Scanned successfully with ${d.engine}! Please review details.`, "safe");
}

async function saveExpense() {
    const payload = {
        store_name: document.getElementById("ent-store").value,
        date: document.getElementById("ent-date").value,
        amount: document.getElementById("ent-amount").value,
        category: document.getElementById("ent-category").value,
        note: document.getElementById("ent-note").value,
        raw_text: document.getElementById("ent-raw").value,
    };
    const res = await fetch("/api/expenses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!data.ok) {
        showToast(data.error, "danger");
        return;
    }
    const a = data.alert;
    if (a && a.level === "danger") {
        showToast(`BUDGET EXCEEDED '${a.category}': ${formatDots(a.spent)} / ${formatDots(a.limit)} VND (${a.percent}%)`, "danger");
    } else if (a && a.level === "warning") {
        showToast(`WARNING '${a.category}' reached ${a.percent}% of budget!`, "warning");
    } else {
        showToast("Expense saved to history!", "safe");
    }
    document.getElementById("ent-store").value = "";
    document.getElementById("ent-amount").value = "";
    document.getElementById("ent-note").value = "";
}

async function loadHistory() {
    const month = document.getElementById("filter-month").value;
    const cat = document.getElementById("filter-category").value;
    const res = await fetch(`/api/expenses?month=${encodeURIComponent(month)}&category=${encodeURIComponent(cat)}`);
    const data = await res.json();
    const tbody = document.getElementById("history-tbody");
    tbody.innerHTML = "";
    if (!data.items.length) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:#94a3b8;">No transactions found</td></tr>`;
        return;
    }
    data.items.forEach(r => {
        tbody.innerHTML += `
            <tr>
                <td>${r.id}</td>
                <td><b>${r.store_name}</b></td>
                <td>${r.date}</td>
                <td style="font-weight:700;color:#0f172a;">${formatDots(r.amount)} VND</td>
                <td>${r.category}</td>
                <td>${r.note || ""}</td>
                <td><button class="btn btn-danger" style="padding:5px 10px;font-size:12px;" onclick="deleteExpense(${r.id})">Delete</button></td>
            </tr>`;
    });
}

async function deleteExpense(id) {
    if (!confirm("Are you sure you want to delete this transaction?")) return;
    await fetch(`/api/expenses/${id}`, { method: "DELETE" });
    showToast("Transaction deleted.", "safe");
    loadHistory();
}

function exportCsv() {
    const month = document.getElementById("filter-month").value;
    window.location.href = `/api/export.csv?month=${encodeURIComponent(month)}`;
}

async function loadBudgets() {
    const month = document.getElementById("budget-month").value;
    const res = await fetch(`/api/budgets?month=${encodeURIComponent(month)}`);
    const data = await res.json();
    const list = document.getElementById("budget-list");
    list.innerHTML = "";
    data.items.forEach(b => {
        const w = Math.min(b.percent, 100);
        list.innerHTML += `
            <div class="budget-item">
                <div class="budget-head">
                    <span>${b.category}: ${formatDots(b.spent)} / ${formatDots(b.limit)} VND (${b.percent}%)</span>
                    <span class="badge ${b.level}">${b.label}</span>
                </div>
                <div class="progress-track">
                    <div class="progress-fill ${b.level}" style="width:${w}%"></div>
                </div>
            </div>`;
    });
}

async function saveBudget() {
    const payload = {
        month: document.getElementById("budget-month").value,
        category: document.getElementById("budget-category").value,
        limit: document.getElementById("budget-limit").value,
    };
    const res = await fetch("/api/budgets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (data.ok) {
        showToast("Budget updated!", "safe");
        document.getElementById("budget-limit").value = "";
        loadBudgets();
    } else {
        showToast(data.error, "danger");
    }
}

async function loadAnalytics() {
    const month = document.getElementById("report-month").value;
    const res = await fetch(`/api/analytics?month=${encodeURIComponent(month)}`);
    const data = await res.json();
    drawPieChart(data.budgets);
    drawBarChart(data.weekly);
}

function drawPieChart(budgets) {
    const canvas = document.getElementById("pie-chart");
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const items = budgets.filter(b => b.spent > 0);
    const total = items.reduce((s, b) => s + b.spent, 0);
    const colors = ["#2563eb", "#16a34a", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4"];
    const legend = document.getElementById("pie-legend");
    legend.innerHTML = "";

    if (!total) {
        ctx.fillStyle = "#64748b";
        ctx.font = "15px Segoe UI";
        ctx.fillText("No data for this month", 130, 150);
        return;
    }

    let start = -Math.PI / 2;
    const cx = 210, cy = 150, r = 115;
    items.forEach((item, idx) => {
        const slice = (item.spent / total) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, r, start, start + slice);
        ctx.closePath();
        ctx.fillStyle = colors[idx % colors.length];
        ctx.fill();
        start += slice;

        const pct = ((item.spent / total) * 100).toFixed(1);
        legend.innerHTML += `<div style="margin:4px 0;"><span style="display:inline-block;width:12px;height:12px;background:${colors[idx % colors.length]};border-radius:3px;margin-right:6px;"></span><b>${item.category}</b>: ${formatDots(item.spent)} VND (${pct}%)</div>`;
    });
}

function drawBarChart(weekly) {
    const canvas = document.getElementById("bar-chart");
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const labels = Object.keys(weekly);
    const values = Object.values(weekly).map(v => v / 1000);
    const maxVal = Math.max(...values, 100);
    const padL = 55, padB = 40, padT = 30, chartH = canvas.height - padB - padT;
    const barW = 58, gap = 36;

    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padL, padT);
    ctx.lineTo(padL, padT + chartH);
    ctx.lineTo(canvas.width - 20, padT + chartH);
    ctx.stroke();

    labels.forEach((lbl, i) => {
        const h = (values[i] / maxVal) * (chartH - 15);
        const x = padL + 24 + i * (barW + gap);
        const y = padT + chartH - h;

        ctx.fillStyle = "#2563eb";
        ctx.fillRect(x, y, barW, h);

        ctx.fillStyle = "#0f172a";
        ctx.font = "12px Segoe UI";
        ctx.textAlign = "center";
        ctx.fillText(lbl, x + barW / 2, padT + chartH + 20);
        ctx.fillText(formatDots(values[i]) + "k", x + barW / 2, y - 6);
    });
}

async function sendChat() {
    const inp = document.getElementById("chat-input");
    const msg = inp.value.trim();
    if (!msg) return;
    const log = document.getElementById("chat-log");
    log.innerHTML += `<div class="msg user">${msg}</div>`;
    inp.value = "";

    const monthEl = document.getElementById("report-month");
    const month = monthEl ? monthEl.value : "";
    const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg, month })
    });
    const data = await res.json();
    log.innerHTML += `<div class="msg bot">${data.reply}</div>`;
    log.scrollTop = log.scrollHeight;
}

async function saveSettings() {
    const payload = {
        AI_PROVIDER: document.getElementById("cfg-provider").value,
        AI_API_KEY: document.getElementById("cfg-apikey").value,
        AI_BASE_URL: document.getElementById("cfg-baseurl").value,
        AI_MODEL: document.getElementById("cfg-model").value,
    };
    const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (data.ok) {
        showToast("AI configuration saved to .env!", "safe");
    } else {
        showToast(data.error || "Permission denied.", "danger");
    }
}
"""

with open(os.path.join(base_dir, "static", "app.js"), "w", encoding="utf-8") as f:
    f.write(app_js)

# 10. Kiểm tra biên dịch toàn bộ file .py
py_targets = [
    os.path.join(base_dir, "app.py"),
    os.path.join(base_dir, "expensetrack", "__init__.py"),
    os.path.join(base_dir, "expensetrack", "storage.py"),
    os.path.join(base_dir, "expensetrack", "vision.py"),
    os.path.join(base_dir, "expensetrack", "assistant.py"),
    os.path.join(base_dir, "scripts", "launch_expensetrack.py"),
]
for target in py_targets:
    py_compile.compile(target, doraise=True)

print("Build & compile completed successfully:", os.path.abspath(base_dir))