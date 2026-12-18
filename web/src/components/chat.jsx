// The negotiation room's pieces: a message bubble, the "typing..." dots, the private "thinking" note and the lines between rounds.
import { AnimatePresence, motion } from "framer-motion";
import { ArrowDown, ArrowUp, Check, ChevronDown, Clock, FileText, Lightbulb, LogOut, ShieldCheck, UserRound } from "lucide-react";
import { useState } from "react";
import { PERSONA, short } from "../lib";
import { Avatar } from "./ui";

export const MOOD_WORD = {
  neutral: "calm", pleased: "pleased", hopeful: "hopeful", impatient: "impatient", frustrated: "frustrated", worried: "worried", relieved: "relieved",
};

// Who wrote a turn and how they are shown: the AI personas have names, a person is "You" or "The buyer".
export function speaker(t, mySide) {
  const ai = t.actor === "ai";
  const persona = PERSONA[t.side];
  return {
    name: t.name || (ai ? persona.name : "Someone"),
    role: t.actor === "manager" ? "Sales Manager" : ai ? `${t.side === "seller" ? "Seller" : "Buyer"}'s AI` : t.side === mySide ? "You" : `The ${t.side}`,
    tint: t.actor === "manager" ? "bg-ink text-white" : ai ? persona.tint : "bg-paper-deep text-ink",
    mine: t.side === mySide,
  };
}

// One term with an arrow showing how far it moved since that side's previous offer.
function TermChip({ label, value, before, unit = "", better }) {
  const diff = before == null ? 0 : value - before;
  const Icon = diff > 0 ? ArrowUp : ArrowDown;
  return (
    <span className="inline-flex items-center gap-1 rounded-lg bg-black/5 px-2 py-0.5 text-[11px] font-medium">
      <span className="opacity-60">{label}</span> {value}{unit}
      {diff !== 0 && <span className={`inline-flex items-center ${better ? "text-go" : "opacity-60"}`}><Icon className="h-3 w-3" />{Math.abs(+diff.toFixed(1))}</span>}
    </span>
  );
}

export function OfferChips({ offer, before, light }) {
  if (!offer) return null;
  return (
    <div className={`mt-2 flex flex-wrap gap-1.5 ${light ? "[&>span]:bg-white/15" : ""}`}>
      <TermChip label="off" value={+offer.discount_percent} unit="%" before={before?.discount_percent} />
      <TermChip label="advance" value={+offer.advance_percent} unit="%" before={before?.advance_percent} />
      <TermChip label="pay in" value={offer.payment_days} unit=" d" before={before?.payment_days} />
      {offer.freebies_cost > 0 && <span className="inline-flex items-center gap-1 rounded-lg bg-black/5 px-2 py-0.5 text-[11px] font-medium"><span className="opacity-60">extras</span> {short(offer.freebies_cost)}</span>}
    </div>
  );
}

