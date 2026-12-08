"""Remove the negotiated deals made while testing, so a demonstration starts with an empty Deals board.

    python clear_test_deals.py           shows what would go and asks before deleting
    python clear_test_deals.py --yes     deletes without asking

Removed: every deal negotiated in the app (the rows in `negotiations`) with its messages, reminders, reminder pushes, sign-offs,
paperwork and audit-log rows, every purchase requisition, and the demo clock. Kept: the 500 sample deals of the history, customers,
products, users and their passwords, Telegram links, the rule handbooks and the saved demo replies (runs/demo_replies.jsonl, so a
rehearsed deal still replays for free).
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
            "audit_rows": count("SELECT COUNT(*) FROM audit_log WHERE deal_id IN ({ids})"),
            "requisitions": con.execute("SELECT COUNT(*) FROM requisitions").fetchone()[0]}


def clear(con) -> dict:
    found = plan(con)
    ids = found["deals"]
    marks = ",".join("?" * len(ids)) or "NULL"
    with con:  # one transaction: all of it or nothing
        con.execute(f"DELETE FROM reminder_pushes WHERE reminder_id IN (SELECT reminder_id FROM reminders WHERE deal_id IN ({marks}))", ids)
        for table in ("reminders", "messages", "audit_log", "negotiations", "deals"):
            con.execute(f"DELETE FROM {table} WHERE deal_id IN ({marks})", ids)
        con.execute("DELETE FROM requisitions")
        con.execute("DELETE FROM audit_log WHERE event = 'requisition'")
        con.execute("DELETE FROM sqlite_sequence WHERE name = 'requisitions'")  # the next requisition is PR/.../00001 again
        con.execute("DELETE FROM settings WHERE key = ?", (reminders.OFFSET_KEY,))  # the demo clock back to today
    return found


if __name__ == "__main__":
    con = db.init_db(PATH)  # also adds any table a database from before the new roles does not have yet
    try:
        found = plan(con)
        if not found["deals"] and not found["requisitions"]:
            print("No negotiated deals or requisitions to remove.")
            sys.exit(0)
        deals = f"Deals {found['deals'][0]} to {found['deals'][-1]} ({len(found['deals'])} deals)" if found["deals"] else "No deals"
        print(f"{deals}, {found['messages']} messages, {found['reminders']} reminders, {found['audit_rows']} audit rows and "
              f"{found['requisitions']} requisitions will be removed.")
        if "--yes" not in sys.argv and input("Type yes to delete them: ").strip().lower() != "yes":
            print("Nothing removed.")
            sys.exit(0)
        clear(con)
        print("Removed. Restart the website so the dashboard shows the new numbers.")
    finally:
        con.close()
