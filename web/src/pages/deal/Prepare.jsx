// Step 1, Prepare. The seller tries offers before making them (margin, rules, the three models, the customer's history);
// the buyer sees the limits it negotiates within and, if their role opens them, the tools to check vendors before money is spent.
import { motion } from "framer-motion";
import { Brain, FileSearch, FileText, History, Lock, Store, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { MarginCurve } from "../../components/charts";
import { Badge, Card, colorTone, HealthDial } from "../../components/ui";
import { api, ROLE_NAV, rupees, short, terms } from "../../lib";

const pct = (x, d = 0) => (x == null ? "–" : `${(x * 100).toFixed(d)}%`);

// A model without enough of this company's own past deals gives no advice; it says why instead.
function NoAdvice({ title, why }) {
  return <div className="rounded-xl bg-paper p-3"><div className="font-medium">{title}</div><p className="mt-1 text-xs text-ink-mute">{why || "Not enough past deals yet."}</p></div>;
}

function Range({ label, value, min, max, step, unit = "", onChange }) {
  return (
    <label className="block">
      <div className="flex items-baseline justify-between"><span className="text-xs font-medium text-ink-soft">{label}</span><span className="font-display text-lg font-semibold tabular-nums">{value}{unit}</span></div>
      <input type="range" className="w-full" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)} />
    </label>
  );
}