export function Bubble({ turn, mySide, before, index = 0 }) {
  const who = speaker(turn, mySide);
  const [open, setOpen] = useState(false);
  const thinking = turn.thinking || [];
  return (
    <motion.div initial={{ opacity: 0, y: 14, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ type: "spring", damping: 24, stiffness: 260, delay: Math.min(index, 6) * 0.03 }}
      className={`flex items-end gap-2.5 ${who.mine ? "flex-row-reverse" : ""}`}>
      <Avatar name={who.name} tint={who.tint} emoji={turn.mood_emoji} />
      <div className={`flex max-w-[78%] flex-col ${who.mine ? "items-end" : "items-start"}`}>
        <div className="mb-1 flex items-center gap-2 text-xs">
          <span className="font-semibold text-ink">{who.name}</span>
          <span className="text-ink-mute">{who.role}</span>
          {turn.mood && MOOD_WORD[turn.mood] && <span className="text-ink-mute">· {MOOD_WORD[turn.mood]}</span>}
        </div>
        <div className={`rounded-2xl px-4 py-3 text-[15px] leading-relaxed shadow-sm ${who.mine ? "rounded-br-md bg-pine-700 text-white" : "rounded-bl-md border border-paper-line bg-white text-ink"}`}>
          {turn.action === "accept" && <div className={`mb-1.5 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${who.mine ? "bg-white/15" : "bg-go/10 text-go"}`}><Check className="h-3 w-3" /> Accepted</div>}
          {turn.action === "walk_away" && <div className="mb-1.5 inline-flex items-center gap-1 rounded-full bg-stop/10 px-2 py-0.5 text-[11px] font-semibold text-stop"><LogOut className="h-3 w-3" /> Walked away</div>}
          <p className="whitespace-pre-line">{turn.message}</p>
          {turn.action === "offer" && <OfferChips offer={turn.offer} before={before} light={who.mine} />}
        </div>
        {thinking.length > 0 && (
          <div className="mt-1.5 w-full max-w-md">
            <button onClick={() => setOpen(!open)} className={`flex items-center gap-1.5 text-xs font-medium text-gold-600 hover:text-gold-400 ${who.mine ? "ml-auto" : ""}`}>
              <Lightbulb className="h-3.5 w-3.5" /> What {who.name} was thinking <ChevronDown className={`h-3 w-3 transition ${open ? "rotate-180" : ""}`} />
            </button>
            <AnimatePresence>
              {open && (
                <motion.ul initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                  className="mt-1.5 space-y-1 overflow-hidden rounded-xl border border-gold-100 bg-gold-50 px-3 py-2 text-xs text-ink-soft">
                  {thinking.map((line, i) => <li key={i} className="flex gap-1.5"><span className="text-gold-600">•</span>{line}</li>)}
                  <li className="pt-1 text-[10px] uppercase tracking-wider text-ink-mute">Only your side sees this</li>
                </motion.ul>
              )}
            </AnimatePresence>
          </div>
        )}
      </div>
    </motion.div>
  );
}

export function Typing({ side, mySide, label }) {
  const p = PERSONA[side];
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className={`flex items-end gap-2.5 ${side === mySide ? "flex-row-reverse" : ""}`}>
      <Avatar name={p.name} tint={p.tint} />
      <div className="rounded-2xl border border-paper-line bg-white px-4 py-3">
        <div className="flex items-center gap-1">
          {[0, 1, 2].map((i) => <motion.span key={i} className="h-2 w-2 rounded-full bg-pine-400" animate={{ y: [0, -5, 0], opacity: [0.4, 1, 0.4] }} transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15 }} />)}
        </div>
      </div>
      <span className="pb-3 text-xs text-ink-mute">{label || `${p.name} is thinking about the offer...`}</span>
    </motion.div>
  );
}

export function RoundLine({ round, extra }) {
  return (
    <div className="flex items-center gap-3 py-1">
      <div className="h-px flex-1 bg-paper-line" />
      <span className={`text-[11px] font-semibold uppercase tracking-[.14em] ${extra ? "text-gold-600" : "text-ink-mute"}`}>Round {round}{extra ? " · extra" : ""}</span>
      <div className="h-px flex-1 bg-paper-line" />
    </div>
  );
}

