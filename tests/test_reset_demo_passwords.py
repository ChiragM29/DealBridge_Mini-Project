"""The easy demo passwords: typeable on a phone, working, and replacing the old ones."""
import re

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


def test_an_easy_password_is_three_lowercase_words_with_hyphens():
    for _ in range(50):
        assert re.fullmatch(r"[a-z]+-[a-z]+-[a-z]+", rdp.easy_password())
    assert len(rdp.WORDS) == len(set(rdp.WORDS))


def test_reset_replaces_the_passwords_and_writes_them_to_the_file(con, tmp_path):
    out = tmp_path / "demo_users.txt"
    auth.seed_demo_users(con, str(out))
    old = {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    assert rdp.reset(con, str(out)) == [u for u, _, _ in auth.DEMO_USERS]  # all twelve people of the two companies
    new = {line.split()[0]: line.split()[1] for line in out.read_text(encoding="utf8").splitlines()[2:]}
    assert set(new) == set(old)
    for username, password in new.items():
        assert re.fullmatch(r"[a-z]+-[a-z]+-[a-z]+", password)
        assert auth.authenticate(con, username, password, LoginThrottle()).username == username
        assert auth.authenticate(con, username, old[username], LoginThrottle()) is None
    stored = " ".join(r[0] for r in con.execute("SELECT password_hash FROM users"))
    assert not any(p in stored for p in new.values())


def test_reset_leaves_a_database_without_demo_users_alone(con, tmp_path):
    assert rdp.reset(con, str(tmp_path / "demo_users.txt")) == []
