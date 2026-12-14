"""The first start of a new database: requests that arrive together must not both fill it."""
import sqlite3
import threading

import api
import auth


def run_together(path, n=6):
    errors, start = [], threading.Barrier(n)

    def first_request():
        start.wait()
        try:
            api.store.__wrapped__(path)  # past the cache, as several first requests are
        except Exception as e:  # noqa: BLE001 - any failure is what this test looks for
            errors.append(e)

    threads = [threading.Thread(target=first_request) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_requests_arriving_together_set_up_a_new_database_once(tmp_path):
    path = str(tmp_path / "new.db")
    assert run_together(path) == []
    con = sqlite3.connect(path)
    hashes = dict(con.execute("SELECT username, password_hash FROM users"))
    deals = con.execute("SELECT COUNT(*) FROM deals").fetchone()[0]
    con.close()
    assert sorted(hashes) == sorted(u for u, _, _ in auth.DEMO_USERS + auth.COMPANY_LOGINS)  # the people and the two company logins
    assert deals == 500
    written = {}
    for line in (tmp_path / "demo_users.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in hashes:
            written.setdefault(parts[0], []).append(parts[1])
    # every account is written down exactly once, and the password written opens it
    assert {u: len(p) for u, p in written.items()} == {u: 1 for u in hashes}
    assert all(auth.verify_password(written[u][0], hashes[u]) for u in hashes)


def test_a_second_setup_of_a_full_database_changes_nothing(tmp_path):
    path = str(tmp_path / "new.db")
    api.store.__wrapped__(path)
    before = (tmp_path / "demo_users.txt").read_text(encoding="utf-8")
    api.store.__wrapped__(path)
    assert (tmp_path / "demo_users.txt").read_text(encoding="utf-8") == before
