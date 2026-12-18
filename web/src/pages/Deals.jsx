// Deals: every negotiation on one board, in the order a deal moves (your move -> negotiating -> approval -> won / no deal).
// The procurement officer starts new ones here with "New purchase request".
import { AnimatePresence, motion } from "framer-motion";
import { Bot, Handshake, Plus, Search, UserRound } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Empty, Field, Modal, useToast } from "../components/ui";
import { api, LANE, rupees, short } from "../lib";

const MOOD = { neutral: "🙂", pleased: "😊", hopeful: "🤞", impatient: "😐", frustrated: "😤", worried: "😟", relieved: "😌" };
const ORDER = ["your_move", "negotiating", "approval", "won", "closed"];

function DealCard({ d }) {
  const o = d.final_offer || d.last_offer;
  const progress = Math.min(1, d.round / d.max_rounds);
  return (
    <motion.div layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.96 }} whileHover={{ y: -3 }}>
      <Link to={`/app/deals/${d.id}`} className="card block p-4 transition hover:border-pine-200 hover:shadow-lift">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold text-ink-mute">DEAL {d.id}</div>
            <div className="truncate font-semibold">{d.partner || d.customer}</div>
          </div>
          <span className="text-xl leading-none" title={d.last_mood || ""}>{MOOD[d.last_mood] || ""}</span>
        </div>
        <div className="mt-1 text-sm text-ink-soft">{d.qty} × {d.product}</div>
        <div className="mt-3 flex items-center justify-between text-xs text-ink-mute">
          <span>list {short(d.list_value)}</span>
          <span className="inline-flex items-center gap-1">{d.my_seat === "human" ? <><UserRound className="h-3.5 w-3.5" /> you</> : <><Bot className="h-3.5 w-3.5" /> your AI</>}</span>
        </div>
        {o && <div className="mt-2 rounded-lg bg-paper px-2.5 py-1.5 text-xs font-medium text-ink-soft">{+o.discount_percent}% off · {+o.advance_percent}% adv · {o.payment_days} d{o.freebies_cost ? ` · +${short(o.freebies_cost)}` : ""}</div>}
        {d.outcome === "open" && (
          <div className="mt-3">
            <div className="flex justify-between text-[11px] text-ink-mute"><span>Round {d.round} of {d.max_rounds}</span></div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-paper-deep"><motion.div className="h-full rounded-full bg-pine-400" initial={{ width: 0 }} animate={{ width: `${progress * 100}%` }} /></div>
          </div>
        )}
        {d.outcome !== "open" && <div className="mt-3 text-xs text-ink-mute">{d.status_text}</div>}
      </Link>
    </motion.div>
  );
}

