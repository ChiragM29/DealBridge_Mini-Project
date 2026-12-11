// Step 1 for the buying company: a department raises a purchase requisition, the Purchase Manager (and the Finance Head from the
// company's own amount, Admin page) approves it, and only then does the Procurement Officer turn it into a purchase request.
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, ClipboardList, Clock, Handshake, Plus, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Card, Empty, Field, Modal, useToast } from "../components/ui";
import { api, lakh, rupees, short } from "../lib";

const DEPARTMENTS = ["IT", "Administration", "Finance", "Operations", "Sales", "Human Resources"];
const STATUS = { waiting: { tone: "warn", text: "Waiting for approval" }, approved: { tone: "go", text: "Approved" }, rejected: { tone: "stop", text: "Rejected" }, ordered: { tone: "pine", text: "Purchase request sent" } };

function Raise({ open, onClose, onDone }) {
  const toast = useToast();
  const [meta, setMeta] = useState(null);
  const [f, setF] = useState({ department: "IT", customer_id: "", product_id: "", qty: 10, budget: "", need_by: "", justification: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open || meta) return;
    api("/api/meta").then((m) => {
      setMeta(m);
      const laptop = m.products.find((p) => p.name === "Business laptop") || m.products[0];
      setF((x) => ({ ...x, customer_id: m.buyer_company?.id || m.customers[0]?.id, product_id: laptop?.id, budget: laptop ? Math.round(laptop.list_price * 10 * 0.92) : "" }));
    });
  }, [open]);
  const product = meta?.products.find((p) => p.id === +f.product_id);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const send = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const r = await api("/api/requisitions", { method: "POST", body: { ...f, customer_id: +f.customer_id, product_id: +f.product_id, qty: +f.qty, budget: +f.budget } });
      toast(`Requisition ${r.number} raised. It now waits for the Purchase Manager.`);
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="New purchase requisition" wide>
      {!meta ? <div className="skeleton h-64" /> : (
        <form onSubmit={send} className="grid gap-5 md:grid-cols-2">
          <Field label="Your company">{meta.buyer_company ? <div className="input bg-paper-deep">{meta.buyer_company.name}, {meta.buyer_company.city}</div>
            : <select className="input" value={f.customer_id} onChange={set("customer_id")}>{meta.customers.map((c) => <option key={c.id} value={c.id}>{c.name}, {c.city}</option>)}</select>}</Field>
          <Field label="Department"><select className="input" value={f.department} onChange={set("department")}>{DEPARTMENTS.map((d) => <option key={d}>{d}</option>)}</select></Field>
          <Field label="What is needed"><select className="input" value={f.product_id} onChange={set("product_id")}>{meta.products.map((p) => <option key={p.id} value={p.id}>{p.name} (list {rupees(p.list_price)})</option>)}</select></Field>
          <Field label="Quantity"><input className="input" type="number" min="1" max="1000" value={f.qty} onChange={set("qty")} /></Field>
          <Field label="Budget in rupees" hint={product ? `At list price: ${rupees(product.list_price * (+f.qty || 0))}. ${lakh(meta.limits.finance_value)} or more also needs the Finance Head.` : ""}><input className="input" type="number" min="1" value={f.budget} onChange={set("budget")} /></Field>
          <Field label="Needed by (optional)"><input className="input" type="date" value={f.need_by} onChange={set("need_by")} /></Field>
          <div className="md:col-span-2"><Field label="Why is it needed?" hint="For example: ten new joiners in January need laptops."><textarea className="input min-h-[80px]" value={f.justification} onChange={set("justification")} /></Field></div>
          {error && <p className="text-sm text-stop md:col-span-2">{error}</p>}
          <div className="flex justify-end gap-2 md:col-span-2">
            <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={busy}><ClipboardList className="h-4 w-4" /> Raise requisition</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

function Chain({ approvals }) {
  return (
    <ol className="mt-3 flex flex-wrap items-center gap-2 text-xs">
      {approvals.map((a, i) => (
        <li key={a.role} className="flex items-center gap-2">
          {i > 0 && <span className="text-ink-mute">→</span>}
          <span className={`chip border ${a.status === "approved" ? "border-go/30 bg-go/10 text-go" : a.status === "rejected" ? "border-stop/30 bg-stop/10 text-stop" : "border-paper-line bg-white text-ink-soft"}`}>
            {a.status === "approved" ? <CheckCircle2 className="h-3.5 w-3.5" /> : a.status === "rejected" ? <XCircle className="h-3.5 w-3.5" /> : <Clock className="h-3.5 w-3.5" />}
            {a.label}{a.by ? `: ${a.by}` : ""}
          </span>
        </li>
      ))}
    </ol>
  );
}

export default function Requisitions() {
  const { user } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState("");
  const [finance, setFinance] = useState(null); // the company's amount from which the Finance Head approves too
  const load = () => api("/api/requisitions").then(setRows).catch((e) => { toast(e.message, "stop"); setRows([]); });
  useEffect(() => {
    load();
    api("/api/meta").then((m) => setFinance(m.limits.finance_value)).catch(() => {});
    const t = setInterval(load, 8000); // a decision taken on another device shows up here
    return () => clearInterval(t);
  }, []);

  const decide = async (r, approve) => {
    setBusy(`${r.requisition_id}${approve}`);
    try {
      await api(`/api/requisitions/${r.requisition_id}/decide`, { method: "POST", body: { approve, note: notes[r.requisition_id] || "" } });
      toast(`${r.number} ${approve ? "approved" : "rejected"}.`, approve ? "pine" : "stop");
      load();
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Step 1 · Prepare</div>
          <h1 className="mt-1 text-4xl font-semibold">Purchase requisitions</h1>
          <p className="mt-1 max-w-2xl text-ink-soft">A department asks for what it needs; the Purchase Manager approves it (the Finance Head too for {finance ? lakh(finance) : "larger amounts"} or more); then the Procurement Officer asks the vendor.</p>
        </div>
        {user.role === "requester" && <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New requisition</Button>}
      </div>
      <div className="mt-6 space-y-4">
        {rows === null && [0, 1].map((i) => <div key={i} className="skeleton h-40" />)}
        {rows && rows.length === 0 && <Empty icon={ClipboardList} title="No requisitions yet.">{user.role === "requester" ? "Raise the first one with New requisition." : "A requester raises one when their department needs something."}</Empty>}
        <AnimatePresence>
          {(rows || []).map((r) => (
            <motion.div key={r.requisition_id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <Card className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-ink-mute">{r.number} · {r.department} · raised {new Date(r.created + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" })} by {r.requested_by}</div>
                    <h2 className="mt-0.5 text-2xl font-semibold">{r.qty} × {r.product}</h2>
                    <div className="text-sm text-ink-mute">{r.customer} · budget {short(r.budget)}{r.need_by ? ` · needed by ${new Date(r.need_by + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}` : ""}</div>
                  </div>
                  <Badge tone={STATUS[r.status].tone}>{r.status === "waiting" ? `Waiting for the ${r.waiting_for_label}` : STATUS[r.status].text}</Badge>
                </div>
                <p className="mt-3 text-sm text-ink-soft">“{r.justification}”</p>
                <Chain approvals={r.approvals} />
                {r.approvals.filter((a) => a.note).map((a) => <p key={a.role} className="mt-2 text-xs text-ink-mute"><b>{a.label}:</b> {a.note}</p>)}
                {r.can_decide && (
                  <div className="mt-4 flex flex-col gap-2 md:flex-row">
                    <input className="input flex-1" placeholder="A note with your decision (optional)" value={notes[r.requisition_id] || ""} onChange={(e) => setNotes({ ...notes, [r.requisition_id]: e.target.value })} />
                    <Button onClick={() => decide(r, true)} loading={busy === `${r.requisition_id}true`}><CheckCircle2 className="h-4 w-4" /> Approve</Button>
                    <Button variant="danger" onClick={() => decide(r, false)} loading={busy === `${r.requisition_id}false`}><XCircle className="h-4 w-4" /> Reject</Button>
                  </div>
                )}
                {r.can_order && <div className="mt-4"><Button onClick={() => navigate(`/app/deals?new=1&req=${r.requisition_id}`)}><Handshake className="h-4 w-4" /> Send the purchase request</Button></div>}
                {r.deal_id && <button onClick={() => navigate(`/app/deals/${r.deal_id}`)} className="mt-3 text-sm font-medium text-pine-700 hover:underline">Open deal {r.deal_id} →</button>}
              </Card>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
      <Raise open={open} onClose={() => setOpen(false)} onDone={() => { setOpen(false); load(); }} />
    </div>
  );
}
