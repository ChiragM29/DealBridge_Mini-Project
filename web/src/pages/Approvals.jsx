// Step 3 for managers: every deal waiting for this person's decision, with the explanation, in one list.
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, ExternalLink, ShieldCheck, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Card, Empty, HealthDial, useToast } from "../components/ui";
import { api, short, terms } from "../lib";

export default function Approvals() {
  const { user, lang } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState("");
  const load = () => api(`/api/approvals?lang=${lang}`).then(setRows).catch((e) => { toast(e.message, "stop"); setRows([]); });
  useEffect(() => { load(); }, [lang]);

  const decide = async (d, approve) => {
    setBusy(`${d.id}${approve}`);
    try {
      const r = await api(`/api/deals/${d.id}/decide`, { method: "POST", body: { approve } });
      toast(r.ok ? `Deal ${d.id} ${approve ? "approved" : "rejected"}.` : "The deal changed meanwhile.", r.ok ? "pine" : "stop");
      load();
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };

  return (
    <div className="mx-auto max-w-5xl">
      <div className="label">Step 3 · Approve</div>
      <h1 className="mt-1 text-4xl font-semibold">Approvals</h1>
      <p className="mt-1 text-ink-soft">{user.side === "seller" ? "Deals the seller's rules allow but flag as risky, and borderline offers during the talks." : "Purchases the buyer's rules allow but flag as risky."} You decide; everything else is approved automatically.</p>
      <div className="mt-6 space-y-4">
        {rows === null && [0, 1].map((i) => <div key={i} className="skeleton h-48" />)}
        {rows && rows.length === 0 && <Empty icon={ShieldCheck} title="Nothing is waiting for you.">When a deal needs a decision it appears here and in your morning digest.</Empty>}
        <AnimatePresence>
          {(rows || []).map((d) => {
            const offer = d.pending ? d.pending.offer : d.final_offer;
            const text = d.pending ? d.pending.explanation : d.explanation;
            return (
              <motion.div key={d.id} layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 40 }}>
                <Card className="grid gap-5 p-6 md:grid-cols-[180px_1fr]">
                  <HealthDial color={d.pending ? "yellow" : d.approval?.color} size={170} />
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div><div className="text-xs font-semibold text-ink-mute">DEAL {d.id} · {d.pending ? "borderline offer during the talks" : "agreed deal"}</div><h2 className="text-2xl font-semibold">{d.qty} × {d.product}</h2><div className="text-sm text-ink-mute">{d.customer} · list {short(d.list_value)}</div></div>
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
