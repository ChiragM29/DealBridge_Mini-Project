// Step 3: everything waiting for this person, in one list. Managers decide on borderline deals (with the explanation); the people in
// each company's approval chain sign off agreed deals; Stores, Accounts Payable and Accounts Receivable do their step of the paperwork;
// the Purchase Manager and the Finance Head approve requisitions. It refreshes itself, so work done on another device shows up.
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, ClipboardList, ExternalLink, FileCheck2, Handshake, PenLine, ShieldCheck, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Card, Empty, HealthDial, useToast } from "../components/ui";
import { api, MANAGERS, short, terms } from "../lib";

const ACTION = { invoice: "Issue the tax invoice", goods_received: "Record the goods received", payment_released: "Match and release the payment", payment_received: "Confirm the payment arrived" };
const KIND = {
  signoff: { icon: PenLine, tone: "warn", label: "Sign-off" },
  fulfil: { icon: FileCheck2, tone: "pine", label: "Order step" },
  requisition: { icon: ClipboardList, tone: "gold", label: "Requisition" },
  order: { icon: Handshake, tone: "go", label: "Ready to order" },
  accept: { icon: Handshake, tone: "gold", label: "Purchase request" },
};

function Task({ t, done }) {
  const toast = useToast();
  const navigate = useNavigate();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const run = async (key, fn, ok) => {
    setBusy(key);
    try { await fn(); toast(ok); done(); } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };
  const k = KIND[t.kind];
  const Icon = k.icon;
  const link = t.deal_id ? `/app/deals/${t.deal_id}` : "/app/requisitions";
  return (
    <motion.div layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 40 }}>
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-pine-50 text-pine-700"><Icon className="h-5 w-5" /></span>
            <div>
              <div className="flex items-center gap-2"><Badge tone={k.tone}>{k.label}</Badge>{t.rule && <span className="text-xs text-ink-mute">{t.rule}</span>}</div>
              <h2 className="mt-1 text-xl font-semibold">{t.what}</h2>
              <div className="text-sm text-ink-mute">{t.title}</div>
              {t.detail && <p className="mt-1 text-sm text-ink-soft">{t.detail}</p>}
            </div>
          </div>
          <Link to={link} className="inline-flex items-center gap-1 text-sm text-pine-700 hover:underline">Open <ExternalLink className="h-3.5 w-3.5" /></Link>
        </div>
        {(t.kind === "signoff" || t.kind === "requisition" || t.kind === "fulfil") && (
          <div className="mt-4 flex flex-col gap-2 md:flex-row">
            <input className="input flex-1" placeholder={t.kind === "fulfil" ? "A note (optional)" : "A note with your decision (optional)"} value={note} onChange={(e) => setNote(e.target.value)} />
            {t.kind === "signoff" && <>
              <Button onClick={() => run("yes", () => api(`/api/deals/${t.deal_id}/signoff`, { method: "POST", body: { approve: true, note } }), "Signed off.")} loading={busy === "yes"}><PenLine className="h-4 w-4" /> Sign off</Button>
              <Button variant="danger" onClick={() => run("no", () => api(`/api/deals/${t.deal_id}/signoff`, { method: "POST", body: { approve: false, note } }), "Refused.")} loading={busy === "no"}><XCircle className="h-4 w-4" /> Refuse</Button>
            </>}
            {t.kind === "requisition" && <>
              <Button onClick={() => run("yes", () => api(`/api/requisitions/${t.requisition_id}/decide`, { method: "POST", body: { approve: true, note } }), "Requisition approved.")} loading={busy === "yes"}><CheckCircle2 className="h-4 w-4" /> Approve</Button>
              <Button variant="danger" onClick={() => run("no", () => api(`/api/requisitions/${t.requisition_id}/decide`, { method: "POST", body: { approve: false, note } }), "Requisition rejected.")} loading={busy === "no"}><XCircle className="h-4 w-4" /> Reject</Button>
            </>}
            {t.kind === "fulfil" && <Button onClick={() => run("do", () => api(`/api/deals/${t.deal_id}/fulfil`, { method: "POST", body: { step: t.step, note } }), "Done.")} loading={busy === "do"}><CheckCircle2 className="h-4 w-4" /> {ACTION[t.step]}</Button>}
          </div>
        )}
        {t.kind === "accept" && (
          <div className="mt-4 flex flex-col gap-2 md:flex-row">
            <input className="input flex-1" placeholder="A note with your answer (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
            <Button onClick={() => run("yes", () => api(`/api/deals/${t.deal_id}/respond`, { method: "POST", body: { accept: true, note } }), "Accepted.")} loading={busy === "yes"}><CheckCircle2 className="h-4 w-4" /> Accept</Button>
            <Button variant="danger" onClick={() => run("no", () => api(`/api/deals/${t.deal_id}/respond`, { method: "POST", body: { accept: false, note } }), "Declined.")} loading={busy === "no"}><XCircle className="h-4 w-4" /> Decline</Button>
          </div>
        )}
        {t.kind === "order" && <div className="mt-4"><Button onClick={() => navigate(`/app/deals?new=1&req=${t.requisition_id}`)}><Handshake className="h-4 w-4" /> Send the purchase request</Button></div>}
      </Card>
    </motion.div>
  );
}

