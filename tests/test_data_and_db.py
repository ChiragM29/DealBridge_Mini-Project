import sqlite3

import pytest

import db
import generate_data
import tools
from rules import SellerPolicy


@pytest.fixture(scope="module")
def data():
    return generate_data.generate()


def test_generator_is_deterministic():
    a = generate_data.generate(seed=7)
    b = generate_data.generate(seed=7)
    for x, y in zip(a, b):
        assert x.equals(y)


def test_sizes(data):
    customers, products, deals = data
    assert (len(customers), len(products), len(deals)) == (50, 8, 500)


def test_customer_names_are_unique_and_risk_mix_has_all_levels(data):
    customers, _, _ = data
    assert customers["name"].is_unique
    assert set(customers["risk_level"]) == {"low", "medium", "high"}


def test_hidden_rule_riskier_customers_pay_later(data):
    customers, _, _ = data
    delay = customers.groupby("risk_level")["avg_delay_days"].mean()
    assert delay["low"] < delay["medium"] < delay["high"]


def test_hidden_rule_bigger_discounts_win_more(data):
    _, _, deals = data
    mean_discount = deals.groupby("status")["discount_percent"].mean()
    assert mean_discount["won"] > mean_discount["lost"]


def test_deals_only_use_known_customers_and_products(data):
    customers, products, deals = data
    assert set(deals["customer_id"]) <= set(customers["customer_id"])
    assert set(deals["product_id"]) <= set(products["product_id"])


def test_only_won_deals_have_payment_delay(data):
    _, _, deals = data
    assert deals.loc[deals["status"] == "lost", "days_late"].isna().all()
    assert deals.loc[deals["status"] == "won", "days_late"].notna().all()


def test_stored_margin_matches_the_money_maths(data):
    _, _, deals = data
    rate = SellerPolicy().cost_of_capital_percent
    row = deals.iloc[123]
    offer = tools.Offer(int(row.qty), row.list_price, row.discount_percent, row.advance_percent,
                        int(row.payment_days), row.freebies_cost)
    assert tools.margin_percent(offer, row.unit_cost, rate) == pytest.approx(row.margin_percent, abs=0.01)


# --------------------------------------------------------------------- database

@pytest.fixture
def con(tmp_path):
    connection = db.init_db(str(tmp_path / "test.db"))
    yield connection
    connection.close()


def test_init_creates_all_tables(con):
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"customers", "products", "deals", "messages", "reminders"} <= names


def test_load_seed_fills_tables_and_is_repeatable(con, tmp_path):
    generate_data.main(str(tmp_path / "seed"))
    assert db.load_seed(con, str(tmp_path / "seed")) == {"customers": 50, "products": 8, "deals": 500}
    assert db.load_seed(con, str(tmp_path / "seed")) == {"customers": 50, "products": 8, "deals": 500}  # no duplicates


def test_committed_seed_files_load(con):
    assert db.load_seed(con, "data") == {"customers": 50, "products": 8, "deals": 500}


def test_foreign_keys_are_enforced(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, "
            "advance_percent, payment_days, status) VALUES (999, 999, '2026-01-01', 1, 1, 1, 0, 0, 0, 'open')"
        )


def test_can_store_a_negotiation_message_and_a_reminder(con):
    db.load_seed(con, "data")
    con.execute("INSERT INTO messages (deal_id, round, sender, mode, offer_json, text) "
                "VALUES (1, 1, 'seller_ai', 'ai_ai', '{\"discount_percent\": 8}', 'Opening offer')")
    con.execute("INSERT INTO reminders (deal_id, kind, message, due_at) VALUES (1, 'follow_up', 'Call buyer', '2026-02-01')")
    assert con.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1
    assert con.execute("SELECT done FROM reminders").fetchone()[0] == 0


def test_invalid_sender_is_rejected(con):
    db.load_seed(con, "data")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO messages (deal_id, round, sender) VALUES (1, 1, 'hacker')")
