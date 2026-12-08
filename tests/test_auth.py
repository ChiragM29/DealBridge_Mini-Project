import sqlite3

import pytest

import auth
import db
from auth import LoginThrottle, TooManyAttempts


@pytest.fixture
def con(tmp_path):
    connection = db.init_db(str(tmp_path / "t.db"))
    yield connection
    connection.close()


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


# ------------------------------------------------------------------- passwords

def test_password_check_accepts_the_right_one_only():
    stored = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", stored)
    assert not auth.verify_password("wrong horse", stored)
    assert not auth.verify_password("", stored)


def test_the_same_password_gives_different_hashes_and_never_appears_in_them():
    a, b = auth.hash_password("samepassword"), auth.hash_password("samepassword")
    assert a != b and "samepassword" not in a and a.startswith("pbkdf2_sha256$")


@pytest.mark.parametrize("junk", ["", "plain", "a$b$c", "md5$1$00$00", "pbkdf2_sha256$x$zz$zz", "pbkdf2_sha256$1$00$"])
def test_malformed_stored_hashes_never_validate(junk):
    assert auth.verify_password("anything", junk) is False


# -------------------------------------------------------------------- accounts

def test_create_and_log_in(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    user = auth.authenticate(con, "asha", "longenough1", LoginThrottle())
    assert (user.username, user.role, user.side, user.label) == ("asha", "salesperson", "seller", "Salesperson")


def test_username_is_not_case_sensitive_but_password_is(con):
    auth.create_user(con, "Asha", "Asha Rao", "salesperson", "longenough1")
    assert auth.authenticate(con, "ASHA", "longenough1", LoginThrottle()) is not None
    assert auth.authenticate(con, "asha", "LONGENOUGH1", LoginThrottle()) is None


def test_a_space_added_by_a_phone_keyboard_does_not_stop_the_login(con):
    """Found on the first phone test: a phone keyboard adds a space after a word. The password itself is still case sensitive."""
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    for typed in ("longenough1 ", " longenough1", "longenough1  "):
        assert auth.authenticate(con, "asha", typed, LoginThrottle()) is not None
    assert auth.authenticate(con, "asha", "longenough2 ", LoginThrottle()) is None
    assert auth.authenticate(con, "asha", "Longenough1 ", LoginThrottle()) is None


def test_wrong_password_and_unknown_user_both_fail(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    t = LoginThrottle()
    assert auth.authenticate(con, "asha", "nope-nope-nope", t) is None
    assert auth.authenticate(con, "ghost", "longenough1", t) is None


def test_stored_value_is_a_hash_not_the_password(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    stored = con.execute("SELECT password_hash FROM users").fetchone()[0]
    assert "longenough1" not in stored


@pytest.mark.parametrize("args, message", [
    (("a", "A", "wizard", "longenough1"), "role"),
    (("a", "A", "salesperson", "short"), "password"),
    (("  ", "A", "salesperson", "longenough1"), "username"),
])
def test_bad_accounts_are_refused(con, args, message):
    with pytest.raises(ValueError, match=message):
        auth.create_user(con, *args)


def test_usernames_must_be_unique(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    with pytest.raises(sqlite3.IntegrityError):
        auth.create_user(con, "asha", "Other", "finance_head", "longenough2")


# --------------------------------------------------------------------- lock-out

def test_repeated_wrong_passwords_lock_the_account_even_for_the_right_password(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    clock = Clock()
    t = LoginThrottle(max_attempts=3, window_seconds=100, lock_seconds=60, clock=clock)
    for _ in range(3):
        assert auth.authenticate(con, "asha", "wrong-wrong", t) is None
    with pytest.raises(TooManyAttempts):
        auth.authenticate(con, "asha", "longenough1", t)
    clock.now += 61
    assert auth.authenticate(con, "asha", "longenough1", t) is not None


def test_a_successful_login_resets_the_failure_count(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    t = LoginThrottle(max_attempts=3, clock=Clock())
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    assert auth.authenticate(con, "asha", "longenough1", t) is not None
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    assert auth.authenticate(con, "asha", "longenough1", t) is not None  # still not locked


def test_old_failures_expire(con):
    auth.create_user(con, "asha", "Asha Rao", "salesperson", "longenough1")
    clock = Clock()
    t = LoginThrottle(max_attempts=3, window_seconds=100, clock=clock)
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    clock.now += 200
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    assert auth.authenticate(con, "asha", "longenough1", t) is not None


def test_locking_one_user_does_not_lock_another(con):
    auth.create_user(con, "asha", "A", "salesperson", "longenough1")
    auth.create_user(con, "priya", "P", "procurement_officer", "longenough2")
    t = LoginThrottle(max_attempts=2, clock=Clock())
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    auth.authenticate(con, "asha", "bad-bad-bad", t)
    assert auth.authenticate(con, "priya", "longenough2", t) is not None


# ------------------------------------------------------------------ permissions

def test_every_role_has_exactly_its_own_pages():
    assert auth.ROLE_PAGES["salesperson"] == ("Seller desk", "Morning digest", "Contract check", "Negotiation room")
    assert auth.ROLE_PAGES["procurement_officer"] == ("My purchases", "Quote reader", "Vendor comparison", "Morning digest", "Contract check", "Negotiation room")
    assert auth.ROLE_PAGES["finance_head"] == ("Approvals", "Quote reader", "Vendor comparison", "Audit log", "Morning digest", "Contract check", "Negotiation room")
    assert auth.ROLE_PAGES["sales_manager"] == ("Approvals", "Dashboard", "Audit log", "Morning digest", "Contract check", "Negotiation room")  # the seller's margins: managers only


@pytest.mark.parametrize("role, page, allowed", [
    ("salesperson", "Seller desk", True), ("salesperson", "My purchases", False), ("salesperson", "Approvals", False),
    ("procurement_officer", "Seller desk", False), ("procurement_officer", "My purchases", True),
    ("sales_manager", "Approvals", True), ("sales_manager", "Seller desk", False), ("sales_manager", "Dashboard", True),
    ("finance_head", "Dashboard", False), ("salesperson", "Dashboard", False), ("procurement_officer", "Dashboard", False),
    ("finance_head", "Approvals", True), ("finance_head", "My purchases", False),
    ("hacker", "Approvals", False),
    ("procurement_officer", "Quote reader", True), ("finance_head", "Quote reader", True),  # the buyer side reads vendor quotations (budgets are private)
    ("salesperson", "Quote reader", False), ("sales_manager", "Quote reader", False),
    ("salesperson", "Contract check", True), ("sales_manager", "Contract check", True),  # everyone checks contracts
    ("procurement_officer", "Contract check", True), ("finance_head", "Contract check", True), ("hacker", "Contract check", False),
])
def test_page_permissions(role, page, allowed):
    assert auth.can_open(role, page) is allowed


def test_roles_are_split_between_the_two_sides_and_each_side_has_a_manager():
    assert set(auth.SELLER_STAFF) == {"salesperson", "sales_manager", "credit_controller", "legal_manager", "director", "accounts_receivable"}
    assert set(auth.BUYER_STAFF) == {"requester", "procurement_officer", "purchase_manager", "finance_head", "stores", "accounts_payable"}
    assert set(auth.ROLES) == set(auth.SELLER_STAFF) | set(auth.BUYER_STAFF) == set(auth.ROLE_LABEL) == set(auth.ROLE_PAGES)
    assert auth.MANAGER_FOR_SIDE == {"seller": "sales_manager", "buyer": "finance_head"}


# ------------------------------------------------------------------- demo users

def test_demo_users_are_created_once_and_their_passwords_work(con, tmp_path):
    out = tmp_path / "demo_users.txt"
    everyone = [u for u, _, _ in auth.DEMO_USERS]
    assert len(everyone) == 12 and everyone[:4] == ["sales", "salesmgr", "procure", "finance"]
    assert auth.seed_demo_users(con, str(out)) == everyone
    assert auth.seed_demo_users(con, str(out)) == []  # not duplicated
    rows = {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    assert set(rows) == set(everyone)
    for username, password in rows.items():
        assert auth.authenticate(con, username, password, LoginThrottle()).username == username
    assert len(set(rows.values())) == 12  # a different password each
    stored = " ".join(r[0] for r in con.execute("SELECT password_hash FROM users"))
    assert not any(p in stored for p in rows.values())


def test_a_database_from_before_the_new_roles_gets_the_new_people(con, tmp_path):
    out = tmp_path / "demo_users.txt"
    for username, full_name, role in auth.DEMO_USERS[:4]:  # what an older database has
        auth.create_user(con, username, full_name, role, "old-password-1")
    out.write_text("DealBridge demo logins\n\nsales      old-password-1 Salesperson\n", encoding="utf8")
    added = auth.add_missing_demo_users(con, str(out))
    assert added == [u for u, _, _ in auth.DEMO_USERS[4:]]
    assert auth.add_missing_demo_users(con, str(out)) == []
    lines = out.read_text(encoding="utf8").splitlines()
    assert lines[2].startswith("sales ") and len(lines) == 3 + 8  # the old line is kept, the eight new ones are added
    assert auth.authenticate(con, "sales", "old-password-1", LoginThrottle()) is not None  # old passwords still work
    assert auth.get_user(con, "payables").role == "accounts_payable"
