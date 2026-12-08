"""SQLite storage for DealBridge: schema, connection helper and seed-data loader."""
import sqlite3
from pathlib import Path

import pandas as pd

DEFAULT_DB = "dealbridge.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id           INTEGER PRIMARY KEY,
    name                  TEXT NOT NULL UNIQUE,
    sector                TEXT,
    size                  TEXT CHECK (size IN ('micro', 'small', 'medium')),
    city                  TEXT,
    years_in_business     INTEGER,
    annual_turnover_lakh  REAL,
    gst_filing_regularity REAL CHECK (gst_filing_regularity BETWEEN 0 AND 1),
    late_payments_12m     INTEGER,
    legal_cases           INTEGER,
    avg_delay_days        REAL,
    risk_level            TEXT NOT NULL CHECK (risk_level IN ('low', 'medium', 'high'))
);

CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    unit_cost  REAL NOT NULL CHECK (unit_cost > 0),
    list_price REAL NOT NULL CHECK (list_price > 0)
);

CREATE TABLE IF NOT EXISTS deals (
    deal_id          INTEGER PRIMARY KEY,
    customer_id      INTEGER NOT NULL REFERENCES customers (customer_id),
    product_id       INTEGER NOT NULL REFERENCES products (product_id),
    created          TEXT NOT NULL,
    qty              INTEGER NOT NULL CHECK (qty > 0),
    list_price       REAL NOT NULL,
    unit_cost        REAL NOT NULL,
    discount_percent REAL NOT NULL,
    advance_percent  REAL NOT NULL,
    payment_days     INTEGER NOT NULL,
    freebies_cost    REAL NOT NULL DEFAULT 0,
    margin_percent   REAL,
    status           TEXT NOT NULL CHECK (status IN ('open', 'negotiating', 'won', 'lost')),
    days_late        REAL
);

CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    deal_id    INTEGER NOT NULL REFERENCES deals (deal_id),
    round      INTEGER NOT NULL DEFAULT 1,
    sender     TEXT NOT NULL CHECK (sender IN
               ('seller_ai', 'buyer_ai', 'salesperson', 'procurement_officer', 'manager', 'system')),
    mode       TEXT,
    offer_json TEXT,
    text       TEXT,
    created    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reminders (
    reminder_id INTEGER PRIMARY KEY AUTOINCREMENT,
    deal_id     INTEGER NOT NULL REFERENCES deals (deal_id),
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    due_at      TEXT NOT NULL,
    done        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN (ROLE_LIST)),
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS negotiations (
    deal_id       INTEGER PRIMARY KEY REFERENCES deals (deal_id),
    scenario_json TEXT NOT NULL,
    state_json    TEXT NOT NULL,
    version       INTEGER NOT NULL DEFAULT 0,
    busy_until    REAL NOT NULL DEFAULT 0,
    created_by    TEXT,
    updated       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telegram_links (
    chat_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (user_id),
    linked  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS link_codes (
    code    TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (user_id),
    expires REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reminder_pushes (
    reminder_id INTEGER NOT NULL REFERENCES reminders (reminder_id),
    chat_id     INTEGER NOT NULL,
    PRIMARY KEY (reminder_id, chat_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    log_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event   TEXT NOT NULL,
    actor   TEXT NOT NULL DEFAULT '',
    deal_id INTEGER,
    detail  TEXT
);

-- the classmate survey (survey.py): answers only, no names or contact details
CREATE TABLE IF NOT EXISTS survey_responses (
    response_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    who         TEXT NOT NULL DEFAULT '',
    answers     TEXT NOT NULL,
    most_human  TEXT NOT NULL DEFAULT '',
    comment     TEXT NOT NULL DEFAULT ''
);

-- purchase requisitions (requisitions.py): a department's need, approved before the buyer may ask a vendor
CREATE TABLE IF NOT EXISTS requisitions (
    requisition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    created        TEXT NOT NULL,
    requested_by   TEXT NOT NULL,
    department     TEXT NOT NULL,
    customer_id    INTEGER NOT NULL REFERENCES customers(customer_id),
    product_id     INTEGER NOT NULL REFERENCES products(product_id),
    qty            INTEGER NOT NULL,
    budget         REAL NOT NULL,
    need_by        TEXT NOT NULL DEFAULT '',
    justification  TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'waiting',  -- waiting, approved, rejected or ordered
    approvals      TEXT NOT NULL DEFAULT '[]',
    deal_id        INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_reminders_deal_kind ON reminders (deal_id, kind);
CREATE INDEX IF NOT EXISTS idx_deals_customer ON deals (customer_id);
CREATE INDEX IF NOT EXISTS idx_messages_deal ON messages (deal_id);
"""
# the twelve roles of auth.ROLES (selling company, then buying company); a database made with the first four is widened by _migrate
ROLES_SQL = ", ".join(f"'{r}'" for r in ("salesperson", "sales_manager", "credit_controller", "legal_manager", "director", "accounts_receivable",
                                         "requester", "procurement_officer", "purchase_manager", "finance_head", "stores", "accounts_payable"))
SCHEMA = SCHEMA.replace("ROLE_LIST", ROLES_SQL)


def _migrate(con: sqlite3.Connection) -> None:
    """Widen the role check of a users table made before the eight new roles. SQLite cannot change a CHECK in place, so the table is
    rebuilt with the same rows (same ids, names and password hashes)."""
    row = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'").fetchone()
    if row is None or "'director'" in row[0]:
        return
    con.commit()
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.executescript(f"""
            BEGIN;
            CREATE TABLE users_widened (
                user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT NOT NULL UNIQUE,
                full_name     TEXT NOT NULL,
                role          TEXT NOT NULL CHECK (role IN ({ROLES_SQL})),
                password_hash TEXT NOT NULL
            );
            INSERT INTO users_widened (user_id, username, full_name, role, password_hash)
                SELECT user_id, username, full_name, role, password_hash FROM users;
            DROP TABLE users;
            ALTER TABLE users_widened RENAME TO users;
            COMMIT;
        """)
    finally:
        con.execute("PRAGMA foreign_keys = ON")

SEED_TABLES = ("customers", "products", "deals")  # load order matters: deals refer to the others


def connect(path: str = DEFAULT_DB) -> sqlite3.Connection:
    """Open the database. WAL mode lets several browsers read while one writes."""
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        con.execute("PRAGMA journal_mode = WAL")
    return con


def init_db(path: str = DEFAULT_DB) -> sqlite3.Connection:
    """Open the database and create any missing tables."""
    con = connect(path)
    con.executescript(SCHEMA)
    _migrate(con)
    con.commit()
    return con


def load_seed(con: sqlite3.Connection, data_dir: str = "data") -> dict:
    """Load customers.csv, products.csv and deals.csv. Skips tables that already have rows."""
    counts = {}
    for table in SEED_TABLES:
        existing = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if existing == 0:
            df = pd.read_csv(Path(data_dir) / f"{table}.csv")
            df.to_sql(table, con, if_exists="append", index=False)
        counts[table] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    con.commit()
    return counts


if __name__ == "__main__":
    connection = init_db()
    print("Loaded:", load_seed(connection))
