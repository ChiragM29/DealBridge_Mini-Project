"""Role-based login (A7).

Twelve roles in two companies, each tied to one side of the table, each allowed only its own pages and steps:
  selling company: salesperson, sales_manager, credit_controller, legal_manager, director, accounts_receivable
  buying company:  requester, procurement_officer, purchase_manager, finance_head, stores, accounts_payable
The salesperson and the procurement officer negotiate (or let their AI do it); the managers decide on borderline deals; the
others sign off by authority or do their step after the deal (authority.py).
Passwords are stored as salted PBKDF2 hashes (never in plain text), and repeated wrong passwords lock the
account for a short time.

Each company runs its own staff list on the Admin page: an administrator (at first the Director and the Finance Head) adds people
with a temporary password that they must change at their first login, changes their role inside the same company, sets a new
temporary password when one is forgotten, and switches off an account when someone leaves (the account stays, so the history keeps
their name, but it can no longer log in). A company always keeps at least one active administrator.

Besides the people, each company has one company login: one username and password for the whole company, which works in any of
its six roles and switches between them on the top bar. There are five selling companies (seller is Sahyadri Systems, the main one;
hoysala, konkan, malabar, chalukya) and five buying companies, each a customer of the sellers (buyer is Deccan Tech, the main one;
bharat, ganga, mysore, vijaya). Every company sees only its own deals, tasks and people. The five buyers share one set of buying
rules, sign-off amounts and vendors, and the five sellers one set of selling rules, sign-off amounts, products and customers; the
main company's administrator on each side keeps them. A seller's letterhead is its own.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass

import company
import db

ROLES = ("salesperson", "sales_manager", "credit_controller", "legal_manager", "director", "accounts_receivable",
         "requester", "procurement_officer", "purchase_manager", "finance_head", "stores", "accounts_payable")
ROLE_LABEL = {
    "salesperson": "Salesperson",
    "sales_manager": "Sales Manager",
    "credit_controller": "Credit Controller",
    "legal_manager": "Legal Manager",
    "director": "Director",
    "accounts_receivable": "Accounts Receivable",
    "requester": "Requester",
    "procurement_officer": "Procurement Officer",
    "purchase_manager": "Purchase Manager",
    "finance_head": "Finance Head",
    "stores": "Stores",
    "accounts_payable": "Accounts Payable",
}
ROLE_SIDE = {"salesperson": "seller", "sales_manager": "seller", "credit_controller": "seller", "legal_manager": "seller",
             "director": "seller", "accounts_receivable": "seller", "requester": "buyer", "procurement_officer": "buyer",
             "purchase_manager": "buyer", "finance_head": "buyer", "stores": "buyer", "accounts_payable": "buyer"}
SELLER_STAFF = tuple(r for r in ROLES if ROLE_SIDE[r] == "seller")
BUYER_STAFF = tuple(r for r in ROLES if ROLE_SIDE[r] == "buyer")
ROLE_PAGES = {  # the pages of the old Streamlit app (app.py); the new website's menus are in web/src/lib.js
    "salesperson": ("Seller desk", "Morning digest", "Contract check", "Negotiation room"),
    "sales_manager": ("Approvals", "Dashboard", "Audit log", "Morning digest", "Contract check", "Negotiation room"),
    "procurement_officer": ("My purchases", "Quote reader", "Vendor comparison", "Morning digest", "Contract check", "Negotiation room"),
    "finance_head": ("Approvals", "Quote reader", "Vendor comparison", "Audit log", "Morning digest", "Contract check", "Negotiation room"),
    **{r: ("Morning digest", "Contract check") for r in ("credit_controller", "legal_manager", "director", "accounts_receivable",
                                                         "requester", "purchase_manager", "stores", "accounts_payable")},
}
MANAGER_FOR_SIDE = {"seller": "sales_manager", "buyer": "finance_head"}
ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 8
FIRST_ADMINS = ("director", "finance_head")  # each company's top person runs its set-up at first (same as db.FIRST_ADMINS)
USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,29}")
COMMON_PASSWORDS = {"password", "password1", "12345678", "123456789", "1234567890", "qwerty123", "dealbridge", "welcome1", "admin123"}

COMPANY_LOGINS = (  # one login per company that may switch between all of its roles; the role here is where it starts
    ("buyer", "Deccan Tech team", "procurement_officer"),
    ("bharat", "Bharat Systems team", "procurement_officer"),
    ("ganga", "Ganga Tech team", "procurement_officer"),
    ("mysore", "Mysore Distributors team", "procurement_officer"),
    ("vijaya", "Vijaya Infotech team", "procurement_officer"),
    ("seller", "Sahyadri Systems team", "salesperson"),
    ("hoysala", "Hoysala Computers team", "salesperson"),
    ("konkan", "Konkan Networks team", "salesperson"),
    ("malabar", "Malabar Digital team", "salesperson"),
    ("chalukya", "Chalukya Business Systems team", "salesperson"),
)
BUYER_COMPANIES = {  # each buying company login and the customer record (by name) that is its company
    "buyer": "Deccan Tech", "bharat": "Bharat Systems", "ganga": "Ganga Tech", "mysore": "Mysore Distributors", "vijaya": "Vijaya Infotech",
}
SELLER_COMPANIES = {  # each selling company login and its company, by short name; seller is the main one (no row in the sellers table)
    "seller": "Sahyadri Systems", "hoysala": "Hoysala Computers", "konkan": "Konkan Networks", "malabar": "Malabar Digital",
    "chalukya": "Chalukya Business Systems",
}

DEMO_USERS = (
    ("sales", "Asha Rao", "salesperson"),
    ("salesmgr", "Manoj Shetty", "sales_manager"),
    ("procure", "Priya Nair", "procurement_officer"),
    ("finance", "Rahul Gowda", "finance_head"),
    ("credit", "Nandini Hegde", "credit_controller"),
    ("legal", "Arjun Kamath", "legal_manager"),
    ("director", "Vikram Desai", "director"),
    ("receivables", "Sneha Kulkarni", "accounts_receivable"),
    ("requester", "Kiran Kumar", "requester"),
    ("purchasemgr", "Deepa Iyer", "purchase_manager"),
    ("stores", "Ravi Naik", "stores"),
    ("payables", "Lakshmi Prasad", "accounts_payable"),
)


class TooManyAttempts(Exception):
    """Raised while an account is locked after repeated wrong passwords."""


class AccountOff(Exception):
    """Raised when the right password is given for an account an administrator has switched off."""


@dataclass(frozen=True)
class User:
    user_id: int
    username: str
    full_name: str
    role: str
    is_admin: bool = False
    active: bool = True
    must_change: bool = False
    all_roles: bool = False  # a company login: may work in every role of its own company
    company_id: int | None = None  # buying side: its company's customer record (None: the main buying company)
    seller_id: int | None = None  # selling side: its company in the sellers table (None: the main selling company)

    @property
    def roles(self) -> tuple:
        """The roles this login may work in: all six of its company's for a company login, otherwise only its own."""
        return (SELLER_STAFF if self.side == "seller" else BUYER_STAFF) if self.all_roles else (self.role,)

    @property
    def side(self) -> str:
        return ROLE_SIDE[self.role]

    @property
    def label(self) -> str:
        return ROLE_LABEL[self.role]

    @property
    def pages(self) -> tuple:
        return ROLE_PAGES[self.role]