export default function Approvals() {
  const { user, lang } = useAuth();
  const toast = useToast();
  const isManager = MANAGERS.includes(user.role);
  const [rows, setRows] = useState(isManager ? null : []);
  const [tasks, setTasks] = useState(null);
  const [busy, setBusy] = useState("");
  const load = () => {
    if (isManager) api(`/api/approvals?lang=${lang}`).then(setRows).catch((e) => { toast(e.message, "stop"); setRows([]); });
    api("/api/tasks").then((t) => setTasks(t.filter((x) => x.kind !== "manager"))).catch(() => setTasks([]));
  };
  useEffect(() => {
    load();
    const t = setInterval(load, 8000); // a step done on another device shows up here
    return () => clearInterval(t);
  }, [lang]);

  const decide = async (d, approve) => {
    setBusy(`${d.id}${approve}`);
    try {
      const r = await api(`/api/deals/${d.id}/decide`, { method: "POST", body: { approve } });
      toast(r.ok ? `Deal ${d.id} ${approve ? "approved" : "rejected"}.` : "The deal changed meanwhile.", r.ok ? "pine" : "stop");
      load();
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };

  const nothing = rows && tasks && rows.length === 0 && tasks.length === 0;
  return (
    <div className="mx-auto max-w-5xl">
      <div className="label">Step 3 · Approve</div>
      <h1 className="mt-1 text-4xl font-semibold">Approvals & tasks</h1>
      <p className="mt-1 text-ink-soft">Everything waiting for you as {user.label}. Each company signs deals by its own authority rules, and each department does its own step after the deal.</p>
      <div className="mt-6 space-y-4">
        {(rows === null || tasks === null) && [0, 1].map((i) => <div key={i} className="skeleton h-40" />)}
        {nothing && <Empty icon={ShieldCheck} title="Nothing is waiting for you.">When a deal, a requisition or a step of the paperwork needs you, it appears here and on your Today page.</Empty>}
        <AnimatePresence>
          {(tasks || []).map((t) => <Task key={`${t.kind}${t.deal_id || t.requisition_id}${t.step || ""}`} t={t} done={load} />)}
          {(rows || []).map((d) => {
            const offer = d.pending ? d.pending.offer : d.final_offer;
            const text = d.pending ? d.pending.explanation : d.explanation;
            return (
              <motion.div key={d.id} layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 40 }}>
                <Card className="grid gap-5 p-6 md:grid-cols-[180px_1fr]">
                  <HealthDial color={d.pending ? "yellow" : d.approval?.color} size={170} />
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div><div className="text-xs font-semibold text-ink-mute">DEAL {d.id} · {d.pending ? "borderline offer during the talks" : "agreed deal, borderline for your rules"}</div><h2 className="text-2xl font-semibold">{d.qty} × {d.product}</h2><div className="text-sm text-ink-mute">{d.customer} · list {short(d.list_value)}</div></div>
                      <Link to={`/app/deals/${d.id}`} className="inline-flex items-center gap-1 text-sm text-pine-700 hover:underline">Open the deal <ExternalLink className="h-3.5 w-3.5" /></Link>
                    </div>
                    <div className="mt-3 rounded-xl bg-paper px-4 py-2.5 text-sm"><Badge tone="warn" className="mr-2">{terms(offer)}</Badge></div>
                    {text && <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-ink-soft">{text}</p>}
                    <div className="mt-4 flex gap-2">
                      <Button onClick={() => decide(d, true)} loading={busy === `${d.id}true`}><CheckCircle2 className="h-4 w-4" /> Approve</Button>
                      <Button variant="danger" onClick={() => decide(d, false)} loading={busy === `${d.id}false`}><XCircle className="h-4 w-4" /> {d.pending ? "Decline" : "Reject"}</Button>
                    </div>
                  </div>
                </Card>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </div>
  );
}
