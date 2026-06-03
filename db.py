import sqlite3
import os
from datetime import date, datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library.db")

VALID_CATEGORIES = {"文学", "历史", "科学", "社科", "艺术", "其他"}


def validate_category(category):
    if category not in VALID_CATEGORIES:
        return False, f"类型必须是以下之一：{', '.join(sorted(VALID_CATEGORIES))}"
    return True, None


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            isbn TEXT DEFAULT '',
            category TEXT NOT NULL DEFAULT '其他',
            total_copies INTEGER NOT NULL DEFAULT 1,
            available_copies INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS borrow_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id INTEGER NOT NULL,
            reader_name TEXT NOT NULL,
            reader_phone TEXT NOT NULL,
            borrow_date TEXT NOT NULL,
            expected_return_date TEXT NOT NULL,
            actual_return_date TEXT,
            returned INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (book_id) REFERENCES books(id)
        );
    """)
    conn.commit()
    conn.close()


def add_book(title, author, isbn, category, total_copies):
    ok, err = validate_category(category)
    if not ok:
        return {"error": err}
    if total_copies < 1:
        return {"error": "总复本数必须大于0"}
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO books (title, author, isbn, category, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?)",
        (title, author, isbn, category, total_copies, total_copies),
    )
    book_id = cur.lastrowid
    conn.commit()
    book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    conn.close()
    return dict(book)


def list_books():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM books ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_book(book_id, title, author, isbn, category, total_copies):
    ok, err = validate_category(category)
    if not ok:
        return {"error": err}
    if total_copies < 1:
        return {"error": "总复本数必须大于0"}
    conn = get_conn()
    book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        conn.close()
        return None
    diff = total_copies - book["total_copies"]
    available_copies = book["available_copies"] + diff
    if available_copies < 0:
        available_copies = 0
    conn.execute(
        "UPDATE books SET title=?, author=?, isbn=?, category=?, total_copies=?, available_copies=? WHERE id=?",
        (title, author, isbn, category, total_copies, available_copies, book_id),
    )
    conn.commit()
    book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    conn.close()
    return dict(book)


def delete_book(book_id):
    conn = get_conn()
    borrowing = conn.execute(
        "SELECT COUNT(*) AS cnt FROM borrow_records WHERE book_id=? AND returned=0",
        (book_id,),
    ).fetchone()
    if borrowing["cnt"] > 0:
        conn.close()
        return False
    conn.execute("DELETE FROM borrow_records WHERE book_id=?", (book_id,))
    conn.execute("DELETE FROM books WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    return True


def borrow_book(book_id, reader_name, reader_phone, borrow_date, expected_return_date):
    conn = get_conn()
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if not book:
            conn.execute("ROLLBACK")
            conn.close()
            return {"error": "图书不存在"}
        if book["available_copies"] <= 0:
            conn.execute("ROLLBACK")
            conn.close()
            return {"error": "该图书无可借复本"}

        cur = conn.execute(
            "INSERT INTO borrow_records (book_id, reader_name, reader_phone, borrow_date, expected_return_date) VALUES (?, ?, ?, ?, ?)",
            (book_id, reader_name, reader_phone, borrow_date, expected_return_date),
        )
        conn.execute(
            "UPDATE books SET available_copies = available_copies - 1 WHERE id = ?",
            (book_id,),
        )
        conn.execute("COMMIT")
        record = conn.execute("SELECT * FROM borrow_records WHERE id = ?", (cur.lastrowid,)).fetchone()
        conn.close()
        return dict(record)
    except Exception as e:
        conn.execute("ROLLBACK")
        conn.close()
        return {"error": f"借阅失败：{str(e)}"}


def return_book(record_id):
    conn = get_conn()
    record = conn.execute("SELECT * FROM borrow_records WHERE id = ?", (record_id,)).fetchone()
    if not record:
        conn.close()
        return {"error": "记录不存在"}
    if record["returned"]:
        conn.close()
        return {"error": "该记录已归还，不能重复归还"}
    today = _today()
    conn.execute(
        "UPDATE borrow_records SET returned=1, actual_return_date=? WHERE id=?",
        (today, record_id),
    )
    conn.execute(
        "UPDATE books SET available_copies = available_copies + 1 WHERE id = ?",
        (record["book_id"],),
    )
    conn.commit()
    record = conn.execute("SELECT * FROM borrow_records WHERE id = ?", (record_id,)).fetchone()
    conn.close()
    return dict(record)


def list_overdue():
    today = date.today()
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT br.*, b.title, b.author
        FROM borrow_records br
        JOIN books b ON br.book_id = b.id
        WHERE br.returned = 0
        """,
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        expected = datetime.strptime(r["expected_return_date"], "%Y-%m-%d").date()
        if expected < today:
            d = dict(r)
            d["overdue_days"] = (today - expected).days
            result.append(d)
    result.sort(key=lambda x: x["overdue_days"], reverse=True)
    return result


def book_borrow_history(book_id):
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT br.*, b.title, b.author
        FROM borrow_records br
        JOIN books b ON br.book_id = b.id
        WHERE br.book_id = ?
        ORDER BY br.borrow_date DESC
        """,
        (book_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def top5_this_month():
    conn = get_conn()
    year, month = _today().split("-")[:2]
    month_prefix = f"{year}-{month}"
    rows = conn.execute(
        """
        SELECT b.id AS book_id, b.title, b.author, b.category, COUNT(*) AS borrow_count
        FROM borrow_records br
        JOIN books b ON br.book_id = b.id
        WHERE br.borrow_date LIKE ?
        GROUP BY br.book_id
        ORDER BY borrow_count DESC
        LIMIT 5
        """,
        (month_prefix + "%",),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_all_records():
    today = date.today()
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT br.*, b.title, b.author
        FROM borrow_records br
        JOIN books b ON br.book_id = b.id
        ORDER BY br.borrow_date DESC
        """,
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        if not d["returned"]:
            expected = datetime.strptime(d["expected_return_date"], "%Y-%m-%d").date()
            if expected < today:
                d["overdue_days"] = (today - expected).days
            else:
                d["overdue_days"] = 0
        else:
            d["overdue_days"] = 0
        result.append(d)
    return result


def _today():
    return date.today().isoformat()
