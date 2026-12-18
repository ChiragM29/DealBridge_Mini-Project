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
    list_price REAL NOT NULL CHECK (list_price > 0),
    hsn        TEXT NOT NULL DEFAULT ''  -- the GST invoice's HSN code, when the Admin page gave one
);

-- the buying company's vendor list (the Admin page; first filled from data/vendors.csv)
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id            INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL UNIQUE,
    city                 TEXT NOT NULL DEFAULT '',
    risk_level           TEXT NOT NULL CHECK (risk_level IN ('low', 'medium', 'high')),
    price_factor         REAL NOT NULL DEFAULT 1.0,
    cost_factor          REAL NOT NULL DEFAULT 1.0,
    delivery_fee_percent REAL NOT NULL DEFAULT 0,
    install_fee_percent  REAL NOT NULL DEFAULT 0,
    years_trading        INTEGER
);

-- the other selling companies (the main one's letterhead is in company.py and settings); first filled from company.OTHER_SELLERS
CREATE TABLE IF NOT EXISTS sellers (
    seller_id INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    short     TEXT NOT NULL,
    line      TEXT NOT NULL DEFAULT '',
    address   TEXT NOT NULL DEFAULT '',
    gstin     TEXT NOT NULL DEFAULT '',
    cin       TEXT NOT NULL DEFAULT '',
    phone     TEXT NOT NULL DEFAULT '',
    email     TEXT NOT NULL DEFAULT '',
    bank      TEXT NOT NULL DEFAULT ''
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
    days_late        REAL,
    seller_id        INTEGER  -- the selling company (NULL: the main one)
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
    password_hash TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 0,  -- runs the company's set-up on the Admin page
    active        INTEGER NOT NULL DEFAULT 1,  -- 0: switched off by an administrator, cannot log in
    must_change   INTEGER NOT NULL DEFAULT 0,  -- 1: a temporary password, to be changed at the next login
    all_roles     INTEGER NOT NULL DEFAULT 0,  -- 1: a company login, which may work in every role of its own company
    company_id    INTEGER,                     -- buying side: the customer record that is this person's company (NULL: the main one)
    seller_id     INTEGER                      -- selling side: the selling company this person works for (NULL: the main one)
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
    detail  TEXT,
    company_id INTEGER,  -- a buying company's own event (its people's steps), shown only to that company's buying staff
    seller_id  INTEGER   -- a selling company's own event (NULL: the main one's, or nobody's)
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

NEW_COLUMNS = (  # added to a database made before the Admin page (ALTER TABLE keeps every row)
    ("users", "is_admin", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "active", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "must_change", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "all_roles", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "company_id", "INTEGER"),
    ("audit_log", "company_id", "INTEGER"),
    ("users", "seller_id", "INTEGER"),
    ("deals", "seller_id", "INTEGER"),
    ("audit_log", "seller_id", "INTEGER"),
    ("products", "hsn", "TEXT NOT NULL DEFAULT ''"),
)
FIRST_ADMINS = ("director", "finance_head")  # each company's top person runs its set-up until they name others


def _add_columns(con: sqlite3.Connection) -> None:
    for table, column, declaration in NEW_COLUMNS:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
            if (table, column) == ("users", "is_admin"):
                con.execute(f"UPDATE users SET is_admin = 1 WHERE role IN ({', '.join('?' * len(FIRST_ADMINS))})", FIRST_ADMINS)


def load_vendors(con: sqlite3.Connection, data_dir: str = "data") -> int:
    """Fill the vendor list from data/vendors.csv once, the first time (an administrator may empty it later on purpose)."""
    if con.execute("SELECT 1 FROM settings WHERE key = 'vendors_loaded'").fetchone() is None:
        if con.execute("SELECT COUNT(*) FROM vendors").fetchone()[0] == 0:
            df = pd.read_csv(Path(data_dir) / "vendors.csv")
            df.to_sql("vendors", con, if_exists="append", index=False)
        con.execute("INSERT INTO settings (key, value) VALUES ('vendors_loaded', '1')")
        con.commit()
    return con.execute("SELECT COUNT(*) FROM vendors").fetchone()[0]


def load_sellers(con: sqlite3.Connection, rows) -> int:
    """Put the other selling companies (company.OTHER_SELLERS) in the database once; their own administrators may change them later."""
    if con.execute("SELECT COUNT(*) FROM sellers").fetchone()[0] == 0:
        for r in rows:
            con.execute(f"INSERT INTO sellers ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
        con.commit()
    return con.execute("SELECT COUNT(*) FROM sellers").fetchone()[0]


def load_hsn(con: sqlite3.Connection, codes: dict) -> None:
    """Write the built-in products' HSN codes (company.DEFAULT_HSN) into the product list once, so the Admin page shows and edits the
    codes the invoices print (an administrator may clear one later on purpose)."""
    if con.execute("SELECT 1 FROM settings WHERE key = 'hsn_loaded'").fetchone() is None:
        for name, code in codes.items():
            con.execute("UPDATE products SET hsn = ? WHERE name = ? AND hsn = ''", (code, name))
        con.execute("INSERT INTO settings (key, value) VALUES ('hsn_loaded', '1')")
        con.commit()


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
    _add_columns(con)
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