# ------------------------------------------------------------------ passwords

def hash_password(password: str, salt: bytes | None = None, iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf8"), bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


_DUMMY_HASH = hash_password("not-a-real-password")


# ------------------------------------------------------------------- lock-out

class LoginThrottle:
    """Locks a username for `lock_seconds` after `max_attempts` wrong passwords within `window_seconds`."""

    def __init__(self, max_attempts: int = 5, window_seconds: float = 300, lock_seconds: float = 60, clock=time.time):
        self.max_attempts, self.window, self.lock, self.clock = max_attempts, window_seconds, lock_seconds, clock
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def check(self, username: str) -> None:
        until = self._locked_until.get(username.lower(), 0)
        if self.clock() < until:
            raise TooManyAttempts(f"Too many wrong passwords. Try again in {int(until - self.clock()) + 1} seconds.")

    def failed(self, username: str) -> None:
        key, now = username.lower(), self.clock()
        recent = [t for t in self._failures.get(key, []) if now - t < self.window] + [now]
        self._failures[key] = recent
        if len(recent) >= self.max_attempts:
            self._locked_until[key] = now + self.lock
            self._failures[key] = []

    def succeeded(self, username: str) -> None:
        self._failures.pop(username.lower(), None)


THROTTLE = LoginThrottle()


# ---------------------------------------------------------------------- users

def user_from_row(row) -> User:
    keys = row.keys()
    return User(row["user_id"], row["username"], row["full_name"], row["role"],
                bool(row["is_admin"]) if "is_admin" in keys else False, bool(row["active"]) if "active" in keys else True,
                bool(row["must_change"]) if "must_change" in keys else False, bool(row["all_roles"]) if "all_roles" in keys else False,
                row["company_id"] if "company_id" in keys else None, row["seller_id"] if "seller_id" in keys else None)


def main_buyer(con: sqlite3.Connection) -> int | None:
    """The main buying company (the customer record its administrator chose on the Admin page), or None when none was chosen."""
    try:
        row = con.execute("SELECT value FROM settings WHERE key = 'buyer_company'").fetchone()
    except sqlite3.OperationalError:
        return None
    return int(json.loads(row[0])["customer_id"]) if row else None


def company_of(con: sqlite3.Connection, u: "User") -> int | None:
    """The buying company a person works for (None for the seller's people, and while no buying company is set up at all)."""
    if u.side != "buyer":
        return None
    return u.company_id if u.company_id is not None else main_buyer(con)


def employer(con: sqlite3.Connection, u: "User") -> tuple:
    """The company a person works for, as (side, id): two people are colleagues exactly when this is the same."""
    return ("buyer", company_of(con, u)) if u.side == "buyer" else ("seller", u.seller_id)


def create_user(con: sqlite3.Connection, username: str, full_name: str, role: str, password: str, is_admin: bool = False,
                must_change: bool = False, all_roles: bool = False, company_id: int | None = None, seller_id: int | None = None) -> int:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    username = username.strip()
    if not username:
        raise ValueError("username cannot be empty")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    cur = con.execute("INSERT INTO users (username, full_name, role, password_hash, is_admin, must_change, all_roles, company_id, seller_id) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (username, full_name, role, hash_password(password), int(is_admin), int(must_change), int(all_roles), company_id,
                       seller_id))
    con.commit()
    return cur.lastrowid


