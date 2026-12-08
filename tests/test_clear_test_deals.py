"""clear_test_deals.py removes only what testing added: negotiated deals and their rows. The history, users and links stay."""
import auditlog
import clear_test_deals
import db
import reminders
import requisitions
from tests.test_app import engine_for, low_risk_customer_id, web  # noqa: F401


def counts(con):
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("deals", "negotiations", "users", "customers", "products")}


def test_only_the_negotiated_deals_and_their_rows_are_removed(web):  # noqa: F811
    db_path = web[0]
    con = db.connect(db_path)
    before = counts(con)
    con.execute("INSERT INTO telegram_links (chat_id, user_id) VALUES (42, 1)")
    con.commit()
    eng = engine_for(db_path)
    deal_id = eng.new_deal(low_risk_customer_id(db_path), 1, 10, 540000, created_by="procure")
    auditlog.record(db_path, "permission_denied", "finance_head", None, {"tried": "see the dashboard"})  # not tied to a deal: kept
    auditlog.record(db_path, "fallback_used", "seller_ai", deal_id, {"round": 1})
    reminders.move_clock(con, 10)
    assert clear_test_deals.plan(con)["deals"] == [deal_id]

    clear_test_deals.clear(con)
    after = counts(con)
    assert after == before  # back to the sample history: same deals, no negotiation, users and catalogue untouched
    assert con.execute("SELECT COUNT(*) FROM telegram_links").fetchone()[0] == 1
    assert [r["deal_id"] for r in auditlog.recent(db_path)] == [None]
    assert reminders.clock_offset(con) == 0
    assert clear_test_deals.plan(con)["deals"] == []
    con.close()


def test_requisitions_are_cleared_and_numbered_from_one_again(web):  # noqa: F811
    db_path = web[0]
    con = db.connect(db_path)
    for _ in range(2):
        requisitions.create(con, "requester", "IT", 1, 1, 10, 540000, "Laptops for new joiners.")
    auditlog.record(db_path, "requisition", "requester", None, {"action": "raised"})
    assert clear_test_deals.plan(con)["requisitions"] == 2
    clear_test_deals.clear(con)
    assert clear_test_deals.plan(con)["requisitions"] == 0 and auditlog.recent(db_path) == []
    rid = requisitions.create(con, "requester", "IT", 1, 1, 10, 540000, "Laptops for new joiners.")
    assert requisitions.get(con, rid)["number"].endswith("/00001")
    con.close()
