"""Purchase requisitions: how a need inside the buying company becomes a purchase request (procure to pay, the first step).

A Requester (someone in a department) raises a requisition: what, how many, the budget, by when and why. The Purchase Manager
approves it, and the Finance Head as well when the budget is Rs 15 lakh or more (authority.py, DOA-B0). Only an approved
requisition can be turned by the Procurement Officer into a purchase request to the vendor, which starts the negotiation.
"""
import json
import sqlite3
from datetime import date

import auth
import authority

DEPARTMENTS = ("IT", "Administration", "Finance", "Operations", "Sales", "Human Resources")


def number(requisition_id: int, created: str) -> str:
    return authority.doc_number("PR", requisition_id, date.fromisoformat(created))


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["approvals"] = json.loads(d["approvals"])
    d["number"] = number(d["requisition_id"], d["created"])
    d["waiting_for"] = next((a["role"] for a in d["approvals"] if a["status"] == "waiting"), None) if d["status"] == "waiting" else None
    return d


def create(con: sqlite3.Connection, requested_by: str, department: str, customer_id: int, product_id: int, qty: int, budget: float,
           justification: str, need_by: str = "", today: date | None = None) -> int:
    if qty <= 0 or budget <= 0:
        raise ValueError("Quantity and budget must be positive.")
    if department not in DEPARTMENTS:
        raise ValueError(f"Department must be one of: {', '.join(DEPARTMENTS)}.")
    if not justification.strip():
        raise ValueError("Say why the purchase is needed.")
    for table, col, value in (("customers", "customer_id", customer_id), ("products", "product_id", product_id)):
        if con.execute(f"SELECT 1 FROM {table} WHERE {col} = ?", (value,)).fetchone() is None:
            raise ValueError(f"No such {table[:-1]}.")
    chain = [{"role": role, "status": "waiting", "by": None, "at": None, "note": ""} for role in authority.requisition_approvers(budget)]
    cur = con.execute("INSERT INTO requisitions (created, requested_by, department, customer_id, product_id, qty, budget, need_by, "
                      "justification, approvals) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      ((today or date.today()).isoformat(), requested_by, department, customer_id, product_id, int(qty), float(budget),
                       need_by, " ".join(justification.split())[:500], json.dumps(chain)))
    con.commit()
    return cur.lastrowid


def get(con: sqlite3.Connection, requisition_id: int) -> dict:
    row = con.execute("SELECT r.*, c.name AS customer, p.name AS product FROM requisitions r JOIN customers c USING (customer_id) "
                      "JOIN products p USING (product_id) WHERE requisition_id = ?", (requisition_id,)).fetchone()
    if row is None:
        raise KeyError(f"No requisition {requisition_id}.")
    return _row(row)


def list_all(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT r.*, c.name AS customer, p.name AS product FROM requisitions r JOIN customers c USING (customer_id) "
                       "JOIN products p USING (product_id) ORDER BY requisition_id DESC")
    return [_row(r) for r in rows]


def decide(con: sqlite3.Connection, requisition_id: int, role: str, approve: bool, by: str = "", note: str = "",
           today: date | None = None) -> dict:
    """The next approver in the chain approves or rejects. Raises PermissionError for anyone else."""
    req = get(con, requisition_id)
    if req["status"] != "waiting":
        raise ValueError(f"Requisition {req['number']} is already {req['status']}.")
    step = next(a for a in req["approvals"] if a["status"] == "waiting")
    if role != step["role"]:
        raise PermissionError(f"Requisition {req['number']} waits for the {auth.ROLE_LABEL[step['role']]}, not the "
                              f"{auth.ROLE_LABEL.get(role, role)}.")
    step.update(status="approved" if approve else "rejected", by=by, at=(today or date.today()).isoformat(), note=" ".join(note.split())[:300])
    state = authority.chain_state(req["approvals"])
    status = {"approved": "approved", "rejected": "rejected"}.get(state, "waiting")
    con.execute("UPDATE requisitions SET approvals = ?, status = ? WHERE requisition_id = ?", (json.dumps(req["approvals"]), status, requisition_id))
    con.commit()
    return get(con, requisition_id)


def mark_ordered(con: sqlite3.Connection, requisition_id: int, deal_id: int) -> None:
    """The Procurement Officer has sent the purchase request: the requisition is used up."""
    cur = con.execute("UPDATE requisitions SET status = 'ordered', deal_id = ? WHERE requisition_id = ? AND status = 'approved'",
                      (deal_id, requisition_id))
    con.commit()
    if cur.rowcount != 1:
        raise ValueError("Only an approved requisition that has not been ordered yet can become a purchase request.")
