"""The old Streamlit app (app.py) follows the company set-up saved on the website's Admin page, as the website does (api.py)."""
import json
from dataclasses import asdict

import authority
import company
import company_settings
import db
import rules
from tests.test_app import new_app, web  # noqa: F401  (web is a fixture)

KAVERI = {"name": "Kaveri Infotech Pvt. Ltd.", "short": "Kaveri Infotech", "line": "Computers and networks", "address": "12 MG Road, Mysuru",
          "gstin": "", "cin": "", "phone": "", "email": "sales@kaveri.example", "bank": ""}


def save(db_path, fn, *args):
    con = db.connect(db_path)
    try:
        fn(con, *args)
    finally:
        con.close()


def test_the_streamlit_app_puts_the_admin_pages_set_up_in_force_and_follows_later_changes(web):  # noqa: F811
    db_path, _ = web
    policy = dict(json.loads(json.dumps(asdict(rules.DEFAULT_SELLER))), max_discount_percent=8)
    sign_offs = {"credit_days": 30, "legal_value": 1000000, "director_value": 1500000, "director_discount": 10}
    save(db_path, company_settings.save_rules, "seller", policy, sign_offs)
    save(db_path, company_settings.save_company, "seller", KAVERI)

    at = new_app()
    assert not at.exception
    assert rules.seller_policy().max_discount_percent == 8 and authority.limits().director_value == 1500000
    assert company.SELLER["name"] == "Kaveri Infotech Pvt. Ltd."

    save(db_path, company_settings.save_rules, "seller", None, None)  # back to the handbook's rules, saved while the app runs
    at.run()
    assert not at.exception
    assert rules.seller_policy() == rules.DEFAULT_SELLER and authority.limits() == authority.DEFAULT_LIMITS
    assert company.SELLER["name"] == "Kaveri Infotech Pvt. Ltd."  # the letterhead stays until it too is reset
