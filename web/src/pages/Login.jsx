// Log in: pick one of the four demo people with one click, or use a username and password.
import { motion } from "framer-motion";
import { ArrowRight, KeyRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { Logo } from "../components/Shell";
import { Avatar, Button, Field } from "../components/ui";
import { api } from "../lib";

// In the order a deal travels: the buyer starts it, the seller answers, the managers approve.
const ROLES = {
  procurement_officer: { order: 1, does: "Sends a purchase request, reads vendor quotations and lets her AI (Rohan) bargain, or bargains herself.", tint: "bg-pine-700 text-gold-100" },
  salesperson: { order: 2, does: "Answers the request. Her AI (Meera) sells inside the company rules; she can take over at any moment.", tint: "bg-gold-400 text-pine-900" },
  sales_manager: { order: 3, does: "Approves the seller's risky deals and watches the sales dashboard, cash forecast and audit log.", tint: "bg-ink text-white" },
  finance_head: { order: 4, does: "Approves the buyer's risky purchases and checks quotations, vendors and contracts.", tint: "bg-pine-400 text-white" },
};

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
  return (
    <div className="grain flex min-h-screen flex-col">
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-5 py-5">
        <Link to="/"><Logo /></Link>
        <Link to="/how" className="text-sm text-ink-soft hover:text-ink">How it works</Link>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-5 pb-16 pt-6">
        <h1 className="text-4xl font-semibold">Who are you today?</h1>
        <p className="mt-2 max-w-2xl text-ink-soft">Pick a person to see DealBridge through their eyes. A deal usually starts with Priya on the buyer side. Everything here is demo data.</p>
        <motion.div className="mt-8 grid gap-4 md:grid-cols-2" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.08 } } }}>
          {people === null && [0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-36" />)}
          {sorted.map((p) => (
            <motion.button key={p.username} variants={{ hidden: { opacity: 0, y: 16 }, show: { opacity: 1, y: 0 } }} whileHover={{ y: -4 }} whileTap={{ scale: 0.98 }}
              onClick={() => demo(p.username)} disabled={!!busy} className="card group flex items-start gap-4 p-5 text-left transition hover:border-pine-200 hover:shadow-lift">
              <Avatar name={p.name} tint={ROLES[p.role]?.tint} size="h-12 w-12" />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <div><div className="font-display text-xl font-semibold">{p.name}</div><div className="text-sm text-ink-mute">{p.label} · {p.side === "seller" ? "seller side" : "buyer side"}</div></div>
                  <span className="text-xs font-semibold text-gold-600">{ROLES[p.role]?.order === 1 ? "Start here" : ""}</span>
                </div>
                <p className="mt-2 text-sm leading-relaxed text-ink-soft">{ROLES[p.role]?.does}</p>
                <div className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-pine-700">{busy === p.username ? "Opening..." : `Continue as ${p.name.split(" ")[0]}`} <ArrowRight className="h-4 w-4 transition group-hover:translate-x-1" /></div>
              </div>
            </motion.button>
          ))}
        </motion.div>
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
