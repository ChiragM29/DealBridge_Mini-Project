// The four steps every deal goes through, in this order: Prepare -> Negotiate -> Approve -> Close.
import { motion } from "framer-motion";
import { Check, ClipboardList, Handshake, MessagesSquare, ShieldCheck } from "lucide-react";

export const STEPS = [
  { id: "prepare", label: "Prepare", hint: "Know your numbers", icon: ClipboardList },
  { id: "negotiate", label: "Negotiate", hint: "The AIs bargain", icon: MessagesSquare },
  { id: "approve", label: "Approve", hint: "The approvers sign", icon: ShieldCheck },
  { id: "close", label: "Close", hint: "Sign and send", icon: Handshake },
];

// How far a deal has come: the index of its current step. A borderline offer during the talks is still step 2.
export function stepIndex(deal) {
  if (!deal) return 0;
  if (deal.phase === "negotiate") return 1;
  if (deal.phase === "approve") return 2;
  return 3;
}

export default function Stepper({ deal, value, onChange }) {
  const current = stepIndex(deal);
  const noDeal = deal && deal.outcome !== "open" && deal.outcome !== "accepted";
  return (
    <div className="card relative grid grid-cols-4 gap-1 p-2">
      {STEPS.map((s, i) => {
        const skipped = noDeal && i === 2;
        const done = !skipped && (i < current || (i === 3 && deal?.phase === "close"));
        const active = value === s.id;
        const Icon = done ? Check : s.icon;
        return (
          <button key={s.id} onClick={() => onChange(s.id)} className="relative flex flex-col items-center gap-1 rounded-xl px-1 py-2 text-left sm:flex-row sm:gap-3 sm:px-3 sm:py-2.5">
            {active && <motion.span layoutId="step-pill" className="absolute inset-0 rounded-xl bg-pine-50" transition={{ type: "spring", damping: 30, stiffness: 380 }} />}
            <span className={`relative flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 transition ${skipped ? "border-dashed border-paper-line bg-white text-ink-mute" : done ? (i === 3 && noDeal ? "border-ink-mute bg-ink-mute text-white" : "border-go bg-go text-white") : i === current ? "border-pine-700 bg-white text-pine-700" : "border-paper-line bg-white text-ink-mute"}`}>
              <Icon className="h-4 w-4" />
              {i === current && deal?.phase !== "close" && <motion.span className="absolute inset-0 rounded-full border-2 border-pine-400" animate={{ scale: [1, 1.35], opacity: [0.7, 0] }} transition={{ duration: 1.6, repeat: Infinity }} />}
            </span>
            <span className="relative text-[11px] font-medium text-ink-soft sm:hidden">{s.label}</span>
            <span className="relative hidden min-w-0 sm:block">
              <span className={`block text-sm font-semibold ${i <= current && !skipped ? "text-ink" : "text-ink-mute"}`}>{i + 1}. {s.label}</span>
              <span className="block truncate text-xs text-ink-mute">{skipped ? "Not needed: no deal" : i === 3 && noDeal ? "Ended without a deal" : s.hint}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
