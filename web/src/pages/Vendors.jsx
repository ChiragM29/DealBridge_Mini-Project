// Step 1 for the buyer: Rohan negotiates with several vendors at the same time and recommends the cheapest one the rules allow.
import { AnimatePresence, motion } from "framer-motion";
import { Ban, ChevronDown, Crown, Store, Zap } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Empty, Field, useToast } from "../components/ui";
import { api, rupees, short, terms } from "../lib";

const RISK_TONE = { low: "go", medium: "warn", high: "stop" };

function Row({ r, i }) {
  const [open, setOpen] = useState(false);
  const saved = r.at_list && r.total ? r.at_list - r.total : null;
  return (
    <motion.div layout initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.12 }}>
      <Card className={`p-5 ${r.chosen ? "border-pine-700 ring-4 ring-pine-100" : ""}`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">{r.chosen && <motion.span initial={{ scale: 0, rotate: -30 }} animate={{ scale: 1, rotate: 0 }} transition={{ delay: 0.6, type: "spring" }}><Crown className="h-5 w-5 text-gold-600" /></motion.span>}<h3 className="text-xl font-semibold">{r.vendor}</h3></div>
            <div className="mt-1 flex flex-wrap gap-1.5"><Badge tone={RISK_TONE[r.risk]}>risk {r.risk}</Badge><Badge tone={r.status === "agreed" ? "pine" : r.blocked ? "stop" : "mute"}>{r.blocked && <Ban className="h-3 w-3" />}{r.status}</Badge>{r.needs_approval && <Badge tone="warn">needs the Finance Head</Badge>}</div>
          </div>
          <div className="text-right">{r.total != null ? <><div className="font-display text-2xl font-semibold">{short(r.total)}</div><div className="text-xs text-ink-mute">real total{saved > 0 ? ` · ${short(saved)} below list` : ""}</div></> : <div className="text-sm text-ink-mute">no agreement</div>}</div>
        </div>
        {r.offer && <div className="mt-3 rounded-xl bg-paper px-3 py-2 text-sm">{terms(r.offer)}</div>}
        {r.turns.length > 0 && (
          <>
            <button onClick={() => setOpen(!open)} className="mt-3 flex items-center gap-1 text-xs font-medium text-ink-mute hover:text-ink">The negotiation ({r.turns.length} messages) <ChevronDown className={`h-3 w-3 transition ${open ? "rotate-180" : ""}`} /></button>
            <AnimatePresence>
              {open && (
                <motion.ul initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="mt-2 space-y-1.5 overflow-hidden text-xs">
                  {r.turns.map((t, j) => <li key={j} className={`rounded-lg px-3 py-1.5 ${t.side === "buyer" ? "ml-8 bg-pine-50" : "mr-8 bg-paper"}`}><b className="capitalize">{t.side === "buyer" ? "Rohan" : r.vendor}</b> · round {t.round} · {t.action === "offer" ? t.terms : t.action.replace("_", " ")}</li>)}
                </motion.ul>
              )}
            </AnimatePresence>
          </>
        )}
      </Card>
    </motion.div>
  );
}

