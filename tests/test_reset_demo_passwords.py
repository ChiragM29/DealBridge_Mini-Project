"""The simple starting passwords: the username followed by 123, working, replacing the old ones, and passing the site's own password rule."""
import pytest

import auth
import db
import reset_demo_passwords as rdp
from auth import LoginThrottle


@pytest.fixture
def con(tmp_path):
    connection = db.init_db(str(tmp_path / "t.db"))
    yield connection
    connection.close()


def test_a_simple_password_is_the_username_and_123_and_passes_the_sites_own_rule():
    assert rdp.simple_password("sales") == "sales123"
    for username, _, _ in auth.DEMO_USERS + auth.COMPANY_LOGINS:
        auth.check_new_password(username, rdp.simple_password(username))  # at least 8 characters, not the username, not a common password


def test_reset_replaces_the_passwords_and_writes_them_to_the_file(con, tmp_path):
    out = tmp_path / "demo_users.txt"
    auth.seed_demo_users(con, str(out))
    old = {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    con.execute("UPDATE users SET must_change = 1 WHERE username = 'legal'")  # say the administrator had given a temporary password
    assert rdp.reset(con, str(out)) == [u for u, _, _ in auth.DEMO_USERS]  # all twelve people of the two companies
    new = {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    assert new == {u: f"{u}123" for u, _, _ in auth.DEMO_USERS}
    for username, password in new.items():
        assert auth.authenticate(con, username, password, LoginThrottle()).username == username
        assert auth.authenticate(con, username, old[username], LoginThrottle()) is None
    assert con.execute("SELECT COUNT(*) FROM users WHERE must_change = 1").fetchone()[0] == 0  # straight in, no forced change first
    stored = " ".join(r[0] for r in con.execute("SELECT password_hash FROM users"))
    assert not any(p in stored for p in new.values())


def test_people_added_on_the_admin_page_keep_their_own_passwords(con, tmp_path):
    auth.seed_demo_users(con, str(tmp_path / "first.txt"))
    own = "Kaveri-Lake-2026"
    auth.add_staff(con, auth.get_user(con, "director"), "ravi.k", "Ravi Kumar", "salesperson", own)
    assert "ravi.k" not in rdp.reset(con, str(tmp_path / "demo_users.txt"))
    assert auth.authenticate(con, "ravi.k", own, LoginThrottle()).username == "ravi.k"
    assert "ravi.k" not in (tmp_path / "demo_users.txt").read_text(encoding="utf8")


def test_only_the_named_accounts_change_and_the_others_keep_their_lines(con, tmp_path):
    out = tmp_path / "demo_users.txt"
    db.load_seed(con, "data")
    auth.seed_demo_users(con, str(out))
    auth.add_company_logins(con, str(out))

    def listed():
        return {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    before = listed()
    assert rdp.reset(con, str(out), only=["hoysala", "konkan"]) == ["hoysala", "konkan"]
    after = listed()
    assert {u for u in after if after[u] != before[u]} == {"hoysala", "konkan"} and set(after) == set(before)
    assert all(auth.authenticate(con, u, after[u], LoginThrottle()) for u in ("hoysala", "konkan", "seller", "sales"))
    with pytest.raises(ValueError):
        rdp.reset(con, str(out), only=["nobody"])


def test_reset_leaves_a_database_without_starting_accounts_alone(con, tmp_path):
    assert rdp.reset(con, str(tmp_path / "demo_users.txt")) == []
