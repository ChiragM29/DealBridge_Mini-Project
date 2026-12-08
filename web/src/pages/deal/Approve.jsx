// Step 3, Approve: a deal that meets every rule is approved automatically; an allowed but risky one waits for the side's manager,
// who reads the explanation (in English, Hindi or Kannada) and decides. With the companies' paperwork on, each company's
// sign-offs by authority follow in order (Credit Controller, Legal Manager, Director; Purchase Manager, Finance Head).
import { motion } from "framer-motion";
import { CheckCircle2, Clock, PenLine, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useState } from "react";
import { useAuth } from "../../auth";
import { Button, Card, HealthDial, useToast } from "../../components/ui";
import { api, terms } from "../../lib";

const MANAGER = { seller: "sales_manager", buyer: "finance_head" };
const MANAGER_NAME = { seller: "Sales Manager", buyer: "Finance Head" };

// The company's sign-off chain for this deal, in order, with the rule that asks for each signature.
function SignOffs({ deal, onDeal }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const sign = async (approve) => {
    setBusy(approve ? "yes" : "no");
    try {
      const r = await api(`/api/deals/${deal.id}/signoff`, { method: "POST", body: { approve, note } });
      if (!r.ok) toast("The deal changed meanwhile. Look again.", "stop");
      else toast(approve ? "Signed off." : "Refused.", approve ? "pine" : "stop");
      onDeal(r.deal);
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };
  if (!deal.signoffs.length) return <p className="mt-4 rounded-xl bg-go/10 px-4 py-2.5 text-sm text-go">No extra signature is needed in your company: the deal is inside everyone's authority.</p>;
  return (
    <div className="mt-5">
      <div className="label">Sign-offs in your company, in order</div>
      <ol className="mt-2 space-y-2">
        {deal.signoffs.map((s) => (
          <li key={s.role} className="flex gap-3 rounded-xl border border-paper-line px-3 py-2.5 text-sm">
            <span className={`mt-0.5 ${s.status === "approved" ? "text-go" : s.status === "rejected" ? "text-stop" : "text-warn"}`}>
              {s.status === "approved" ? <CheckCircle2 className="h-4 w-4" /> : s.status === "rejected" ? <XCircle className="h-4 w-4" /> : <Clock className="h-4 w-4" />}
            </span>
            <span className="min-w-0 flex-1">
              <span className="font-semibold">{s.label}</span> <span className="text-xs text-ink-mute">({s.rule})</span>
              <span className="block text-xs text-ink-soft">{s.reason}</span>
              {s.by && <span className="block text-xs text-ink-mute">{s.status === "approved" ? "Signed" : "Refused"} by {s.by} on {new Date(s.at + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" })}{s.note ? `: “${s.note}”` : ""}</span>}
            </span>
          </li>
        ))}
      </ol>
      {deal.can_signoff && (
        <div className="mt-4 flex flex-col gap-2 md:flex-row">
          <input className="input flex-1" placeholder="A note with your decision (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button onClick={() => sign(true)} loading={busy === "yes"}><PenLine className="h-4 w-4" /> Sign off</Button>
          <Button variant="danger" onClick={() => sign(false)} loading={busy === "no"}><XCircle className="h-4 w-4" /> Refuse</Button>
        </div>
      )}
    </div>
  );
}

function Decide({ deal, onDeal, what }) {
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const decide = async (approve) => {
    setBusy(approve ? "yes" : "no");
    try {
      const r = await api(`/api/deals/${deal.id}/decide`, { method: "POST", body: { approve } });
      if (!r.ok) toast("The deal changed meanwhile. Look again.", "stop");
      else toast(approve ? "Approved." : "Rejected.");
      onDeal(r.deal);
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };
  return (
    <div className="mt-5 flex flex-wrap gap-2">
      <Button onClick={() => decide(true)} loading={busy === "yes"}><CheckCircle2 className="h-4 w-4" /> Approve {what}</Button>
      <Button variant="danger" onClick={() => decide(false)} loading={busy === "no"}><XCircle className="h-4 w-4" /> {what === "the offer" ? "Decline" : "Reject"}</Button>
    </div>
  );
}

export default function Approve({ deal, onDeal }) {
  const { user } = useAuth();
  const side = deal.side;
  const isManager = user.role === MANAGER[side];
  const ap = deal.approval;

  // A borderline offer in the middle of the talks (only the seller side has this, rule S9).
  if (deal.outcome === "open") {
    if (deal.pending) {
      return (
        <Card className="mx-auto max-w-3xl p-6">
          <div className="flex items-center gap-2 text-warn"><ShieldAlert className="h-5 w-5" /><span className="label !text-warn">Borderline offer, round {deal.pending.round}</span></div>
          <h2 className="mt-2 text-3xl font-semibold">{terms(deal.pending.offer)}</h2>
          <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-ink-soft">{deal.pending.explanation}</p>
          {isManager ? <Decide deal={deal} onDeal={onDeal} what="the offer" /> : <p className="mt-4 text-sm text-ink-mute">Waiting for the Sales Manager. The negotiation continues after the decision.</p>}
        </Card>
      );
    }
    return <Card className="mx-auto max-w-3xl p-8 text-center"><Clock className="mx-auto h-8 w-8 text-pine-200" /><h2 className="mt-3 text-2xl font-semibold">Approval comes after they agree.</h2><p className="mt-1 text-ink-soft">While the AIs are negotiating, every single offer is already checked against the rules. This step decides on the final deal.</p></Card>;
  }
  if (deal.outcome !== "accepted" || !ap) {
    return <Card className="mx-auto max-w-3xl p-8 text-center"><h2 className="text-2xl font-semibold">Nothing to approve.</h2><p className="mt-1 text-ink-soft">The negotiation ended without a deal ({deal.status_text.toLowerCase()}).</p></Card>;
  }

  const waitingMine = ap.status === "needs_manager" && deal.decision == null && deal.status === "waiting_for_manager";
  const state = deal.status === "rejected_in_signoff" ? { icon: XCircle, tone: "text-stop", title: "Refused at sign-off", text: "Someone in a company's approval chain said no, so the deal does not go ahead." }
    : deal.status === "waiting_for_signoffs" ? { icon: Clock, tone: "text-warn", title: "Waiting for sign-offs", text: "The rules are met. The people who must approve a deal like this one sign in turn, in both companies." }
    : deal.status === "approved_after_signoffs" ? { icon: CheckCircle2, tone: "text-go", title: "Signed off", text: "Everyone who had to approve it has signed. The orders and the invoice follow in step 4." }
    : ap.status === "auto_approved" ? { icon: ShieldCheck, tone: "text-go", title: "Approved automatically", text: "Every rule of your side is met, so no manager is needed." }
    : deal.decision === true ? { icon: CheckCircle2, tone: "text-go", title: `Approved by the ${MANAGER_NAME[side]}`, text: "The deal was allowed but risky; the manager read it and said yes." }
    : deal.decision === false ? { icon: XCircle, tone: "text-stop", title: `Rejected by the ${MANAGER_NAME[side]}`, text: "The deal was agreed but the manager said no, so it does not go ahead." }
    : { icon: Clock, tone: "text-warn", title: `Waiting for the ${MANAGER_NAME[side]}`, text: "The terms are allowed, but some are near the limits. A person decides." };
  const Icon = state.icon;
  return (
    <div className="mx-auto grid max-w-5xl gap-6 lg:grid-cols-[280px_1fr]">
      <Card className="flex flex-col items-center justify-center p-6">
        <HealthDial color={ap.color} size={190} label="health of the agreed deal for your side" />
        <ul className="mt-4 space-y-1 text-center text-xs text-ink-soft">{ap.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      </Card>
      <Card className="p-6">
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={`flex items-center gap-2 ${state.tone}`}><Icon className="h-5 w-5" /><span className="font-display text-2xl font-semibold">{state.title}</span></motion.div>
        <p className="mt-1 text-sm text-ink-soft">{state.text}</p>
        <div className="mt-4 rounded-xl bg-paper px-4 py-3 text-sm"><span className="text-ink-mute">Agreed terms: </span><b>{terms(deal.final_offer)}</b></div>
        {deal.explanation && <div className="mt-4"><div className="label">The explanation for your side</div><p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-ink-soft">{deal.explanation}</p></div>}
        {waitingMine && (isManager ? <Decide deal={deal} onDeal={onDeal} what="the deal" /> : <p className="mt-4 text-sm text-ink-mute">Log in as the {MANAGER_NAME[side]} to decide.</p>)}
        {!waitingMine && deal.status === "waiting_for_manager" && <p className="mt-4 text-sm text-ink-mute">Your side is done; the other company's manager still has to approve it.</p>}
        {deal.workflow && deal.status !== "waiting_for_manager" && deal.status !== "rejected_by_manager" && <SignOffs deal={deal} onDeal={onDeal} />}
      </Card>
    </div>
  );
}
