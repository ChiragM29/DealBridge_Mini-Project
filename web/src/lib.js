// Small helpers shared by every page: calling api.py, and writing money and terms the Indian way.

export async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, credentials: "include", headers: {} };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.body = JSON.stringify(body);
    opts.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch { /* not JSON */ }
    // "Please log in" or "not allowed": this tab's login may have ended or changed to someone else, so auth.jsx asks the server who is
    // logged in now. A wrong password at the login is not that.
    if ((res.status === 401 || res.status === 403) && path !== "/api/login" && path !== "/api/me") window.dispatchEvent(new Event("db:recheck-login"));
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("application/json") ? res.json() : res.blob();
}

export const rupees = (x) => (x == null ? "–" : "Rs " + Math.round(x).toLocaleString("en-IN"));

export function short(x) {
  // Rs 5.4 L, Rs 1.25 Cr: how amounts are said in Indian business
  if (x == null) return "–";
  if (Math.abs(x) >= 1e7) return `Rs ${(x / 1e7).toFixed(2)} Cr`;
  if (Math.abs(x) >= 1e5) return `Rs ${(x / 1e5).toFixed(1)} L`;
  return rupees(x);
}

// An amount as the company's rules say it: Rs 15 lakh, Rs 2.5 lakh (for the sign-off amounts set on the Admin page)
export const lakh = (x) => (x == null ? "–" : `Rs ${+(x / 1e5).toFixed(2)} lakh`);

export function terms(o) {
  if (!o) return "";
  const parts = [`${+o.discount_percent}% off`, `${+o.advance_percent}% advance`, `${o.payment_days} days`];
  if (o.freebies_cost) parts.push(`extras ${short(o.freebies_cost)}`);
  return parts.join(" · ");
}

export const SIDE_NAME = { seller: "Seller", buyer: "Buyer" };
export const PERSONA = { seller: { name: "Meera", tint: "bg-gold-400 text-pine-900" }, buyer: { name: "Rohan", tint: "bg-pine-700 text-gold-100" } };
export const LANE = {
  your_move: { title: "Your move", tone: "gold" },
  negotiating: { title: "Negotiating", tone: "pine" },
  approval: { title: "Needs approval", tone: "warn" },
  won: { title: "Won", tone: "go" },
  closed: { title: "No deal", tone: "mute" },
};
export const ROLE_NAV = {
  // the selling company
  salesperson: ["home", "deals", "contracts", "survey"],
  sales_manager: ["home", "deals", "approvals", "insights", "audit", "contracts", "survey"],
  credit_controller: ["home", "deals", "approvals", "insights", "contracts", "survey"],
  legal_manager: ["home", "deals", "approvals", "contracts", "survey"],
  director: ["home", "deals", "approvals", "insights", "audit", "contracts", "survey"],
  accounts_receivable: ["home", "deals", "approvals", "insights", "survey"],
  // the buying company
  requester: ["home", "requisitions", "deals", "survey"],
  procurement_officer: ["home", "requisitions", "deals", "quotes", "vendors", "contracts", "survey"],
  purchase_manager: ["home", "requisitions", "deals", "approvals", "quotes", "vendors", "contracts", "survey"],
  finance_head: ["home", "requisitions", "deals", "approvals", "quotes", "vendors", "audit", "contracts", "survey"],
  stores: ["home", "deals", "approvals", "survey"],
  accounts_payable: ["home", "deals", "approvals", "survey"],
};
export const MANAGERS = ["sales_manager", "finance_head"]; // they also decide on borderline deals (the older approval step)
export const PAYMENT_ROLES = ["salesperson", "sales_manager", "accounts_receivable"];
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
