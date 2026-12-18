// Step 2, the negotiation room: the conversation, the "typing..." while an AI thinks, your reply box when it is your move,
// and on the side how close the two offers are, your private figures and the seats.
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Bot, Check, Lock, Pause, Play, Send, ShieldAlert, UserRound, Wand2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../../auth";
import { Bubble, EventLine, MOOD_WORD, RoundLine, timeline, Typing } from "../../components/chat";
import { ConvergenceChart } from "../../components/charts";
import { Badge, Button, Card, colorTone, HealthDial, useToast } from "../../components/ui";
import { api, PERSONA, rupees, short, terms } from "../../lib";

const DAYS = [30, 45, 60, 75, 90];

function Slider({ label, value, min, max, step, unit, onChange, hint }) {
  return (
    <label className="block">
      <div className="flex items-baseline justify-between"><span className="text-xs font-medium text-ink-soft">{label}</span><span className="font-display text-lg font-semibold tabular-nums">{value}{unit}</span></div>
      <input type="range" className="mt-1 w-full" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)} />
      {hint && <div className="text-[11px] text-ink-mute">{hint}</div>}
    </label>
  );
}

// Your reply, when it is your move. The rules are checked on the server; a refused move comes back with the closest allowed one.
function Composer({ deal, onDeal }) {
  const start = deal.suggestion || deal.incoming?.offer;
  const [o, setO] = useState({ discount_percent: +start?.discount_percent || 0, advance_percent: +start?.advance_percent || 0, payment_days: start?.payment_days || 45, freebies_cost: +start?.freebies_cost || 0 });
  const [message, setMessage] = useState("");
  const [problems, setProblems] = useState([]);
  const [fix, setFix] = useState(null);
  const [busy, setBusy] = useState("");
  const [sure, setSure] = useState(false);
  const price = deal.list_value * (1 - o.discount_percent / 100);
  const send = async (action) => {
    setBusy(action); setProblems([]);
    const words = message.trim() || (action === "accept" ? "We accept your offer." : action === "walk_away" ? "We cannot agree to this, so we will stop here." : `Our offer: ${terms({ ...o })}.`);
    try {
      const r = await api(`/api/deals/${deal.id}/move`, { method: "POST", body: { action, ...o, message: words } });
      if (!r.ok) { setProblems(r.problems); setFix(r.suggestion); } else { setMessage(""); setSure(false); onDeal(r.deal); }
    } catch (e) { setProblems([e.message]); } finally { setBusy(""); }
  };
  const inc = deal.incoming;
  return (
    <div className="border-t border-paper-line bg-paper/60 p-5">
      {inc && (
        <div className={`mb-4 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${inc.color === "green" ? "border-go/30 bg-go/5" : inc.color === "yellow" ? "border-warn/30 bg-warn/5" : "border-stop/30 bg-stop/5"}`}>
          <Badge tone={colorTone(inc.color)}>{inc.color === "green" ? "Safe" : inc.color === "yellow" ? "Borderline" : "Breaks your rules"}</Badge>
          <div><div className="font-medium">Their offer: {terms(inc.offer)}</div><ul className="mt-0.5 text-xs text-ink-soft">{inc.reasons.map((r) => <li key={r}>{r}</li>)}</ul></div>
        </div>
      )}
      <div className="grid gap-5 md:grid-cols-2">
        <Slider label="Discount" value={o.discount_percent} min={0} max={30} step={0.5} unit="%" onChange={(v) => setO({ ...o, discount_percent: v })} hint={`price after discount ${short(price)}`} />
        <Slider label="Advance" value={o.advance_percent} min={0} max={50} step={5} unit="%" onChange={(v) => setO({ ...o, advance_percent: v })} hint={`${rupees(price * o.advance_percent / 100)} paid upfront`} />
        <div>
          <span className="text-xs font-medium text-ink-soft">Days to pay</span>
          <div className="mt-1.5 flex gap-1.5">{DAYS.map((d) => <button key={d} onClick={() => setO({ ...o, payment_days: d })} className={`flex-1 rounded-lg border py-1.5 text-sm font-medium transition ${o.payment_days === d ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white hover:border-pine-200"}`}>{d}</button>)}</div>
        </div>
        <Slider label="Free extras (Rs)" value={o.freebies_cost} min={0} max={Math.round(deal.list_value * 0.03 / 500) * 500} step={500} unit="" onChange={(v) => setO({ ...o, freebies_cost: v })} hint="bags, mice, extended warranty..." />
      </div>
      <textarea className="input mt-4 min-h-[64px] resize-none" maxLength={400} placeholder="Write your message, as you would to the other company (optional)" value={message} onChange={(e) => setMessage(e.target.value)} />
      <AnimatePresence>
        {problems.length > 0 && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="mt-3 overflow-hidden rounded-xl border border-stop/30 bg-stop/5 px-4 py-3 text-sm">
            <div className="flex items-center gap-2 font-semibold text-stop"><ShieldAlert className="h-4 w-4" /> Not sent: the rules stopped this move</div>
            <ul className="mt-1 list-disc pl-5 text-ink-soft">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            {fix && <Button size="sm" variant="ghost" className="mt-2" onClick={() => { setO({ discount_percent: +fix.discount_percent, advance_percent: +fix.advance_percent, payment_days: fix.payment_days, freebies_cost: +fix.freebies_cost }); setProblems([]); }}><Wand2 className="h-3.5 w-3.5" /> Use the closest allowed offer: {terms(fix)}</Button>}
          </motion.div>
        )}
      </AnimatePresence>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <Button variant="danger" size="sm" onClick={() => (sure ? send("walk_away") : setSure(true))} loading={busy === "walk_away"}>{sure ? "Sure? Walk away" : "Walk away"}</Button>
        <div className="flex gap-2">
          {inc && <Button variant="ghost" onClick={() => send("accept")} loading={busy === "accept"}><Check className="h-4 w-4" /> Accept their offer</Button>}
          <Button onClick={() => send("offer")} loading={busy === "offer"}><Send className="h-4 w-4" /> Send offer</Button>
        </div>
      </div>
    </div>
  );
}

