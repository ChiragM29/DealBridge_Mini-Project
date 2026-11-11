"""Remove the negotiated deals made while testing, so a demonstration starts with an empty Deals board.

    python clear_test_deals.py           shows what would go and asks before deleting
    python clear_test_deals.py --yes     deletes without asking

Removed: every deal negotiated in the app (the rows in `negotiations`) with its messages, reminders, reminder pushes and audit-log
rows, and the demo clock. Kept: the 500 sample deals of the history, customers, products, users and their passwords, Telegram links,
the rule handbooks and the saved demo replies (runs/demo_replies.jsonl, so a rehearsed deal still replays for free).
Stop the website first (or restart it afterwards), so its dashboard does not show the old numbers.
"""
import sys

import db
import reminders

PATH = "dealbridge.db"


def plan(con) -> dict:
    ids = [r[0] for r in con.execute("SELECT deal_id FROM negotiations ORDER BY deal_id")]
    marks = ",".join("?" * len(ids)) or "NULL"
    count = lambda sql: con.execute(sql.format(ids=marks), ids).fetchone()[0]  # noqa: E731
    return {"deals": ids, "messages": count("SELECT COUNT(*) FROM messages WHERE deal_id IN ({ids})"),
            "reminders": count("SELECT COUNT(*) FROM reminders WHERE deal_id IN ({ids})"),
            "audit_rows": count("SELECT COUNT(*) FROM audit_log WHERE deal_id IN ({ids})")}


def clear(con) -> dict:
    found = plan(con)
    ids = found["deals"]
    marks = ",".join("?" * len(ids)) or "NULL"
    with con:  # one transaction: all of it or nothing
        con.execute(f"DELETE FROM reminder_pushes WHERE reminder_id IN (SELECT reminder_id FROM reminders WHERE deal_id IN ({marks}))", ids)
        for table in ("reminders", "messages", "audit_log", "negotiations", "deals"):
            con.execute(f"DELETE FROM {table} WHERE deal_id IN ({marks})", ids)
        con.execute("DELETE FROM settings WHERE key = ?", (reminders.OFFSET_KEY,))  # the demo clock back to today
    return found


if __name__ == "__main__":
    con = db.connect(PATH)
    try:
        found = plan(con)
        if not found["deals"]:
            print("No negotiated deals to remove.")
            sys.exit(0)
        print(f"Deals {found['deals'][0]} to {found['deals'][-1]} ({len(found['deals'])} deals), {found['messages']} messages, "
              f"{found['reminders']} reminders and {found['audit_rows']} audit rows will be removed.")
        if "--yes" not in sys.argv and input("Type yes to delete them: ").strip().lower() != "yes":
            print("Nothing removed.")
            sys.exit(0)
        clear(con)
        print("Removed. Restart the website so the dashboard shows the new numbers.")
    finally:
        con.close()
