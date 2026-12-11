"""Shared by every test: a company set-up that a test put in force (the Admin page's rules, sign-off amounts and letterhead) is taken
back afterwards, so the next test starts from the handbooks' defaults whatever order the tests run in."""
import sys

import pytest

import authority
import company
import rules


@pytest.fixture(autouse=True)
def built_in_set_up():
    yield
    rules.use_policies(None, None)
    authority.use_limits(None)
    company.use_seller(None)
    company.use_buyer(None)
    company.use_hsn(None)
    api = sys.modules.get("api")
    if api is not None:
        api._IN_FORCE.update(path=None, version=None)  # the next request puts its own database's set-up in force again