function NewRequest({ open, onClose, reqId }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [meta, setMeta] = useState(null);
  const [req, setReq] = useState(null); // the approved requisition this request comes from, if any
  const [f, setF] = useState({ customer_id: "", product_id: "", qty: 10, budget: "", one_time_fees: 0, mode: "ai", seller_id: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open || meta) return;
    api("/api/meta").then((m) => {
      setMeta(m);
      const laptop = m.products.find((p) => p.name === "Business laptop") || m.products[0];
      setF((x) => ({ ...x, customer_id: m.buyer_company?.id || m.customers[0]?.id, product_id: laptop?.id, budget: laptop ? Math.round(laptop.list_price * 10 * 0.9) : "" }));
    });
  }, [open]);
  useEffect(() => {
    if (!open || !reqId || !meta) { setReq(null); return; }
    api("/api/requisitions").then((rows) => {
      const r = rows.find((x) => x.requisition_id === +reqId && x.status === "approved");
      setReq(r || null);
      if (r) setF((x) => ({ ...x, customer_id: r.customer_id, product_id: r.product_id, qty: r.qty, budget: r.budget }));
    }).catch(() => setReq(null));
  }, [open, reqId, meta]);
  const product = meta?.products.find((p) => p.id === +f.product_id);
  const listValue = product ? product.list_price * (+f.qty || 0) : 0;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const send = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const r = await api("/api/deals", { method: "POST", body: { ...f, customer_id: +f.customer_id, product_id: +f.product_id, qty: +f.qty, budget: +f.budget, one_time_fees: +f.one_time_fees || 0, seller_id: +f.seller_id || 0, requisition_id: req ? req.requisition_id : null } });
      toast(`Request sent to ${meta.sellers.find((s) => s.id === (+f.seller_id || 0))?.name || "the seller"}. Deal ${r.id} is open.`);
      navigate(`/app/deals/${r.id}`);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <Modal open={open} onClose={onClose} title="New purchase request" wide>
      {!meta ? <div className="skeleton h-64" /> : (
        <form onSubmit={send} className="grid gap-5 md:grid-cols-2">
          {req && <div className="rounded-xl bg-pine-50 px-4 py-3 text-sm text-pine-800 md:col-span-2">From requisition <b>{req.number}</b> ({req.department}), approved by {req.approvals.map((a) => a.by || a.label).join(" and ")}. Its company, item, quantity and budget are used.</div>}
          <Field label="Your company (the buyer)">{meta.buyer_company && !req ? <div className="input bg-paper-deep">{meta.buyer_company.name}, {meta.buyer_company.city}</div>
            : <select className="input" disabled={!!req} value={f.customer_id} onChange={set("customer_id")}>{meta.customers.map((c) => <option key={c.id} value={c.id}>{c.name}, {c.city}</option>)}</select>}</Field>
          <Field label="Who you ask (the seller)" hint="Only this company sees the request. It must accept before the AIs negotiate.">
            <select className="input" value={f.seller_id} onChange={set("seller_id")} required>
              <option value="" disabled>Choose a selling company...</option>
              {meta.sellers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="What you want to buy"><select className="input" disabled={!!req} value={f.product_id} onChange={set("product_id")}>{meta.products.map((p) => <option key={p.id} value={p.id}>{p.name} (list {rupees(p.list_price)})</option>)}</select></Field>
          <Field label="Quantity"><input className="input" type="number" min="1" max="1000" disabled={!!req} value={f.qty} onChange={set("qty")} /></Field>
          <Field label="Your budget in rupees" hint={`Private: the seller never sees it. At list price this order is ${rupees(listValue)}.`}><input className="input" type="number" min="1" disabled={!!req} value={f.budget} onChange={set("budget")} /></Field>
          <Field label="One-time fees you expect (optional)" hint="Installation, delivery and similar, counted in the total cost."><input className="input" type="number" min="0" value={f.one_time_fees} onChange={set("one_time_fees")} /></Field>
          <div>
            <span className="label">Who negotiates for you</span>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              {[{ id: "ai", title: "Rohan, my AI", text: "Bargains for you inside your rules." }, { id: "human", title: "I will", text: "You type each offer; the rules still apply." }].map((o) => (
                <button type="button" key={o.id} onClick={() => setF({ ...f, mode: o.id })} className={`rounded-xl border p-3 text-left text-sm transition ${f.mode === o.id ? "border-pine-700 bg-pine-50 ring-2 ring-pine-100" : "border-paper-line bg-white hover:border-pine-200"}`}>
                  <div className="font-semibold">{o.title}</div><div className="text-xs text-ink-mute">{o.text}</div>
                </button>
              ))}
            </div>
          </div>
          {error && <p className="text-sm text-stop md:col-span-2">{error}</p>}
          <div className="flex justify-end gap-2 md:col-span-2">
            <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={busy}><Handshake className="h-4 w-4" /> Send request</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

export default function Deals() {
  const { user } = useAuth();
  const [deals, setDeals] = useState(null);
  const [q, setQ] = useState("");
  const [params, setParams] = useSearchParams();
  const canStart = user.role === "procurement_officer";
  useEffect(() => {
    const load = () => api("/api/deals").then(setDeals).catch(() => setDeals([]));
    load();
    const id = setInterval(load, 8000); // the board stays fresh while the AIs negotiate elsewhere
    return () => clearInterval(id);
  }, []);
  const shown = useMemo(() => (deals || []).filter((d) => !q || `${d.id} ${d.customer} ${d.seller || ""} ${d.product}`.toLowerCase().includes(q.toLowerCase())), [deals, q]);

  return (
    <div className="mx-auto max-w-[1400px]">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Step 2 · Negotiate</div>
          <h1 className="mt-1 text-4xl font-semibold">Deals</h1>
          <p className="mt-1 text-ink-soft">Open a deal to watch the two AIs negotiate, take over your seat, or see why a deal ended the way it did.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <div className="relative w-full sm:w-auto"><Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-mute" /><input className="input w-full pl-9 sm:w-56" placeholder="Search deals" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          {canStart && <Button onClick={() => setParams({ new: "1" })}><Plus className="h-4 w-4" /> New purchase request</Button>}
        </div>
      </div>

      {deals && deals.length === 0 && (
        <div className="mt-8"><Empty icon={Handshake} title="No deals yet.">{canStart ? "Send your first purchase request to start a negotiation." : "Deals appear here when a buying company sends your company a purchase request."}</Empty></div>
      )}

      <div className="mt-6 grid gap-3 overflow-x-auto pb-4 md:grid-cols-[repeat(5,minmax(180px,1fr))]">
        {ORDER.map((lane) => {
          const cards = shown.filter((d) => d.lane === lane);
          return (
            <div key={lane} className="rounded-2xl bg-paper-deep/60 p-3">
              <div className="mb-3 flex items-center justify-between px-1">
                <span className="text-sm font-semibold">{LANE[lane].title}</span>
                <Badge tone={LANE[lane].tone}>{deals ? cards.length : "·"}</Badge>
              </div>
              <div className="flex flex-col gap-3">
                {!deals && <div className="skeleton h-32" />}
                <AnimatePresence>{cards.map((d) => <DealCard key={d.id} d={d} />)}</AnimatePresence>
                {deals && !cards.length && <div className="rounded-xl border border-dashed border-paper-line px-3 py-6 text-center text-xs text-ink-mute">None</div>}
              </div>
            </div>
          );
        })}
      </div>
      <NewRequest open={params.get("new") === "1" && canStart} reqId={params.get("req")} onClose={() => setParams({})} />
    </div>
  );
}
