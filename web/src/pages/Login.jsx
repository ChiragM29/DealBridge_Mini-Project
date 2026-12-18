// Log in with your company's login (one of the five selling or the five buying companies: one username for the whole company, which then
// switches between its roles on the top bar), or with the username and password the company's administrator gave you. In practice mode only (python serve_web.py --demo,
// for rehearsing a presentation) the twelve starting accounts can also log in with one click.
import { motion } from "framer-motion";
import { ArrowRight, Eye, EyeOff, GraduationCap, KeyRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { companyName, useAuth } from "../auth";
import { Logo } from "../components/Shell";
import { Avatar, Button, Field } from "../components/ui";
import { api } from "../lib";

// In the order a deal travels through each company: the need, the negotiation, the sign-offs, then the paperwork and the money.
const ROLES = {
  requester: { order: 1, does: "Raises a purchase requisition: what the department needs, how many, the budget and why.", tint: "bg-pine-200 text-pine-900", tag: "Full flow starts here" },
  purchase_manager: { order: 2, does: "Approves requisitions and signs off the larger purchases.", tint: "bg-pine-400 text-white" },
  procurement_officer: { order: 3, does: "Turns an approved requisition into a purchase request, reads vendor quotations and lets the AI (Rohan) bargain, or bargains in person.", tint: "bg-pine-700 text-gold-100", tag: "Quick start here" },
  finance_head: { order: 4, does: "Decides on borderline purchases and signs the biggest; checks quotations, vendors and contracts. The first administrator.", tint: "bg-pine-800 text-white" },
  stores: { order: 5, does: "Receives the goods against the purchase order and records the goods received note (GRN).", tint: "bg-paper-deep text-pine-800" },
  accounts_payable: { order: 6, does: "Matches the order, the goods received and the invoice (three-way match), then releases the payment.", tint: "bg-pine-50 text-pine-800" },
  salesperson: { order: 1, does: "Answers the request. The AI (Meera) sells inside the company rules; the salesperson can take over at any moment.", tint: "bg-gold-400 text-pine-900" },
  sales_manager: { order: 2, does: "Decides on borderline deals and watches the sales dashboard, cash forecast and audit log.", tint: "bg-ink text-white" },
  credit_controller: { order: 3, does: "Signs off long credit to medium- or high-risk customers, with the credit-risk model's advice.", tint: "bg-gold-100 text-pine-900" },
  legal_manager: { order: 4, does: "Reviews the contract of the larger deals, with the contract checker.", tint: "bg-ink-soft text-white" },
  director: { order: 5, does: "Signs the largest deals and the biggest discounts. The first administrator.", tint: "bg-gold-600 text-white" },
  accounts_receivable: { order: 6, does: "Issues the GST tax invoice, follows up the payment and confirms when the money arrives.", tint: "bg-gold-50 text-gold-600" },
};
const SELLER_ROLES = ["salesperson", "sales_manager", "credit_controller", "legal_manager", "director", "accounts_receivable"];
const roleLabel = (role) => role.split("_").map((w) => w[0].toUpperCase() + w.slice(1)).join(" "); // as auth.ROLE_LABEL: Sales Manager
const SIDE_WORD = { buyer: "Buyer", seller: "Seller" };
const SIDES = [
  { side: "buyer", what: "the buying company", sub: "The need, the purchase and the payment." },
  { side: "seller", what: "the selling company", sub: "The sale, the sign-offs and the invoice." },
];

export default function Login() {
  const { setUser, health } = useAuth();
  const navigate = useNavigate();
  const [people, setPeople] = useState(null);
  const [busy, setBusy] = useState("");
  const [form, setForm] = useState({ username: "", password: "" });
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(false); // the last try had a wrong password
  const [caps, setCaps] = useState(false);
  const [numOff, setNumOff] = useState(false);
  const [side, setSide] = useState(null); // which side's company login was picked: its companies are then listed
  const passwordBox = useRef(null);
  const buyers = health?.companies?.buyers?.length ? health.companies.buyers : [{ username: "buyer", name: companyName(health, "buyer") }];
  const sellers = health?.companies?.sellers?.length ? health.companies.sellers : [{ username: "seller", name: companyName(health, "seller") }];
  const firms = { buyer: buyers, seller: sellers };
  const FIRMS_WORD = { buyer: "buying companies", seller: "selling companies" };
  const pick = (username) => { setForm((f) => ({ ...f, username })); setError(""); passwordBox.current?.focus(); };
  const typed = form.username.trim().toLowerCase();
  const shownSide = side || (sellers.some((b) => b.username === typed) ? "seller" : buyers.some((b) => b.username === typed) ? "buyer" : null);

  useEffect(() => { api("/api/demo-users").then(setPeople).catch(() => setPeople([])); }, []);
  const enter = (u) => { setUser(u); navigate(u.must_change ? "/app/account" : "/app"); };

  const practice = async (username) => {
    setBusy(username); setError("");
    try { enter(await api("/api/demo-login", { method: "POST", body: { username } })); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  const submit = async (e) => {
    e.preventDefault(); setBusy("form"); setError(""); setRetry(false);
    try { enter(await api("/api/login", { method: "POST", body: form })); } catch (err) {
      setError(err.message);
      if (err.status === 401) { // empty the box, so the next try is typed fresh (not added to a password the browser filled in)
        setRetry(true); setForm((f) => ({ ...f, password: "" })); passwordBox.current?.focus();
      }
    } finally { setBusy(""); }
  };
  // Caps Lock on, or Num Lock off while the number pad is used: either turns the right password into a wrong one without showing it.
  const watchKeys = (e) => {
    if (e.getModifierState) setCaps(e.getModifierState("CapsLock"));
    if (/^Numpad\d$/.test(e.code)) setNumOff(!/^\d$/.test(e.key));
  };

  const sorted = (people || []).slice().sort((a, b) => (ROLES[a.role]?.order || 9) - (ROLES[b.role]?.order || 9));
  const roleList = (side) => Object.entries(ROLES).filter(([r]) => SELLER_ROLES.includes(r) === (side === "seller")).sort((a, b) => a[1].order - b[1].order);
  const card = (p) => (
    <motion.button key={p.username} variants={{ hidden: { opacity: 0, y: 16 }, show: { opacity: 1, y: 0 } }} whileHover={{ y: -4 }} whileTap={{ scale: 0.98 }}
      onClick={() => practice(p.username)} disabled={!!busy} className="card group flex items-start gap-4 p-5 text-left transition hover:border-pine-200 hover:shadow-lift">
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
        <div className="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:items-start">
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}>
            <h1 className="text-4xl font-semibold">Log in to DealBridge</h1>
            <p className="mt-2 text-ink-soft">For {sellers.length > 1 ? `${sellers.length} selling companies` : companyName(health, "seller")} and {buyers.length > 1 ? `${buyers.length} buying companies` : companyName(health, "buyer").replace(/^The b/, "the b")}. Pick your company, or use the username and password your company's administrator gave you.</p>
            <form onSubmit={submit} className="card mt-6 grid gap-4 p-6">
              <div>
                <div className="label">Log in for</div>
                <div className="mt-1.5 grid grid-cols-2 gap-1 rounded-xl bg-pine-50 p-1" role="group" aria-label="Log in for">
                  {["buyer", "seller"].map((s) => {
                    const on = shownSide === s;
                    return (
                      <button type="button" key={s} aria-pressed={on}
                        onClick={() => { setSide(s); if (firms[s].length === 1) pick(firms[s][0].username); else if (!firms[s].some((b) => b.username === typed)) { setForm((f) => ({ ...f, username: "" })); setError(""); } }}
                        className={`rounded-lg px-3 py-2 text-left transition ${on ? "bg-white shadow-sm ring-1 ring-pine-200" : "hover:bg-white/60"}`}>
                        <div className={`text-sm font-semibold ${on ? "text-pine-800" : "text-ink-soft"}`}>{SIDE_WORD[s]}</div>
                        <div className="truncate text-xs text-ink-mute">{firms[s].length > 1 ? `${firms[s].length} ${FIRMS_WORD[s]}` : firms[s][0].name}</div>
                      </button>
                    );
                  })}
                </div>
                {shownSide && firms[shownSide].length > 1 && (
                  <div className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2" role="group" aria-label={shownSide === "buyer" ? "Your buying company" : "Your selling company"}>
                    {firms[shownSide].map((b) => {
                      const on = typed === b.username;
                      return (
                        <button type="button" key={b.username} aria-pressed={on} onClick={() => pick(b.username)}
                          className={`rounded-lg border px-3 py-1.5 text-left text-sm transition ${on ? "border-pine-400 bg-pine-50 font-semibold text-pine-800" : "border-paper-line text-ink-soft hover:border-pine-200"}`}>
                          {b.name}
                        </button>
                      );
                    })}
                  </div>
                )}
                <p className="mt-1.5 text-xs leading-relaxed text-ink-mute">Pick your company and type its password. Inside, switch between your company's roles from the top bar. Staff with their own account type their own username.</p>
              </div>
              <Field label="Username"><input className="input" autoComplete="username" autoCapitalize="none" spellCheck="false" value={form.username} onChange={(e) => { const v = e.target.value; setForm((f) => ({ ...f, username: v })); }} required /></Field>
              <Field label="Password">
                <div className="relative">
                  <input ref={passwordBox} className="input pr-10" type={show ? "text" : "password"} autoComplete="current-password" value={form.password}
                    onChange={(e) => { const v = e.target.value; setForm((f) => ({ ...f, password: v })); }} onKeyDown={watchKeys} onKeyUp={watchKeys} required />
                  <button type="button" onClick={() => setShow(!show)} className="absolute inset-y-0 right-0 flex items-center px-3 text-ink-mute hover:text-ink" title={show ? "Hide the password" : "Show the password"}>
                    {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {(caps || numOff) && (
                  <p className="mt-1.5 text-xs font-medium text-gold-600">
                    {caps && "Caps Lock is on: capital letters make the password wrong. "}{numOff && "Num Lock is off, so the number keys on the right are not typing numbers."}
                  </p>
                )}
              </Field>
              {error && (
                <div className="text-sm text-stop">
                  <p>{error}</p>
                  {retry && <p className="mt-1 text-xs text-ink-soft">The password box is now empty: type the password again yourself (a password your browser saved earlier may be old). Capital letters count, and the eye button shows what you typed.</p>}
                </div>
              )}
              <Button type="submit" loading={busy === "form"}><KeyRound className="h-4 w-4" /> Log in</Button>
              <p className="text-xs leading-relaxed text-ink-mute">Forgot your password? Ask your company's administrator to set a temporary one; you choose your own at your next login.</p>
            </form>
          </motion.div>
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08 }} className="grid gap-4">
            {SIDES.map((c) => (
              <div key={c.side} className="card p-5">
                <div className="label">{c.side === "seller" ? "Sells" : "Buys"}</div>
                <h2 className="mt-1 text-xl font-semibold">{firms[c.side].length > 1 ? `${firms[c.side].length} ${FIRMS_WORD[c.side]}` : companyName(health, c.side)}</h2>
                {firms[c.side].length > 1 && <p className="text-sm text-ink-soft">{firms[c.side].map((b) => b.name).join(", ")}. Each sees only its own {c.side === "buyer" ? "purchases" : "sales"}.</p>}
                <p className="text-sm text-ink-mute">{c.sub}</p>
                <ol className="mt-3 grid gap-1.5 text-sm">
                  {roleList(c.side).map(([role, r]) => (
                    <li key={role} className="flex gap-2"><span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-pine-50 text-[11px] font-semibold text-pine-700">{r.order}</span>
                      <span className="text-ink-soft"><b className="font-semibold text-ink">{roleLabel(role)}:</b> {r.does}</span></li>
                  ))}
                </ol>
              </div>
            ))}
          </motion.div>
        </div>

        {sorted.length > 0 && (
          <section className="mt-12 border-t border-paper-line pt-8">
            <div className="flex items-center gap-2 text-gold-600"><GraduationCap className="h-5 w-5" /><span className="text-sm font-semibold">Practice mode</span></div>
            <h2 className="mt-1 text-2xl font-semibold">One click for the starting accounts</h2>
            <p className="max-w-2xl text-sm text-ink-mute">This server was started for rehearsing (python serve_web.py --demo). On two devices, log in as a buyer on one and a seller on the other.</p>
            {SIDES.map((c) => {
              const members = sorted.filter((p) => p.side === c.side);
              if (!members.length) return null;
              return (
                <div key={c.side} className="mt-6">
                  <h3 className="text-lg font-semibold">{companyName(health, c.side)}</h3>
                  <motion.div className="mt-3 grid gap-4 md:grid-cols-2 xl:grid-cols-3" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06 } } }}>
                    {members.map(card)}
                  </motion.div>
                </div>
              );
            })}
          </section>
        )}
      </main>
    </div>
  );
}