const SIDE_WORD = { seller: "seller", buyer: "buyer" };
// After a deal is agreed: who signed (delegation of authority) and each step from order to payment, in words.
const SIGNER_WORD = {
  sales_manager: "Sales Manager", credit_controller: "Credit Controller", legal_manager: "Legal Manager", director: "Director",
  purchase_manager: "Purchase Manager", finance_head: "Finance Head",
};
const STEP_WORD = {
  invoice: "Accounts Receivable issued the tax invoice.",
  goods_received: "Stores checked the goods and recorded the goods received note.",
  payment_released: "Accounts Payable matched the order, the goods note and the invoice, and released the payment.",
  payment_received: "Accounts Receivable confirmed the payment. The deal is paid.",
};
const plain = (key) => { const s = String(key || "").replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1) + "."; };
export function EventLine({ e, mySide }) {
  let icon = Clock, text = plain(e.event), tone = "bg-paper-deep text-ink-soft", detail = null;
  if (e.event === "extra_round") {
    text = "Both AIs were close and still moving, so they agreed on one more round.";
    tone = "bg-gold-100 text-gold-600";
    detail = e.reasons ? Object.entries(e.reasons).map(([side, why]) => `${side === "seller" ? "Meera" : "Rohan"}: ${why}`) : null;
  } else if (e.event === "take_over") {
    icon = UserRound; text = e.side === mySide ? "You took over your side's seat." : `A person took over the ${SIDE_WORD[e.side]}'s seat.`;
  } else if (e.event === "let_ai_continue") {
    icon = UserRound; text = e.side === mySide ? "Your AI is negotiating again." : `The ${SIDE_WORD[e.side]}'s AI is negotiating again.`;
  } else if (e.event === "escalated_to_manager") {
    icon = ShieldCheck; tone = e.approved ? "bg-go/10 text-go" : "bg-stop/10 text-stop";
    text = `The Sales Manager ${e.approved ? "approved" : "declined"} a borderline offer.`;
  } else if (e.event === "final_approval") {
    icon = ShieldCheck; tone = e.approved ? "bg-go/10 text-go" : "bg-stop/10 text-stop";
    text = `The ${e.side === "seller" ? "Sales Manager" : "Finance Head"} ${e.approved ? "approved" : "rejected"} the agreed deal.`;
  } else if (e.event === "signoff") {
    icon = ShieldCheck; tone = e.approved ? "bg-go/10 text-go" : "bg-stop/10 text-stop";
    const who = SIGNER_WORD[e.role] || plain(e.role).slice(0, -1);
    text = e.approved ? `The ${who} signed off the deal.` : `The ${who} refused to sign, so the deal ended.`;
  } else if (e.event === "request_answer") {
    icon = e.accepted ? Check : ShieldCheck; tone = e.accepted ? "bg-go/10 text-go" : "bg-stop/10 text-stop";
    text = e.who === "seller"
      ? (e.accepted ? "The seller accepted the purchase request." : "The seller declined the purchase request.")
      : (e.accepted ? "The buyer confirmed the request. The negotiation starts." : "The buyer withdrew the request.");
  } else if (e.event === "orders_issued") {
    icon = FileText; tone = "bg-pine-50 text-pine-700";
    text = "The purchase order and the sales order were issued.";
  } else if (e.event === "fulfilment") {
    icon = Check; tone = "bg-pine-50 text-pine-700";
    text = STEP_WORD[e.step] || plain(e.step);
  }
  const Icon = icon;
  return (
    <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} className="flex flex-col items-center gap-1 py-1">
      <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${tone}`}><Icon className="h-3.5 w-3.5" />{text}</span>
      {detail && <div className="max-w-lg text-center text-[11px] text-ink-mute">{detail.join(" · ")}</div>}
    </motion.div>
  );
}

// Turns and events in the order they happened, with a line at each new round.
export function timeline(turns, events) {
  const items = [];
  let round = 0;
  const extraFrom = events.filter((e) => e.event === "extra_round").map((e) => e.round + 1);
  const lastBySide = {};
  turns.forEach((t, i) => {
    if (t.round !== round) {
      round = t.round;
      items.push({ kind: "round", key: `r${round}`, round, extra: extraFrom.some((r) => round >= r) });
    }
    items.push({ kind: "turn", key: `t${i}`, turn: t, before: t.offer ? lastBySide[t.side] : null, index: i });
    if (t.offer) lastBySide[t.side] = t.offer;
    const next = turns[i + 1];
    if (!next || next.round !== t.round) events.filter((e) => e.round === t.round).forEach((e, j) => items.push({ kind: "event", key: `e${t.round}-${j}`, e }));
  });
  events.filter((e) => e.round > round).forEach((e, j) => items.push({ kind: "event", key: `late${j}`, e }));
  return items;
}
