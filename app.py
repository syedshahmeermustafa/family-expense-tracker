import os
import sqlite3
from datetime import date
from functools import wraps

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")

FAMILY_PASSCODE = os.environ.get("FAMILY_PASSCODE", "5487")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "expenses.db"))

CATEGORIES = [
    "Groceries",
    "Utilities",
    "Housing",
    "Transport",
    "Healthcare",
    "Dining",
    "Shopping",
    "Other",
]


def ensure_db_directory() -> None:
    parent_dir = os.path.dirname(DB_PATH)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    ensure_db_directory()
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                expense_date TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL,
                paid_by TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.commit()


# Initialize table on import so Gunicorn workers have the schema ready
init_db()


def login_required(view_func):
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if FAMILY_PASSCODE and not session.get("authenticated"):
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped_view


@app.route("/login", methods=["GET", "POST"])
def login():
    if not FAMILY_PASSCODE:
        return redirect(url_for("index"))

    if request.method == "POST":
        entered_passcode = request.form.get("passcode", "")
        if entered_passcode == FAMILY_PASSCODE:
            session["authenticated"] = True
            next_url = request.form.get("next") or url_for("index")
            if not next_url.startswith("/"):
                next_url = url_for("index")
            return redirect(next_url)
        flash("Incorrect passcode. Please try again.", "error")

    next_url = request.args.get("next", "")
    return render_template("login.html", next_url=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.pop("authenticated", None)
    return redirect(url_for("login"))


@app.route("/", methods=["GET", "POST"])
@login_required
def index():
    today_str = date.today().isoformat()
    selected_month = request.args.get("month") or today_str[:7]

    if request.method == "POST":
        expense_date = (request.form.get("expense_date") or today_str).strip()
        category = (request.form.get("category") or "Other").strip()
        description = (request.form.get("description") or "").strip()
        paid_by = (request.form.get("paid_by") or "").strip()
        raw_amount = (request.form.get("amount") or "").strip()

        try:
            amount = round(float(raw_amount), 2)
            if amount <= 0:
                raise ValueError("Amount must be positive.")
        except ValueError:
            flash("Enter a valid positive amount.", "error")
            month_param = expense_date[:7] if len(expense_date) >= 7 else selected_month
            return redirect(url_for("index", month=month_param))

        if category not in CATEGORIES:
            category = "Other"

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO expenses (expense_date, category, description, amount, paid_by)
                VALUES (?, ?, ?, ?, ?)
                """,
                (expense_date, category, description, amount, paid_by),
            )
            conn.commit()

        flash("Expense added.", "success")
        month_param = expense_date[:7] if len(expense_date) >= 7 else selected_month
        return redirect(url_for("index", month=month_param))

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, expense_date, category, description, amount, paid_by
            FROM expenses
            WHERE expense_date LIKE ?
            ORDER BY expense_date DESC, id DESC
            """,
            (f"{selected_month}-%",),
        ).fetchall()

        available_months_rows = conn.execute(
            """
            SELECT DISTINCT substr(expense_date, 1, 7) AS month_str
            FROM expenses
            WHERE length(expense_date) >= 7
            ORDER BY month_str DESC
            """
        ).fetchall()

    expenses = [dict(row) for row in rows]
    total_spent = round(sum(item["amount"] for item in expenses), 2)

    category_totals = {cat: 0.0 for cat in CATEGORIES}
    for item in expenses:
        cat = item["category"] if item["category"] in category_totals else "Other"
        category_totals[cat] = round(category_totals[cat] + item["amount"], 2)

    months = [r["month_str"] for r in available_months_rows if r["month_str"]]
    if selected_month not in months:
        months.insert(0, selected_month)

    return render_template(
        "index.html",
        expenses=expenses,
        categories=CATEGORIES,
        category_totals=category_totals,
        total_spent=total_spent,
        selected_month=selected_month,
        months=months,
        today_str=today_str,
        passcode_enabled=bool(FAMILY_PASSCODE),
    )


@app.route("/delete/<int:expense_id>", methods=["POST"])
@login_required
def delete_expense(expense_id: int):
    selected_month = request.form.get("month") or date.today().isoformat()[:7]
    with get_db() as conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
    flash("Expense removed.", "success")
    return redirect(url_for("index", month=selected_month))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)