def authenticate(con: sqlite3.Connection, username: str, password: str, throttle: LoginThrottle = THROTTLE) -> User | None:
    """The User if the username and password match, otherwise None. Raises TooManyAttempts while locked."""
    throttle.check(username)
    row = con.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username.strip(),)).fetchone()
    stored = row["password_hash"] if row else _DUMMY_HASH  # same work either way, so timing does not reveal valid names
    ok = verify_password(password, stored)
    if not ok and password != password.strip():  # a phone keyboard often adds a space after a word
        ok = verify_password(password.strip(), stored)
    ok = ok and row is not None
    if not ok:
        throttle.failed(username)
        return None
    throttle.succeeded(username)
    user = user_from_row(row)
    if not user.active:  # said only after the right password, so it does not tell a stranger which names exist
        raise AccountOff("This account is switched off. Ask your company's administrator.")
    return user


def get_user(con: sqlite3.Connection, username: str) -> User | None:
    row = con.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
    return user_from_row(row) if row else None


def can_open(role: str, page: str) -> bool:
    return page in ROLE_PAGES.get(role, ())


def add_missing_demo_users(con: sqlite3.Connection, out_path: str = "demo_users.txt") -> list[str]:
    """Create the demo users a database made before the new roles does not have yet (random passwords, appended to out_path)."""
    have = {r[0].lower() for r in con.execute("SELECT username FROM users")}
    if not have:
        return []  # an empty database is seeded by seed_demo_users
    lines, added = [], []
    for username, full_name, role in DEMO_USERS:
        if username.lower() not in have:
            password = secrets.token_urlsafe(9)
            create_user(con, username, full_name, role, password, is_admin=role in FIRST_ADMINS)
            lines.append(f"{username:10} {password:14} {ROLE_LABEL[role]}")
            added.append(username)
    if lines:
        if not os.path.exists(out_path):
            lines = ["DealBridge demo logins (this file is git-ignored; delete it when you no longer need it)", ""] + lines
        with open(out_path, "a", encoding="utf8") as f:
            f.write("\n".join(lines) + "\n")
    return added