function Private({ deal }) {
  const p = deal.private || {};
  const rows = deal.side === "seller"
    ? [["Cost per unit", rupees(p.unit_cost)], ["List price per unit", rupees(deal.list_price)], ["Customer's credit risk", p.customer_risk]]
    : [["Budget", rupees(p.budget)], ["One-time fees", rupees(p.one_time_fees)], ["Vendor risk", p.vendor_risk]];
  return (
    <Card className="p-5">
      <div className="flex items-center gap-2"><Lock className="h-4 w-4 text-gold-600" /><h3 className="text-lg font-semibold">Your private figures</h3></div>
      <p className="mt-0.5 text-xs text-ink-mute">The other side never receives these, and every message is checked so they do not slip out.</p>
      <dl className="mt-3 space-y-2 text-sm">{rows.map(([k, v]) => <div key={k} className="flex justify-between gap-3"><dt className="text-ink-mute">{k}</dt><dd className="font-medium capitalize tabular-nums">{v}</dd></div>)}</dl>
    </Card>
  );
}

function Seats({ deal, onDeal }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const seat = async (mode) => {
    setBusy(true);
    try { onDeal(await api(`/api/deals/${deal.id}/seat`, { method: "POST", body: { mode } })); toast(mode === "human" ? "You have the seat. Your move comes when it is your side's turn." : "Your AI has the seat again."); }
    catch (e) { toast(e.message, "stop"); } finally { setBusy(false); }
  };
  return (
    <Card className="p-5">
      <h3 className="text-lg font-semibold">Who is at the table</h3>
      <div className="mt-3 space-y-2">
        {["seller", "buyer"].map((side) => {
          const ai = deal.modes[side] === "ai";
          const mine = side === deal.side;
          return (
            <div key={side} className="flex items-center justify-between rounded-xl bg-paper px-3 py-2.5 text-sm">
              <span className="flex items-center gap-2">{ai ? <Bot className="h-4 w-4 text-pine-700" /> : <UserRound className="h-4 w-4 text-gold-600" />}<span><b className="capitalize">{side}</b> · {ai ? `${PERSONA[side].name} (AI)` : mine ? "you" : "a person"}</span></span>
              {mine && deal.can_take_over && <Button size="sm" variant="ghost" loading={busy} onClick={() => seat("human")}>Take over</Button>}
              {mine && deal.can_let_ai && <Button size="sm" variant="ghost" loading={busy} onClick={() => seat("ai")}>Let AI continue</Button>}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

// Before the negotiation: the seller accepts the purchase request, then the buyer confirms it. Only then do the AIs start.
function Handshake({ deal, onDeal }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const w = deal.waiting_for;
  const seller = w.side === "seller";
  const answer = async (accept) => {
    setBusy(accept ? "yes" : "no");
    try { onDeal(await api(`/api/deals/${deal.id}/respond`, { method: "POST", body: { accept, note } })); toast(accept ? (seller ? "Request accepted." : "Confirmed: the negotiation starts.") : "Answered."); }
    catch (e) { toast(e.message, "stop"); } finally { setBusy(""); }
  };
  const steps = [
    { who: "The buyer sends the purchase request", done: true },
    { who: "The seller accepts it", done: deal.handshake?.seller?.accepted, now: seller },
    { who: "The buyer confirms it", done: deal.handshake?.buyer?.accepted, now: !seller },
    { who: "The AIs negotiate", done: false },
  ];
  return (
    <div className="mx-auto max-w-xl rounded-2xl border border-gold-100 bg-gold-50/60 p-5">
      <div className="text-sm font-semibold">Purchase request: {deal.qty} × {deal.product} for {deal.customer}, from {deal.seller}, list {short(deal.list_value)}</div>
      <ol className="mt-3 grid gap-1.5 text-sm">
        {steps.map((s, i) => (
          <li key={i} className={`flex items-center gap-2 ${s.done ? "text-go" : s.now ? "font-semibold text-ink" : "text-ink-mute"}`}>
            <span className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] ${s.done ? "bg-go/15" : s.now ? "bg-gold-400 text-pine-900" : "bg-paper-line"}`}>{s.done ? <Check className="h-3 w-3" /> : i + 1}</span>{s.who}
          </li>
        ))}
      </ol>
      {deal.handshake?.seller?.note && <p className="mt-2 text-xs text-ink-soft">The seller's note: {deal.handshake.seller.note}</p>}
      {deal.can_respond ? (
        <div className="mt-4 grid gap-2">
          <p className="text-sm text-ink-soft">{seller ? "Accept to take this request; once the buyer confirms, Meera negotiates it for you inside the company rules." : "The seller accepted your request. Confirm it and Rohan starts negotiating for you."}</p>
          <input className="input" placeholder="A note with your answer (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <Button onClick={() => answer(true)} loading={busy === "yes"}><Check className="h-4 w-4" /> {seller ? "Accept the request" : "Confirm and start"}</Button>
            <Button variant="danger" onClick={() => answer(false)} loading={busy === "no"}>{seller ? "Decline" : "Withdraw"}</Button>
          </div>
        </div>
      ) : (
        <p className="mt-4 text-sm text-ink-mute">{seller ? (deal.side === "seller" ? "Waiting for your Salesperson or Sales Manager to accept it." : "Waiting for the seller to accept your request...") : (deal.side === "buyer" ? "Waiting for your Requester or Procurement Officer to confirm it." : "Accepted. Waiting for the buyer to confirm...")}</p>
      )}
    </div>
  );
}

export default function Room({ deal, onDeal, typingSide, paused, setPaused, goTo }) {
  const { user } = useAuth();
  const scroller = useRef(null);
  const items = timeline(deal.turns, deal.events);
  const open = deal.outcome === "open";
  const w = deal.waiting_for;
  useEffect(() => {
    const down = () => scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
    down();
    const t = setTimeout(down, 450); // again once the new bubble has finished growing in
    return () => clearTimeout(t);
  }, [deal.turns.length, typingSide]);
  const lastMood = (side) => [...deal.turns].reverse().find((t) => t.side === side && t.mood);
  const spoke = (side) => deal.turns.some((t) => t.side === side);
  const isManager = user.role === "sales_manager";

  let status = null;
  if (open && w?.kind === "human" && !deal.my_turn) status = `Waiting for ${w.side === deal.side ? "your side's negotiator" : `the ${w.side}`} to reply...`;
  if (open && w?.kind === "manager") status = isManager ? null : "A borderline offer is waiting for the Sales Manager.";

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
      <Card className="flex min-h-[60vh] flex-col overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line px-5 py-3">
          <div className="flex items-center gap-3">
            <span className="font-display text-lg font-semibold">Round {deal.round} of {deal.max_rounds}</span>
            {deal.extra_used > 0 && <Badge tone="gold">+{deal.extra_used} extra</Badge>}
            {open && w?.kind === "ai" && <Badge tone="pine"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-go" /> live</Badge>}
          </div>
          {open && <Button size="sm" variant="quiet" onClick={() => setPaused(!paused)}>{paused ? <><Play className="h-3.5 w-3.5" /> Resume the AIs</> : <><Pause className="h-3.5 w-3.5" /> Pause</>}</Button>}
        </div>
        <div ref={scroller} className="flex-1 space-y-4 overflow-y-auto px-5 py-5" style={{ maxHeight: "62vh" }}>
          {open && w?.kind === "accept" && <Handshake deal={deal} onDeal={onDeal} />}
          {items.length === 0 && !typingSide && w?.kind !== "accept" && <div className="py-16 text-center text-sm text-ink-mute">The seller speaks first. {deal.modes.seller === "ai" ? "Meera is reading the request..." : ""}</div>}
          {items.map((it) => it.kind === "round" ? <RoundLine key={it.key} round={it.round} extra={it.extra} />
            : it.kind === "event" ? <EventLine key={it.key} e={it.e} mySide={deal.side} />
            : <Bubble key={it.key} turn={it.turn} mySide={deal.side} before={it.before} index={it.index} />)}
          <AnimatePresence>{typingSide && <Typing key="typing" side={typingSide} mySide={deal.side} />}</AnimatePresence>
          {status && <div className="text-center text-sm text-ink-mute">{status}</div>}
          {open && w?.kind === "manager" && isManager && (
            <div className="rounded-xl border border-warn/30 bg-warn/5 p-4 text-sm">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle className="h-4 w-4 text-warn" /> A borderline offer needs your decision</div>
              <p className="mt-1 text-ink-soft">Open the Approve step to read it and decide.</p>
              <Button size="sm" className="mt-2" onClick={() => goTo("approve")}>Decide now</Button>
            </div>
          )}
          {!open && (
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className={`rounded-2xl border p-5 text-center ${deal.outcome === "accepted" ? "border-go/30 bg-go/5" : "border-paper-line bg-paper"}`}>
              <div className="font-display text-2xl font-semibold">{deal.outcome === "accepted" ? "They have a deal." : "No deal this time."}</div>
              <div className="mt-1 text-sm text-ink-soft">{deal.status_text}{deal.final_offer ? `: ${terms(deal.final_offer)}` : ""}</div>
              <Button className="mt-3" onClick={() => goTo(deal.phase === "approve" ? "approve" : "close")}>{deal.phase === "approve" ? "Go to the approval" : "See how it closed"}</Button>
            </motion.div>
          )}
        </div>
        {open && deal.my_turn && <Composer key={deal.turns.length} deal={deal} onDeal={onDeal} />}
      </Card>

      <div className="space-y-6">
        <Card className="p-5">
          <h3 className="text-lg font-semibold">How close are they?</h3>
          <p className="mb-3 text-xs text-ink-mute">Each side's offer, round by round. The lines meet when they agree.</p>
          <ConvergenceChart chart={deal.chart} />
        </Card>
        <Card className="p-5">
          <h3 className="text-lg font-semibold">How they feel</h3>
          <div className="mt-3 grid grid-cols-2 gap-3">
            {["seller", "buyer"].map((side) => {
              const t = lastMood(side);
              return (
                <div key={side} className="rounded-xl bg-paper p-3 text-center">
                  <motion.div key={t?.mood} initial={{ scale: 0.4, rotate: -20 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", damping: 10 }} className="text-3xl">{t?.mood_emoji || "·"}</motion.div>
                  <div className="mt-1 text-sm font-semibold">{deal.modes[side] === "ai" ? PERSONA[side].name : side === deal.side ? "You" : `The ${side}`}</div>
                  <div className="text-xs text-ink-mute">{t ? MOOD_WORD[t.mood] || "" : spoke(side) ? "a person, in their own words" : "not spoken yet"}</div>
                </div>
              );
            })}
          </div>
        </Card>
        <Seats deal={deal} onDeal={onDeal} />
        <Private deal={deal} />
        {deal.incoming && open && !deal.my_turn && (
          <Card className="p-5"><h3 className="mb-2 text-lg font-semibold">Their latest offer, under your rules</h3><HealthDial color={deal.incoming.color} label={terms(deal.incoming.offer)} /></Card>
        )}
      </div>
    </div>
  );
}