function SellerPrep({ deal }) {
  const [t, setT] = useState(null); // the terms being tried
  const [x, setX] = useState(null); // the reply for them
  const [loading, setLoading] = useState(false);
  const timer = useRef(null);
  const fetchFor = (terms) => {
    setLoading(true);
    const q = terms ? `?discount=${terms.discount}&advance=${terms.advance}&days=${terms.days}&extras=${terms.extras}` : "";
    api(`/api/deals/${deal.id}/insights${q}`).then((r) => { setX(r); if (!terms) setT(r.whatif.terms); }).finally(() => setLoading(false));
  };
  useEffect(() => fetchFor(null), [deal.id]);
  const change = (k) => (v) => {
    const next = { ...t, [k]: v };
    setT(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => fetchFor(next), 250);
  };
  if (!x || !t) return <div className="grid gap-6 lg:grid-cols-2"><div className="skeleton h-96" /><div className="skeleton h-96" /></div>;
  const w = x.whatif, card = x.card, mem = x.memory, price = x.price, credit = x.credit;
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <Card className={`p-6 transition-opacity ${loading ? "opacity-70" : ""}`}>
        <div className="label">Try an offer before you make it</div>
        <h3 className="mt-1 text-2xl font-semibold">What if we offer {t.discount}% off?</h3>
        <div className="mt-5 grid gap-6 md:grid-cols-[1fr_190px]">
          <div className="space-y-4">
            <Range label="Discount" value={t.discount} min={0} max={20} step={0.5} unit="%" onChange={change("discount")} />
            <Range label="Advance" value={t.advance} min={0} max={50} step={5} unit="%" onChange={change("advance")} />
            <Range label="Days to pay" value={t.days} min={15} max={90} step={15} unit=" d" onChange={change("days")} />
            <Range label="Free extras" value={t.extras} min={0} max={Math.round(deal.list_value * 0.03 / 500) * 500} step={500} unit="" onChange={change("extras")} />
          </div>
          <div className="flex flex-col items-center justify-center rounded-2xl bg-paper p-4">
            <HealthDial color={w.color} />
            <ul className="mt-2 space-y-1 text-center text-[11px] text-ink-soft">{w.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
        </div>
        <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
          {[["Margin", `${w.margin.toFixed(1)}%`], ["Profit", short(w.profit)], ["Cost of waiting", short(w.waiting_cost)], ["Unpaid after advance", short(w.unpaid)]].map(([k, v]) => (
            <div key={k} className="rounded-xl bg-paper px-3 py-2.5"><div className="text-[11px] text-ink-mute">{k}</div><div className="text-lg font-semibold">{v}</div></div>
          ))}
        </div>
        {w.closest && <div className="mt-4 rounded-xl border border-gold-100 bg-gold-50 px-4 py-3 text-sm">The closest offer inside the rules: <b>{terms({ discount_percent: w.closest.discount_percent, advance_percent: w.closest.advance_percent, payment_days: w.closest.payment_days, freebies_cost: w.closest.freebies_cost })}</b>, margin {w.closest_margin?.toFixed(1)}%.</div>}
        <div className="mt-6"><div className="mb-1 text-sm font-semibold">Margin at every discount (with this advance and payment period)</div><MarginCurve curve={w.curve} discount={t.discount} /></div>
      </Card>

      <div className="space-y-6">
        <Card className="p-5">
          <div className="flex items-center gap-2"><Brain className="h-4 w-4 text-pine-700" /><h3 className="text-lg font-semibold">What the models say</h3></div>
          <div className="mt-3 space-y-3 text-sm">
            {price ? <div className="rounded-xl bg-paper p-3">
              <div className="flex items-center justify-between"><span className="font-medium">Chance this offer wins</span><span className="font-display text-xl font-semibold">{pct(price.current?.p_win)}</span></div>
              {price.suggestion && <p className="mt-1 text-xs text-ink-soft">Best expected profit: {price.suggestion.discount}% off, {price.suggestion.advance}% advance, {price.suggestion.days} days (wins {pct(price.suggestion.p_win)}, expected profit {short(price.suggestion.expected_profit)} vs {short(price.current?.expected_profit)} now).</p>}
              {price.current && !price.current.in_range && <p className="mt-1 text-xs text-warn">These terms are outside what the model learned from, so treat this as a rough guess.</p>}
            </div> : <NoAdvice title="Chance this offer wins" why={x.notes?.price} />}
            {credit ? <div className="rounded-xl bg-paper p-3">
              <div className="flex items-center justify-between"><span className="font-medium">Chance of late payment</span><span className="flex items-center gap-2"><Badge tone={colorTone({ low: "green", medium: "yellow", high: "red" }[credit.band])}>{credit.band}</Badge><span className="font-display text-xl font-semibold">{pct(credit.p_late)}</span></span></div>
              <ul className="mt-1 list-disc pl-4 text-xs text-ink-soft">{credit.reasons.slice(0, 3).map((r) => <li key={r}>{r}</li>)}</ul>
            </div> : <NoAdvice title="Chance of late payment" why={x.notes?.credit} />}
            {x.unusual ? <div className="rounded-xl bg-paper p-3">
              <div className="flex items-center justify-between"><span className="font-medium">Does this deal look unusual?</span><Badge tone={x.unusual.flagged ? "warn" : "go"}>{x.unusual.flagged ? "worth a look" : "looks normal"}</Badge></div>
              {x.unusual.why && <p className="mt-1 text-xs text-ink-soft">{x.unusual.why}</p>}
            </div> : <NoAdvice title="Does this deal look unusual?" why={x.notes?.unusual} />}
          </div>
        </Card>
        {card && (
          <Card className="p-5">
            <div className="flex items-center gap-2"><Users className="h-4 w-4 text-pine-700" /><h3 className="text-lg font-semibold">{card.customer.name}</h3></div>
            <p className="text-xs text-ink-mute">{card.customer.sector} · {card.customer.size} · {card.customer.city} · {card.customer.years_in_business} years in business · risk {card.customer.risk_level}</p>
            <div className="mt-3 grid grid-cols-3 gap-2 text-center">
              {[["Won / lost", `${card.won} / ${card.lost}`], ["Usual discount", card.avg_discount == null ? "none yet" : `${card.avg_discount.toFixed(1)}%`], ["Pays late by", card.avg_days_late == null ? "none yet" : `${Math.round(card.avg_days_late)} d`]].map(([k, v]) => <div key={k} className="rounded-xl bg-paper p-2"><div className="text-[11px] text-ink-mute">{k}</div><div className="font-semibold">{v}</div></div>)}
            </div>
            {card.unpaid?.length > 0 && <p className="mt-3 text-xs text-ink-soft">Still owes {rupees(card.unpaid.reduce((s, u) => s + u.balance, 0))} on {card.unpaid.length} earlier deal{card.unpaid.length > 1 ? "s" : ""}.</p>}
            {card.price_memory?.length > 0 && <div className="mt-3"><div className="text-xs font-medium text-ink-soft">Last prices for {card.product.name}</div><ul className="mt-1 space-y-0.5 text-xs text-ink-mute">{card.price_memory.slice(0, 3).map((p) => <li key={p.deal_id}>{p.created}: {p.qty} at {p.discount_percent}% off ({rupees(p.net_unit_price)} each)</li>)}</ul></div>}
          </Card>
        )}
        {mem?.profile && (
          <Card className="p-5">
            <div className="flex items-center gap-2"><History className="h-4 w-4 text-pine-700" /><h3 className="text-lg font-semibold">How they negotiated before</h3></div>
            <p className="mt-1 text-sm text-ink-soft">{mem.profile.n} earlier negotiations, {pct(mem.profile.win_rate)} closed, about {mem.profile.rounds?.toFixed(1)} rounds each. They usually settle between {mem.profile.settle_low}% and {mem.profile.settle_high}% off{mem.lever ? `, and what closes it is ${mem.lever}` : ""}.</p>
            {mem.similar?.length > 0 && <ul className="mt-2 space-y-1 text-xs text-ink-mute">{mem.similar.map((s) => <li key={s.day + s.note}>{s.day}: {s.note}</li>)}</ul>}
            <p className="mt-2 text-[11px] text-ink-mute">Meera is briefed with this memory before she negotiates.</p>
          </Card>
        )}
      </div>
    </div>
  );
}