def seed_demo_users(con: sqlite3.Connection, out_path: str = "demo_users.txt") -> list[str]:
    """Create the demo users with random passwords, once. The passwords go to out_path (git ignores it)."""
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return []
    lines = ["DealBridge demo logins (this file is git-ignored; delete it when you no longer need it)", ""]
    for username, full_name, role in DEMO_USERS:
        password = secrets.token_urlsafe(9)
        create_user(con, username, full_name, role, password, is_admin=role in FIRST_ADMINS)
        lines.append(f"{username:10} {password:14} {ROLE_LABEL[role]}")
    with open(out_path, "w", encoding="utf8") as f:
        f.write("\n".join(lines) + "\n")
    return [u for u, _, _ in DEMO_USERS]


def login_note(username: str) -> str:
    """What a company login is, for the list of starting accounts."""
    if username in BUYER_COMPANIES:
        return f"Company login, {BUYER_COMPANIES[username]} (every buyer role)"
    return f"Company login, {SELLER_COMPANIES[username]} (every seller role)"


def add_company_logins(con: sqlite3.Connection, out_path: str = "demo_users.txt") -> list[str]:
    """Create the company logins (five buying companies, five selling) once, with random passwords appended to out_path. They are
    administrators too, so one login can run its whole company. A buying company whose customer record is not in the list is left out,
    and so is a username already taken by a person. A buying company login made before it had a company is given its own."""
    db.load_sellers(con, company.OTHER_SELLERS)
    con.execute("UPDATE users SET full_name = 'Sahyadri Systems team' WHERE username = 'seller' AND all_roles = 1 AND full_name = 'Selling team'")
    con.commit()
    sellers = {r[1]: r[0] for r in con.execute("SELECT seller_id, short FROM sellers")}
    have = {r[0].lower() for r in con.execute("SELECT username FROM users")}
    lines, added = [], []
    for username, full_name, role in COMPANY_LOGINS:
        company_id = None
        if username in BUYER_COMPANIES:
            row = con.execute("SELECT customer_id FROM customers WHERE name = ?", (BUYER_COMPANIES[username],)).fetchone()
            if row is None:
                continue
            company_id = row[0]
        seller_id = None
        if username in SELLER_COMPANIES and username != "seller" and username not in have:
            seller_id = sellers.get(SELLER_COMPANIES[username])
            if seller_id is None:
                continue  # never a login that would fall back to the main selling company
        if username in have:
            if company_id is not None:
                con.execute("UPDATE users SET company_id = ?, full_name = ? WHERE username = ? AND all_roles = 1 AND company_id IS NULL",
                            (company_id, full_name, username))
                con.commit()
            continue
        password = secrets.token_urlsafe(9)
        create_user(con, username, full_name, role, password, is_admin=True, all_roles=True, company_id=company_id, seller_id=seller_id)
        what = login_note(username)
        lines.append(f"{username:10} {password:14} {what}")
        added.append(username)
    if lines:
        if not os.path.exists(out_path):
            lines = ["DealBridge demo logins (this file is git-ignored; delete it when you no longer need it)", ""] + lines
        with open(out_path, "a", encoding="utf8") as f:
            f.write("\n".join(lines) + "\n")
    return added


# ------------------------------------------------------------------- a company's staff (the Admin page)

def check_new_password(username: str, password: str) -> None:
    """ValueError with a plain reason when a new password is too weak."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > 128:
        raise ValueError("The password is too long (at most 128 characters).")
    if password.strip().lower() == username.strip().lower() or password.lower() in COMMON_PASSWORDS:
        raise ValueError("That password is too easy to guess. Choose another one.")


def _people(con: sqlite3.Connection, side: str, company_id: int | None = None) -> list["User"]:
    """Everyone in one company: the given buying company (its customer record) or selling company (its sellers row; None: the main one)."""
    return [u for u in (user_from_row(r) for r in con.execute("SELECT * FROM users").fetchall()) if employer(con, u) == (side, company_id)]


def staff(con: sqlite3.Connection, side: str, company_id: int | None = None) -> list[dict]:
    """Everyone in one company (see _people), in the order of the company's roles."""
    order = {r: i for i, r in enumerate(ROLES)}
    out = [{"username": u.username, "name": u.full_name, "role": u.role, "label": ROLE_LABEL[u.role], "is_admin": u.is_admin,
            "active": u.active, "must_change": u.must_change, "all_roles": u.all_roles}
           for u in _people(con, side, company_id)]
    return sorted(out, key=lambda x: (not x["active"], order[x["role"]], x["name"].lower()))


