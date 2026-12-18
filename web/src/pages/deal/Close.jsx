// Step 4, Close: the agreed terms as a receipt, how fair the price was, and the documents. A deal that failed says why.
// With the companies' paperwork on, the order-to-cash track follows: purchase order, sales order, tax invoice, goods received,
// payment released and payment received, each done by its own person (on whichever device they are using).
import { motion } from "framer-motion";
import { CheckCircle2, Circle, Clock, Download, FileText, Handshake, Plus, Scale } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../auth";
import Confetti from "../../components/Confetti";
import { Badge, Button, Card, useToast } from "../../components/ui";
import { api, rupees, short } from "../../lib";

const WON = ["approved_automatically", "approved_by_manager", "approved_after_signoffs"];
const ACTION = { invoice: "Issue the tax invoice", goods_received: "Record the goods received", payment_released: "Match and release the payment", payment_received: "Confirm the payment arrived" };

function Track({ deal, onDeal }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const act = async (step) => {
    setBusy(step);
    try {
      const r = await api(`/api/deals/${deal.id}/fulfil`, { method: "POST", body: { step, note } });
      toast(`${r.entry.number}: done.`);
      setNote("");
      onDeal && onDeal(r.deal);
    } catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };
  const mine = deal.fulfilment.find((s) => s.mine);
  return (
    <Card className="p-5 lg:col-span-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">From order to payment</h3>
        <Badge tone={deal.paid ? "go" : "gold"}>{deal.paid ? "Paid: the deal is complete" : `${deal.fulfilment.filter((s) => s.done).length} of ${deal.fulfilment.length} steps done`}</Badge>
      </div>
      <ol className="mt-4 grid gap-2 md:grid-cols-3">
        {deal.fulfilment.map((s) => (
          <li key={s.key} className={`rounded-xl border px-3 py-2.5 text-sm ${s.done ? "border-go/30 bg-go/5" : s.mine ? "border-gold-300 bg-gold-50" : "border-paper-line"}`}>
            <div className="flex items-center gap-2">
              {s.done ? <CheckCircle2 className="h-4 w-4 text-go" /> : s.ready ? <Clock className="h-4 w-4 text-warn" /> : <Circle className="h-4 w-4 text-ink-mute" />}
              <span className="font-semibold">{s.label}</span>
            </div>
            <div className="mt-0.5 text-xs text-ink-mute">{s.side === "buyer" ? "Buying company" : "Selling company"} · {s.role_label}</div>
            {s.done && <div className="mt-1 text-xs text-ink-soft"><b>{s.done.number}</b> · {s.done.by} · {new Date(s.done.at + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" })}{s.done.note ? ` · “${s.done.note}”` : ""}</div>}
            {!s.done && s.ready && !s.mine && <div className="mt-1 text-xs text-warn">Waiting for the {s.role_label}</div>}
          </li>
        ))}
      </ol>
      {mine && (
        <div className="mt-4 flex flex-col gap-2 md:flex-row">
          <input className="input flex-1" placeholder={mine.key === "goods_received" ? "For example: all 10 received, seals intact, serial numbers checked" : "A note (optional)"} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button onClick={() => act(mine.key)} loading={busy === mine.key}><CheckCircle2 className="h-4 w-4" /> {ACTION[mine.key]}</Button>
        </div>
      )}
    </Card>
  );
}

const BANDS = ["leans strongly to the buyer", "leans to the buyer", "balanced", "leans to the seller", "leans strongly to the seller"];

function Line({ k, v, strong, sub }) {
  return <div className={`flex justify-between gap-4 py-2 ${strong ? "border-t border-dashed border-paper-line pt-3 font-semibold" : ""}`}><span className={sub ? "text-ink-mute" : ""}>{k}</span><span className="tabular-nums">{v}</span></div>;
}

export default function Close({ deal, onDeal }) {
  const { user } = useAuth();
  const won = deal.outcome === "accepted" && WON.includes(deal.status);
  if (deal.outcome === "open" || deal.status === "waiting_for_manager" || deal.status === "waiting_for_signoffs") {
    return <Card className="mx-auto max-w-3xl p-8 text-center"><h2 className="text-2xl font-semibold">Not closed yet.</h2><p className="mt-1 text-ink-soft">{deal.outcome === "open" ? "The negotiation is still going." : deal.status === "waiting_for_signoffs" ? "The deal is waiting for sign-offs (step 3)." : "The deal is waiting for a manager's approval."}</p></Card>;
  }
  if (!won) {
    return (
      <Card className="mx-auto max-w-3xl p-8 text-center">
        <h2 className="text-3xl font-semibold">No deal.</h2>
        <p className="mt-2 text-ink-soft">{deal.status_text}. {deal.status === "max_rounds" ? "The two sides were still apart when the rounds ran out." : deal.status === "stalled" ? "Both sides repeated their previous offers, so the talks stopped." : deal.status === "walked_away" ? "One side decided the terms could not work." : ""}</p>
        <p className="mt-2 text-sm text-ink-mute">Every offer stayed inside the rules; when there is no price both companies' rules allow, an honest negotiator cannot close.</p>
        {user.role === "procurement_officer" && <Link to="/app/deals?new=1" className="mt-5 inline-flex"><Button><Plus className="h-4 w-4" /> Try a new request</Button></Link>}
      </Card>
    );
  }
  const o = deal.final_offer;
  const price = deal.list_value * (1 - o.discount_percent / 100);
  const adv = price * o.advance_percent / 100;
  const band = deal.fairness?.band;
  const at = BANDS.indexOf(band);
  return (
    <div className="relative mx-auto grid max-w-5xl gap-6 lg:grid-cols-[1.2fr_1fr]">
      <Confetti />
      <motion.div initial={{ opacity: 0, y: 20, rotate: -1 }} animate={{ opacity: 1, y: 0, rotate: 0 }} transition={{ type: "spring", damping: 18 }}>
        <Card className="p-7">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-go"><Handshake className="h-5 w-5" /><span className="label !text-go">Deal closed</span></div>
            <Badge tone="go">{deal.status_text}</Badge>
          </div>
          <h2 className="mt-3 text-3xl font-semibold">{deal.qty} × {deal.product}</h2>
          <p className="text-sm text-ink-mute">{deal.customer} and {deal.seller} · deal {deal.id}</p>
          <div className="mt-5 text-sm">
            <Line k={`List price (${deal.qty} × ${rupees(deal.list_price)})`} v={rupees(deal.list_value)} />
            <Line k={`Discount ${+o.discount_percent}%`} v={`− ${rupees(deal.list_value - price)}`} sub />
            <Line k="Price after discount (before GST)" v={rupees(price)} strong />
            <Line k={`Advance ${+o.advance_percent}%, paid now`} v={rupees(adv)} />
            <Line k={`Balance, due in ${o.payment_days} days`} v={rupees(price - adv)} />
            {o.freebies_cost > 0 && <Line k="Free extras from the seller" v={rupees(o.freebies_cost)} sub />}
          </div>
        </Card>
      </motion.div>
      <div className="space-y-6">
        {band && (
          <Card className="p-5">
            <div className="flex items-center gap-2"><Scale className="h-4 w-4 text-pine-700" /><h3 className="text-lg font-semibold">How fair was the price?</h3></div>
            <p className="mt-1 text-sm text-ink-soft">Within the prices both companies' rules allow, the agreed price {band}.</p>
            <div className="mt-4 grid grid-cols-5 gap-1">{BANDS.map((b, i) => <motion.div key={b} initial={{ scaleY: 0.4 }} animate={{ scaleY: 1 }} transition={{ delay: i * 0.06 }} className={`h-3 rounded-full ${i === at ? "bg-pine-700" : "bg-paper-deep"}`} />)}</div>
            <div className="mt-1 flex justify-between text-[11px] text-ink-mute"><span>better for the buyer</span><span>better for the seller</span></div>
          </Card>
        )}
        <Card className="p-5">
          <h3 className="text-lg font-semibold">Documents</h3>
          <div className="mt-3 space-y-2">
            <a href={`/api/deals/${deal.id}/quotation.pdf`} className="flex items-center justify-between rounded-xl border border-paper-line px-4 py-3 text-sm hover:border-pine-200 hover:bg-pine-50"><span className="flex items-center gap-2"><FileText className="h-4 w-4 text-pine-700" /> Quotation (PDF)</span><Download className="h-4 w-4 text-ink-mute" /></a>
            {deal.fulfilment?.some((s) => s.key === "purchase_order" && s.done) && <a href={`/api/deals/${deal.id}/purchase_order.pdf`} className="flex items-center justify-between rounded-xl border border-paper-line px-4 py-3 text-sm hover:border-pine-200 hover:bg-pine-50"><span className="flex items-center gap-2"><FileText className="h-4 w-4 text-pine-700" /> Purchase order (PDF)</span><Download className="h-4 w-4 text-ink-mute" /></a>}
            {deal.fulfilment?.some((s) => s.key === "invoice" && s.done) && <a href={`/api/deals/${deal.id}/invoice.pdf`} className="flex items-center justify-between rounded-xl border border-paper-line px-4 py-3 text-sm hover:border-pine-200 hover:bg-pine-50"><span className="flex items-center gap-2"><FileText className="h-4 w-4 text-gold-600" /> Tax invoice with GST (PDF)</span><Download className="h-4 w-4 text-ink-mute" /></a>}
            {user.side === "seller" && <a href={`/api/deals/${deal.id}/summary.pdf`} className="flex items-center justify-between rounded-xl border border-paper-line px-4 py-3 text-sm hover:border-pine-200 hover:bg-pine-50"><span className="flex items-center gap-2"><FileText className="h-4 w-4 text-gold-600" /> Seller's deal summary (confidential)</span><Download className="h-4 w-4 text-ink-mute" /></a>}
          </div>
          {user.side === "seller" && <p className="mt-3 text-xs text-ink-mute">{deal.paid ? "Paid in full: the balance has left \"Money still to come in\" and its reminders have stopped." : `The balance of ${short(price - adv)} now shows under "Money still to come in", with reminders before it is due.`}</p>}
        </Card>
        <Link to="/survey" target="_blank" className="card block p-5 text-sm transition hover:border-pine-200"><b>How did it feel?</b> <span className="text-ink-soft">Tell us in one minute how human the negotiation felt.</span></Link>
      </div>
      {deal.workflow && deal.fulfilment?.length > 0 && <Track deal={deal} onDeal={onDeal} />}
    </div>
  );
}