function BuyerPrep({ deal, user }) {
  const p = deal.private || {};
  const need = Math.max(0, 1 - ((p.budget || 0) - (p.one_time_fees || 0)) / deal.list_value);
  const tools = [
    { to: "/app/quotes", icon: FileSearch, title: "Read vendor quotations", text: "Upload PDFs or photos; hidden fees are found and the real totals compared." },
    { to: "/app/vendors", icon: Store, title: "Compare vendors", text: "Let Rohan negotiate with several vendors at once and pick the cheapest safe one." },
    { to: "/app/contracts", icon: FileText, title: "Check the contract", text: "Find risky clauses before you sign: open-ended charges, payment terms, penalties." },
  ].filter((x) => (ROLE_NAV[user.role] || []).includes(x.to.split("/")[2])); // only the pages this person's role opens
  return (
    <div className={`grid gap-6 ${tools.length ? "lg:grid-cols-[1fr_1.2fr]" : "max-w-xl"}`}>
      <Card className="p-6">
        <div className="flex items-center gap-2"><Lock className="h-4 w-4 text-gold-600" /><span className="label">Only your side sees this</span></div>
        <h3 className="mt-2 text-2xl font-semibold">Your limits for this purchase</h3>
        <dl className="mt-4 space-y-3 text-sm">
          {[["Order at list price", rupees(deal.list_value)], ["Your budget", rupees(p.budget)], ["One-time fees", rupees(p.one_time_fees)], ["Vendor risk", p.vendor_risk]].map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-ink-mute">{k}</dt><dd className="font-medium capitalize tabular-nums">{v}</dd></div>)}
        </dl>
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-5 rounded-2xl bg-pine-800 p-5 text-white">
          <div className="text-sm text-pine-100">To stay inside your budget you need at least</div>
          <div className="font-display text-4xl font-semibold text-gold-300">{(need * 100).toFixed(1)}% off</div>
          <div className="mt-1 text-xs text-pine-200">counting the one-time fees. Rohan also keeps payment at 45 days or more and the advance at 20% or less (rules B1, B3, B4).</div>
        </motion.div>
      </Card>
      {tools.length > 0 && (
        <div className="space-y-4">
          <div className="label">Before you negotiate</div>
          {tools.map((x, i) => (
            <motion.div key={x.to} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.08 }}>
              <Link to={x.to} className="card flex items-start gap-4 p-5 transition hover:border-pine-200 hover:shadow-lift">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-pine-50 text-pine-700"><x.icon className="h-5 w-5" /></span>
                <span><span className="block font-semibold">{x.title}</span><span className="text-sm text-ink-soft">{x.text}</span></span>
              </Link>
            </motion.div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Prepare({ deal, user }) {
  return user.side === "seller" ? <SellerPrep deal={deal} /> : <BuyerPrep deal={deal} user={user} />;
}