def _same_company(con, by: User, username: str) -> User:
    target = get_user(con, username)
    if target is None or employer(con, target) != employer(con, by):
        raise KeyError(f"There is no {username} in your company.")
    return target


def _admins_left(con, by: User, without: str) -> int:
    return sum(1 for u in _people(con, *employer(con, by)) if u.is_admin and u.active and u.username.lower() != without.lower())


def add_staff(con: sqlite3.Connection, by: User, username: str, full_name: str, role: str, password: str, is_admin: bool = False) -> User:
    """A new person in the administrator's own company, with a temporary password they must change at their first login."""
    username, full_name = username.strip(), " ".join(full_name.split())
    if not USERNAME.fullmatch(username):
        raise ValueError("The username needs 3 to 30 letters, digits, dots, dashes or underscores, starting with a letter or digit.")
    if not 2 <= len(full_name) <= 60 or any(ch in full_name for ch in "<>"):
        raise ValueError("Write the person's full name (2 to 60 characters).")
    if role not in ROLES or ROLE_SIDE[role] != by.side:
        raise ValueError("Choose one of your own company's roles.")
    if get_user(con, username) is not None:
        raise ValueError(f"The username {username} is taken. Choose another one.")
    check_new_password(username, password)
    create_user(con, username, full_name, role, password, is_admin=is_admin, must_change=True, company_id=company_of(con, by),
                seller_id=by.seller_id)
    return get_user(con, username)


def update_staff(con: sqlite3.Connection, by: User, username: str, full_name: str | None = None, role: str | None = None,
                 is_admin: bool | None = None, active: bool | None = None) -> User:
    """Change a person's name, role (inside the company), administrator right or whether the account may log in."""
    target = _same_company(con, by, username)
    me = target.username.lower() == by.username.lower()
    changes = {}
    if full_name is not None:
        name = " ".join(full_name.split())
        if not 2 <= len(name) <= 60 or any(ch in name for ch in "<>"):
            raise ValueError("Write the person's full name (2 to 60 characters).")
        changes["full_name"] = name
    if role is not None and role != target.role:
        if role not in ROLES or ROLE_SIDE[role] != by.side:
            raise ValueError("Choose one of your own company's roles.")
        if me:
            raise ValueError("You cannot change your own role. Ask another administrator.")
        changes["role"] = role
    if is_admin is not None and bool(is_admin) != target.is_admin:
        if me:
            raise ValueError("You cannot change your own administrator right. Ask another administrator.")
        if not is_admin and _admins_left(con, by, target.username) == 0:
            raise ValueError("Your company must keep at least one active administrator.")
        changes["is_admin"] = int(bool(is_admin))
    if active is not None and bool(active) != target.active:
        if me:
            raise ValueError("You cannot switch off your own account.")
        if not active and target.is_admin and _admins_left(con, by, target.username) == 0:
            raise ValueError("Your company must keep at least one active administrator.")
        changes["active"] = int(bool(active))
    if changes:
        con.execute(f"UPDATE users SET {', '.join(f'{k} = ?' for k in changes)} WHERE user_id = ?", [*changes.values(), target.user_id])
        con.commit()
    return get_user(con, target.username)


def reset_password(con: sqlite3.Connection, by: User, username: str, password: str) -> None:
    """A new temporary password for someone who forgot theirs; they choose their own at their next login."""
    target = _same_company(con, by, username)
    check_new_password(target.username, password)
    con.execute("UPDATE users SET password_hash = ?, must_change = 1 WHERE user_id = ?", (hash_password(password), target.user_id))
    con.commit()


def change_password(con: sqlite3.Connection, username: str, current: str, new: str) -> User:
    """A person changes their own password; the current one must be right and the new one different."""
    row = con.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
    if row is None or not verify_password(current, row["password_hash"]):
        raise PermissionError("Your current password is not right.")
    if new == current:
        raise ValueError("Choose a password different from the current one.")
    check_new_password(row["username"], new)
    con.execute("UPDATE users SET password_hash = ?, must_change = 0 WHERE user_id = ?", (hash_password(new), row["user_id"]))
    con.commit()
    return get_user(con, row["username"])
