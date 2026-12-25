import os
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path
from flask import Flask, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")

DB_PATH = Path(os.environ.get("DATABASE_PATH", Path(__file__).with_name("expenses.db")))
FAMILY_PASSCODE = os.environ.get("FAMILY_PASSCODE", "")
CATEGORIES = ["Groceries", "Fruits", "Shopping", "Bills", "Other"]


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                expense_date TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount >= 0),
                note TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if FAMILY_PASSCODE and not session.get("authenticated"):
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if not FAMILY_PASSCODE:
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        entered = request.form.get("passcode", "")
        if entered == FAMILY_PASSCODE:
            session["authenticated"] = True
            return redirect(url_for("index"))
        error = "Incorrect passcode."
    return render_template("login.html", error=error)


@app.route("/", methods=["GET"])
@login_required
def index():
    selected_month = request.args.get("month") or date.today().strftime("%Y-%m")

    with get_connection() as conn:
        category_rows = conn.execute(
            """
            SELECT category, COALESCE(SUM(amount), 0) AS total
            FROM expenses
            WHERE strftime('%Y-%m', expense_date) = ?
            GROUP BY category
            ORDER BY total DESC
            """,
            (selected_month,),
        ).fetchall()

        entries = conn.execute(
            """
            SELECT id, expense_date, category, amount, note
            FROM expenses
            WHERE strftime('%Y-%m', expense_date) = ?
            ORDER BY expense_date DESC, id DESC
            """,
            (selected_month,),
        ).fetchall()

        months_rows = conn.execute(
            """
            SELECT DISTINCT strftime('%Y-%m', expense_date) AS month_str
            FROM expenses
            ORDER BY month_str DESC
            """
        ).fetchall()

    month_total = sum(row["total"] for row in category_rows)
    available_months = {row["month_str"] for row in months_rows if row["month_str"]}
    available_months.add(selected_month)
    sorted_months = sorted(available_months, reverse=True)

    return render_template(
        "index.html",
        categories=CATEGORIES,
        selected_month=selected_month,
        months=sorted_months,
        month_total=month_total,
        category_rows=category_rows,
        entries=entries,
        today=date.today().isoformat(),
    )


@app.route("/add", methods=["POST"])
@login_required
def add_expense():
    expense_date = request.form.get("expense_date", "").strip()
    category = request.form.get("category", "").strip()
    amount_raw = request.form.get("amount", "").strip()
    note = request.form.get("note", "").strip()

    month_prefix = expense_date[:7] if len(expense_date) >= 7 else date.today().strftime("%Y-%m")

    try:
        amount = float(amount_raw)
    except ValueError:
        return redirect(url_for("index", month=month_prefix))

    if not expense_date or category not in CATEGORIES or amount < 0:
        return redirect(url_for("index", month=month_prefix))

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO expenses (expense_date, category, amount, note)
            VALUES (?, ?, ?, ?)
            """,
            (expense_date, category, amount, note),
        )

    return redirect(url_for("index", month=month_prefix))


@app.route("/delete/<int:expense_id>", methods=["POST"])
@login_required
def delete_expense(expense_id):
    selected_month = request.form.get("month", date.today().strftime("%Y-%m"))
    with get_connection() as conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    return redirect(url_for("index", month=selected_month))


# Initialize tables when imported by Gunicorn or run directly
init_db()

if __name__ == "__main__":
    app.run(debug=True)