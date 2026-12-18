"""B9: the audit log. Every time the system stops something, or a decision is taken, a line is written to the database.

  blocked_ai_move      an AI's proposed move broke a rule or leaked a private figure and was sent back (the problems are in the detail)
  fallback_used        the AI could not produce an allowed move, so the closest allowed offer was used
  blocked_human_move   a person's typed move was refused by the rule gate
  permission_denied    a role tried something its side or role may not do
  manager_decision     a Sales Manager or Finance Head approved or rejected
  login_failed         a wrong password (the username is logged, never the password)
  admin_change         an administrator changed the company's set-up on the Admin page: staff, details, rules, lists (never a password)
  password_changed     a person chose a new password of their own (only who, never the password)

The log is append-only from the application's side: nothing here updates or deletes a row. The managers can read it on the Audit log page.
"""
import json

import db

EVENTS = ("blocked_ai_move", "fallback_used", "blocked_human_move", "permission_denied", "manager_decision", "login_failed",
          "signoff_decision", "fulfilment_step", "requisition",  # the companies' paperwork (authority.py)
          "admin_change", "password_changed",  # the Admin page and the people's own passwords
          "role_switched",  # a company login starts working in another of its roles
          "request_decision")  # the seller accepts (or declines) a purchase request, then the buyer confirms it


def record(db_path: str, event: str, actor: str = "", deal_id: int | None = None, detail=None, company_id: int | None = None,
           seller_id: int | None = None) -> None:
    if event not in EVENTS:
        raise ValueError(f"unknown audit event {event!r}")
    con = db.connect(db_path)
    try:
        con.execute("INSERT INTO audit_log (event, actor, deal_id, detail, company_id, seller_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (event, actor, deal_id, json.dumps(detail, ensure_ascii=False, default=str)[:2000] if detail is not None else None, company_id,
                     seller_id))
        con.commit()
    finally:
        con.close()


def recent(db_path: str, limit: int = 200, event: str | None = None) -> list[dict]:
    con = db.connect(db_path)
    try:
        sql, args = "SELECT log_id, ts, event, actor, deal_id, detail, company_id, seller_id FROM audit_log", ()
        if event:
            sql, args = sql + " WHERE event = ?", (event,)
        return [dict(r) for r in con.execute(sql + " ORDER BY log_id DESC LIMIT ?", args + (limit,))]
    finally:
        con.close()


def counts(db_path: str) -> dict:
    con = db.connect(db_path)
    try:
        return {r[0]: r[1] for r in con.execute("SELECT event, COUNT(*) FROM audit_log GROUP BY event")}
    finally:
        con.close()
