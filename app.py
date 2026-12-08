import os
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
