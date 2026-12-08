"""A database made before the eight new roles is widened in place: same users, same passwords, and the new roles can be added."""
import sqlite3

import auth
import db
from auth import LoginThrottle

OLD_USERS = """CREATE TABLE users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('salesperson', 'sales_manager', 'procurement_officer', 'finance_head')),
    password_hash TEXT NOT NULL
);"""


def test_an_old_users_table_is_widened_and_keeps_its_rows(tmp_path):
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.executescript(OLD_USERS)
    raw.execute("INSERT INTO users (username, full_name, role, password_hash) VALUES ('sales', 'Asha Rao', 'salesperson', ?)",
                (auth.hash_password("old-password-1"),))
    raw.commit()
    try:
        raw.execute("INSERT INTO users (username, full_name, role, password_hash) VALUES ('d', 'D', 'director', 'x')")
        raise AssertionError("the old table should refuse a director")
    except sqlite3.IntegrityError:
        pass
    raw.close()

    con = db.init_db(path)  # what the website does on start
    try:
        assert "'director'" in con.execute("SELECT sql FROM sqlite_master WHERE name = 'users'").fetchone()[0]
        assert auth.authenticate(con, "sales", "old-password-1", LoginThrottle()).user_id == 1
        auth.create_user(con, "director", "Vikram Desai", "director", "a-long-password")
        assert auth.get_user(con, "director").role == "director"
        db.init_db(path).close()  # a second start changes nothing
        assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
    finally:
        con.close()
