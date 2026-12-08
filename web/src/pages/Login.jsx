// Log in: pick one of the twelve demo people (six in each company) with one click, or use a username and password.
import { motion } from "framer-motion";
import { ArrowRight, KeyRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { Logo } from "../components/Shell";
import { Avatar, Button, Field } from "../components/ui";
import { api } from "../lib";

// In the order a deal travels through each company: the need, the negotiation, the sign-offs, then the paperwork and the money.
const ROLES = {
  requester: { order: 1, does: "Raises a purchase requisition: what the department needs, how many, the budget and why.", tint: "bg-pine-200 text-pine-900", tag: "Full flow starts here" },
  purchase_manager: { order: 2, does: "Approves requisitions, and signs off any purchase of Rs 2 lakh or more.", tint: "bg-pine-400 text-white" },
  procurement_officer: { order: 3, does: "Turns an approved requisition into a purchase request, reads vendor quotations and lets her AI (Rohan) bargain, or bargains herself.", tint: "bg-pine-700 text-gold-100", tag: "Quick demo starts here" },
  finance_head: { order: 4, does: "Decides on borderline purchases and signs any of Rs 15 lakh or more; checks quotations, vendors and contracts.", tint: "bg-pine-800 text-white" },
  stores: { order: 5, does: "Receives the goods against the purchase order and records the goods received note (GRN).", tint: "bg-paper-deep text-pine-800" },
  accounts_payable: { order: 6, does: "Matches the order, the goods received and the invoice (three-way match), then releases the payment.", tint: "bg-pine-50 text-pine-800" },
  salesperson: { order: 1, does: "Answers the request. Her AI (Meera) sells inside the company rules; she can take over at any moment.", tint: "bg-gold-400 text-pine-900" },
  sales_manager: { order: 2, does: "Decides on borderline deals and watches the sales dashboard, cash forecast and audit log.", tint: "bg-ink text-white" },
  credit_controller: { order: 3, does: "Signs off long credit to medium- or high-risk customers, with the credit-risk model's advice.", tint: "bg-gold-100 text-pine-900" },
  legal_manager: { order: 4, does: "Reviews the contract of any deal of Rs 10 lakh or more, with the contract checker.", tint: "bg-ink-soft text-white" },
  director: { order: 5, does: "Signs deals of Rs 25 lakh or more and any discount of 10% or more.", tint: "bg-gold-600 text-white" },
  accounts_receivable: { order: 6, does: "Issues the GST tax invoice, follows up the payment and confirms when the money arrives.", tint: "bg-gold-50 text-gold-600" },
};
const COMPANIES = [
  { side: "buyer", title: "The buying company", sub: "One of the customers in the demo data: the need, the purchase and the payment." },
  { side: "seller", title: "The selling company: Sahyadri Systems", sub: "A fictional IT hardware reseller in Bengaluru: the sale, the approvals and the invoice." },
];

export default function Login() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [people, setPeople] = useState(null);
  const [busy, setBusy] = useState("");
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  useEffect(() => { api("/api/demo-users").then(setPeople).catch(() => setPeople([])); }, []);
  const enter = (u) => { setUser(u); navigate("/app"); };

  const demo = async (username) => {
    setBusy(username); setError("");
    try { enter(await api("/api/demo-login", { method: "POST", body: { username } })); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  const submit = async (e) => {
    e.preventDefault(); setBusy("form"); setError("");
    try { enter(await api("/api/login", { method: "POST", body: form })); } catch (err) { setError(err.message); } finally { setBusy(""); }
  };

  const sorted = (people || []).slice().sort((a, b) => (ROLES[a.role]?.order || 9) - (ROLES[b.role]?.order || 9));
  const card = (p) => (
    <motion.button key={p.username} variants={{ hidden: { opacity: 0, y: 16 }, show: { opacity: 1, y: 0 } }} whileHover={{ y: -4 }} whileTap={{ scale: 0.98 }}
      onClick={() => demo(p.username)} disabled={!!busy} className="card group flex items-start gap-4 p-5 text-left transition hover:border-pine-200 hover:shadow-lift">
      <Avatar name={p.name} tint={ROLES[p.role]?.tint} size="h-12 w-12" />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <div><div className="font-display text-xl font-semibold">{p.name}</div><div className="text-sm text-ink-mute">{p.label}</div></div>
          {ROLES[p.role]?.tag && <span className="shrink-0 text-right text-[11px] font-semibold text-gold-600">{ROLES[p.role].tag}</span>}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">{ROLES[p.role]?.does}</p>
        <div className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-pine-700">{busy === p.username ? "Opening..." : `Continue as ${p.name.split(" ")[0]}`} <ArrowRight className="h-4 w-4 transition group-hover:translate-x-1" /></div>
      </div>
    </motion.button>
  );
  return (
    <div className="grain flex min-h-screen flex-col">
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-5 py-5">
        <Link to="/"><Logo /></Link>
        <Link to="/how" className="text-sm text-ink-soft hover:text-ink">How it works</Link>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-5 pb-16 pt-6">
        <h1 className="text-4xl font-semibold">Who are you today?</h1>
        <p className="mt-2 max-w-2xl text-ink-soft">Pick a person to see DealBridge through their eyes. Each company has six people, and each does their own part of the deal. On two devices, log in as a buyer on one and a seller on the other. Everything here is demo data.</p>
        {people === null && <div className="mt-8 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="skeleton h-36" />)}</div>}
        {COMPANIES.map((c) => {
          const members = sorted.filter((p) => p.side === c.side);
          if (!members.length) return null;
          return (
            <section key={c.side} className="mt-8">
              <h2 className="text-2xl font-semibold">{c.title}</h2>
              <p className="text-sm text-ink-mute">{c.sub}</p>
              <motion.div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06 } } }}>
                {members.map(card)}
              </motion.div>
            </section>
          );
        })}
        {people && people.length === 0 && <p className="mt-6 text-sm text-ink-mute">Demo logins are switched off on this server. Use your username and password.</p>}

        <div className="mt-10">
          <button onClick={() => setShowForm(!showForm)} className="inline-flex items-center gap-2 text-sm font-medium text-ink-soft hover:text-ink"><KeyRound className="h-4 w-4" /> Log in with a username and password</button>
          {(showForm || (people && people.length === 0)) && (
            <motion.form initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} onSubmit={submit} className="card mt-4 grid max-w-md gap-4 p-6">
              <Field label="Username"><input className="input" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
              <Field label="Password"><input className="input" type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
              <Button type="submit" loading={busy === "form"}>Log in</Button>
            </motion.form>
          )}
          {error && <p className="mt-3 text-sm text-stop">{error}</p>}
        </div>
      </main>
    </div>
  );
}