export default function Vendors() {
  const toast = useToast();
  const [meta, setMeta] = useState(null);
  const [f, setF] = useState({ customer_id: "", product_id: "", qty: 20, budget: 1150000, rounds: 5, rules_only: true });
  const [chosen, setChosen] = useState([]);
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null);
  useEffect(() => {
    api("/api/meta").then((m) => {
      setMeta(m);
      const laptop = m.products.find((p) => p.name === "Business laptop") || m.products[0];
      setF((x) => ({ ...x, customer_id: m.buyer_company?.id || m.customers[0]?.id, product_id: laptop?.id }));
      setChosen(m.vendors.filter((v) => v.risk !== "high").slice(0, 3).map((v) => v.name));
    });
  }, []);
  const toggle = (n) => setChosen((c) => (c.includes(n) ? c.filter((x) => x !== n) : [...c, n]));
  const run = async () => {
    if (chosen.length < 2) return toast("Pick at least two vendors.", "stop");
    setBusy(true); setR(null);
    try { setR(await api("/api/vendors/compare", { method: "POST", body: { ...f, customer_id: +f.customer_id, product_id: +f.product_id, qty: +f.qty, budget: +f.budget, rounds: +f.rounds, vendors: chosen } })); }
    catch (e) { toast(e.message, "stop"); } finally { setBusy(false); }
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const rows = (r?.rows || []).slice().sort((a, b) => (b.chosen - a.chosen) || ((a.total ?? 1e15) - (b.total ?? 1e15)));
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Step 1 · Prepare</div>
      <h1 className="mt-1 text-4xl font-semibold">Compare vendors</h1>
      <p className="mt-1 max-w-2xl text-ink-soft">Rohan negotiates the same order with each vendor you pick, inside your rules, and recommends the cheapest safe deal. High-risk vendors are never chosen (rule B5).</p>
      {!meta ? <div className="skeleton mt-6 h-80" /> : (
        <div className="mt-6 grid gap-6 lg:grid-cols-[380px_1fr]">
          <Card className="h-fit space-y-4 p-5">
            <Field label="Your company">{meta.buyer_company ? <div className="input bg-paper-deep">{meta.buyer_company.name}</div>
              : <select className="input" value={f.customer_id} onChange={set("customer_id")}>{meta.customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}</Field>
            <Field label="Product"><select className="input" value={f.product_id} onChange={set("product_id")}>{meta.products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
            <div className="grid grid-cols-2 gap-3"><Field label="Quantity"><input className="input" type="number" value={f.qty} onChange={set("qty")} /></Field><Field label="Budget"><input className="input" type="number" value={f.budget} onChange={set("budget")} /></Field></div>
            <div>
              <span className="label">Vendors ({chosen.length})</span>
              <div className="mt-2 flex flex-wrap gap-1.5">{meta.vendors.map((v) => <button key={v.name} onClick={() => toggle(v.name)} className={`chip border ${chosen.includes(v.name) ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white text-ink-soft"}`}>{v.name}<span className={`h-1.5 w-1.5 rounded-full ${v.risk === "high" ? "bg-stop" : v.risk === "medium" ? "bg-warn" : "bg-go"}`} /></button>)}</div>
            </div>
            <label className="flex items-start gap-3 rounded-xl bg-paper p-3 text-sm">
              <input type="checkbox" className="mt-1" checked={f.rules_only} onChange={(e) => setF({ ...f, rules_only: e.target.checked })} />
              <span><b>Rule-only agents</b><span className="block text-xs text-ink-mute">Instant and free: the agents use their rules and no language model. Untick to let the model write the offers (slower, uses the daily quota).</span></span>
            </label>
            <Button className="w-full" onClick={run} loading={busy}><Zap className="h-4 w-4" /> Negotiate with {chosen.length} vendors</Button>
          </Card>
          <div className="space-y-4">
            {!r && !busy && <Empty icon={Store} title="No comparison yet.">Pick two or more vendors and start. Each negotiation is checked by the same rules as a normal deal.</Empty>}
            {busy && <Card className="p-6"><div className="text-sm text-ink-soft">Rohan is negotiating with {chosen.length} vendors...</div><div className="mt-4 space-y-3">{chosen.map((n, i) => <div key={n}><div className="mb-1 text-xs text-ink-mute">{n}</div><div className="h-2 overflow-hidden rounded-full bg-paper-deep"><motion.div className="h-full bg-pine-400" initial={{ width: "5%" }} animate={{ width: "95%" }} transition={{ duration: f.rules_only ? 1.2 : 20, delay: i * 0.1 }} /></div></div>)}</div></Card>}
            {r && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="rounded-2xl bg-pine-800 p-5 text-white"><div className="text-[11px] font-semibold uppercase tracking-[.12em] text-gold-300">Recommendation</div><p className="mt-1 leading-relaxed">{r.explanation}</p>{r.problems.length > 0 && <p className="mt-2 text-sm text-gold-300">Check: {r.problems.join(" ")}</p>}</motion.div>}
            {rows.map((row, i) => <Row key={row.vendor} r={row} i={i} />)}
            {r && <p className="text-xs text-ink-mute">{r.turns} messages in total{f.rules_only ? ", made without a language model" : ""}. Totals include the vendor's fees.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
