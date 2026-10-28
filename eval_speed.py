"""E8: how correct and how fast is a deal check?

Correctness is the hand-checked tests (tests/test_tools.py for the money maths, tests/test_rules.py for the rule checker, tests/test_repair.py for the closest allowed
offer): the figures in them were worked out by hand first. Speed is timed here: the time to check one offer against the rules, and the time for a whole deal
check (what-if figures, health colour and approval, and the plain-words facts), each repeated many times on this computer.

    python eval_speed.py
"""
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import explain
import rules
import scoring
import whatif
from scenarios import Scenario
from tools import Offer

S = Scenario("Kaveri Tech", "medium", "Business laptop", 10, 60000.0, 47000.0, 540000.0)
O = Offer(10, 60000.0, 8, 15, 45)


def per_call(fn, n):
    fn()
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) / n


def deal_check():
    w = whatif.seller_what_if(S, 8, 15, 45)
    ap = scoring.approval("seller", O, S)
    return w, ap, explain.template_explanation("seller", O, S, ap)


def tests_in(path: str) -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", path], capture_output=True, text=True).stdout
    return sum(1 for line in out.splitlines() if "::" in line)


def main():
    r = {"python": platform.python_version(), "machine": platform.processor() or platform.machine(),
         "rule_check_microseconds": round(1e6 * per_call(lambda: rules.check_seller_offer(O, S.unit_cost, S.customer_risk), 20000), 1),
         "both_sides_rule_check_microseconds": round(1e6 * per_call(lambda: (rules.check_seller_offer(O, S.unit_cost, S.customer_risk),
                                                                                rules.check_buyer_offer(O, S.budget, S.vendor_risk, S.one_time_fees)), 20000), 1),
         "closest_allowed_offer_milliseconds": round(1e3 * per_call(lambda: rules.repair_seller_offer(Offer(10, 60000.0, 30, 0, 90), S.unit_cost, S.customer_risk), 500), 2),
         "whole_deal_check_milliseconds": round(1e3 * per_call(deal_check, 2000), 3),
         "hand_checked_tests": {"money_maths": tests_in("tests/test_tools.py"), "rule_checker": tests_in("tests/test_rules.py"), "closest_offer": tests_in("tests/test_repair.py")}}
    print(json.dumps(r, indent=1))
    Path("runs").mkdir(exist_ok=True)
    path = Path("runs") / f"step14_speed_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(r, indent=1), encoding="utf8")
    print("saved", path)


if __name__ == "__main__":
    main()
