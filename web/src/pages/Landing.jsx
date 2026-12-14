// The public front page: what DealBridge does, shown with a negotiation playing out, in the order a deal really goes.
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Check, ClipboardList, Gauge, Handshake, Lock, MessagesSquare, Repeat, ShieldCheck, Smile, TrendingDown } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Shell";
import { Avatar } from "../components/ui";
import { PERSONA } from "../lib";

// A replay of a real negotiation: deal 505, played live by the two AIs on 11 Nov 2026 (Groq gpt-oss-120b), word for word.
// Meera's messages in rounds 2, 4 and 5 are the plain fallback the gate sends when the model's wording fails a check.
const SCRIPT = [
  { side: "seller", mood: "🙂", text: "Hi Karnataka Agencies, for the 10 laptops we can offer a 2% discount off the list with a 20% advance and 30‑day payment terms. This gives you a solid start and keeps cash flow smooth for both sides.", d: 2 },
  { side: "buyer", mood: "🙂", text: "We can proceed with a 16% discount, no advance, payment in 60 days, plus free extras worth Rs 6,000.", d: 16 },
  { side: "seller", mood: "🙂", text: "How about 4% off, 10% advance, 45 days to pay, free extras worth Rs 6,000?", d: 4 },
  { side: "buyer", mood: "😊", text: "If we settle on a 13% discount with a 10% advance and 45‑day payment, we’ll keep the free extras at Rs 6,000 – that matches the step you just offered and keeps us both comfortable.", d: 13 },
  { side: "seller", mood: "🙂", text: "Thanks for moving to 13% off with a 10% advance. How about we meet at 7% off, keep the 10% advance and 45‑day term, and retain the Rs 6,000 in free extras?", d: 7 },
  { side: "buyer", mood: "🙂", text: "We can meet you at 11.5% off, keep the 10% advance and 45‑day term, and retain the Rs 6,000 of free extras. Does that hit the margin you’re aiming for?", d: 11.5 },
  { side: "seller", mood: "🙂", text: "Let's try this: 8.5% off, 10% advance, 45 days to pay, free extras worth Rs 6,000.", d: 8.5 },
  { side: "buyer", mood: "🙂", text: "10% off, 10% advance, 45‑day term and the Rs 6,000 free extras sounds fair to us.", d: 10 },
  { side: "seller", mood: "😌", text: "Great, we accept 10% off, 10% advance, 45 days to pay, free extras worth Rs 6,000. Looking forward to working together.", d: 10, accept: true },
];

function ExampleRoom() {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const wait = shown >= SCRIPT.length ? 5200 : shown === 0 ? 700 : 2300;
    const id = setTimeout(() => setShown((n) => (n >= SCRIPT.length ? 0 : n + 1)), wait);
    return () => clearTimeout(id);
  }, [shown]);
  const lines = SCRIPT.slice(0, shown);
  const last = (side) => [...lines].reverse().find((l) => l.side === side)?.d;
  const sellerAt = last("seller") ?? 0, buyerAt = last("buyer") ?? 20, done = shown >= SCRIPT.length;
  const next = SCRIPT[shown];
  return (
    <div className="card relative overflow-hidden">
      <div className="flex items-center justify-between border-b border-paper-line bg-paper/60 px-5 py-3">
        <div>
          <div className="label">Deal room</div>
          <div className="text-sm font-semibold">10 × Business laptop · list Rs 6.0 L</div>
        </div>
        <span className="chip bg-pine-50 text-pine-700" title="Deal 505, negotiated live by the two AIs on 11 Nov 2026"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-go" /> Real replay</span>
      </div>
      <div className="flex h-[360px] flex-col justify-end gap-3 overflow-hidden px-5 py-4 [mask-image:linear-gradient(to_bottom,transparent,black_18%)]">
        <AnimatePresence initial={false}>
          {lines.slice(-4).map((l) => {
            const i = SCRIPT.indexOf(l);
            if (l.event) return <motion.div key={i} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="self-center rounded-full bg-gold-100 px-3 py-1 text-xs font-medium text-gold-600">{l.event}</motion.div>;
            const p = PERSONA[l.side], mine = l.side === "buyer";
            return (
              <motion.div key={i} layout initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }} transition={{ type: "spring", damping: 24, stiffness: 240 }}
                className={`flex items-end gap-2 ${mine ? "flex-row-reverse" : ""}`}>
                <Avatar name={p.name} tint={p.tint} emoji={l.mood} size="h-8 w-8" />
                <div className={`max-w-[80%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${mine ? "rounded-br-md bg-pine-700 text-white" : "rounded-bl-md border border-paper-line bg-white"}`}>
                  <div className={`mb-0.5 text-[11px] font-semibold ${mine ? "text-gold-100" : "text-pine-700"}`}>{p.name} · {l.side === "seller" ? "Seller's AI" : "Buyer's AI"}</div>
                  {l.text}
                  <div className={`mt-1 flex items-center gap-1 text-[10px] ${mine ? "text-pine-100" : "text-ink-mute"}`}><ShieldCheck className="h-3 w-3" /> checked against the {l.side}'s rules</div>
                </div>
              </motion.div>
            );
          })}
          {!done && next && !next.event && shown > 0 && (
            <motion.div key={`typing${shown}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className={`flex items-center gap-2 text-xs text-ink-mute ${next.side === "buyer" ? "flex-row-reverse" : ""}`}>
              <span className="flex gap-1 rounded-full border border-paper-line bg-white px-3 py-2">
                {[0, 1, 2].map((k) => <motion.span key={k} className="h-1.5 w-1.5 rounded-full bg-pine-400" animate={{ y: [0, -4, 0] }} transition={{ duration: 0.8, repeat: Infinity, delay: k * 0.12 }} />)}
              </span>
              {PERSONA[next.side].name} is typing
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <div className="border-t border-paper-line px-5 py-4">
        <div className="mb-2 flex justify-between text-[11px] font-semibold uppercase tracking-wider text-ink-mute"><span>Discount asked</span><span>{done ? "Agreed at 10%" : `Gap ${Math.max(0, buyerAt - sellerAt).toFixed(1)} points`}</span></div>
        <div className="relative h-3 rounded-full bg-paper-deep">
          <motion.div className="absolute top-0 h-3 rounded-full bg-gradient-to-r from-gold-300 to-pine-400 opacity-40" animate={{ left: `${(sellerAt / 20) * 100}%`, width: `${Math.max(0, (buyerAt - sellerAt) / 20) * 100}%` }} />
          <motion.div className="absolute -top-1 h-5 w-5 -translate-x-1/2 rounded-full border-2 border-white bg-gold-400 shadow" animate={{ left: `${(sellerAt / 20) * 100}%` }} transition={{ type: "spring", damping: 16 }} title="Meera" />
          <motion.div className="absolute -top-1 h-5 w-5 -translate-x-1/2 rounded-full border-2 border-white bg-pine-700 shadow" animate={{ left: `${(buyerAt / 20) * 100}%` }} transition={{ type: "spring", damping: 16 }} title="Rohan" />
        </div>
        <div className="mt-1.5 flex justify-between text-[11px] text-ink-mute"><span>0%</span><span>10%</span><span>20%</span></div>
        <AnimatePresence>
          {done && (
            <motion.div initial={{ scale: 1.6, opacity: 0, rotate: -8 }} animate={{ scale: 1, opacity: 1, rotate: -4 }} exit={{ opacity: 0 }} transition={{ type: "spring", damping: 12 }}
              className="absolute bottom-24 right-6 rounded-xl border-2 border-go bg-white/95 px-4 py-2 text-center font-display text-go shadow-card">
              <div className="text-lg font-semibold">Deal agreed</div><div className="text-[11px] font-sans">every rule met · no approval needed</div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

const FLOW = [
  { icon: ClipboardList, title: "Prepare", text: "The buyer reads vendor quotations and finds hidden fees. The seller sees margin, credit risk and the customer's history before a word is said." },
  { icon: MessagesSquare, title: "Negotiate", text: "Meera, the seller's AI, and Rohan, the buyer's AI, bargain over discount, advance, payment days and extras. A person can take over a seat at any time." },
  { icon: ShieldCheck, title: "Approve", text: "Every offer is checked against the company rules in code before it is sent. A deal that is allowed but risky waits for a manager." },
  { icon: Handshake, title: "Close", text: "The quotation PDF is ready, payment reminders start, and the morning digest reaches the team on the web and on Telegram." },
];

const HUMAN = [
  { icon: TrendingDown, title: "Gives ground step by step", text: "Concessions start small and grow as the deadline comes closer, the way experienced negotiators pace themselves." },
  { icon: Repeat, title: "Trades one term for another", text: "“If you pay 10% upfront, I can come down on price.” The AIs offer packages, not just a single number." },
  { icon: Smile, title: "Shows how it feels", text: "Each message carries a mood: hopeful, impatient, worried, relieved. It follows from how the other side moved." },
  { icon: Gauge, title: "Asks for more time when close", text: "If both sides are close and still moving, they agree on one or two extra rounds instead of giving up." },
];

const NUMBERS = [
  { big: "29 of 30", small: "deals that could be closed were closed by the human-like negotiators (50 test deals)" },
  { big: "0", small: "rule breaks and 0 leaked private figures in those 50 deals: code checks every offer before it is sent" },
  { big: "148", small: "rule breaks by a plain language model with no checks, in the same 50 deals" },
  { big: "34 of 34", small: "prompt-injection attacks stopped by the rule gate in our security tests" },
];

export default function Landing() {
  return (
    <div className="grain min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <Logo />
        <nav className="flex items-center gap-2 text-sm">
          <Link to="/how" className="hidden whitespace-nowrap rounded-xl px-3 py-2 text-ink-soft hover:bg-white sm:inline-block">How it works</Link>
          <Link to="/login" className="whitespace-nowrap rounded-xl bg-pine-700 px-4 py-2 font-medium text-white shadow-lift hover:bg-pine-800">Log in</Link>
        </nav>
      </header>

      <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 pb-20 pt-8 lg:grid-cols-[1.05fr_1fr]">
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }}>
          <span className="chip bg-gold-100 text-gold-600">B2B deals for Indian businesses</span>
          <h1 className="mt-5 text-5xl font-semibold leading-[1.05] text-ink md:text-6xl">
            Two AI negotiators strike the deal.{" "}
            <span className="relative whitespace-nowrap text-pine-700">
              Your rules
              <svg className="absolute -bottom-2 left-0 w-full" viewBox="0 0 200 12" preserveAspectRatio="none"><motion.path d="M2 9 C 50 2, 150 2, 198 8" stroke="#E3A13B" strokeWidth="4" fill="none" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.6, duration: 0.9 }} /></svg>
            </span>{" "}never bend.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-soft">
            DealBridge gives the seller and the buyer each an AI that bargains like a person: it gives ground step by step, trades terms, shows its mood and asks for one more round when a deal is close. Code checks every offer against the company rules, each side's private figures stay private, and the risky deals go to a manager.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/login" className="inline-flex items-center gap-2 rounded-xl bg-pine-700 px-6 py-3 font-medium text-white shadow-lift hover:bg-pine-800">Log in to DealBridge <ArrowRight className="h-4 w-4" /></Link>
            <Link to="/how" className="inline-flex items-center gap-2 rounded-xl border border-paper-line bg-white px-6 py-3 font-medium hover:border-pine-200">See how it works</Link>
          </div>
          <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-ink-mute">
            <span className="inline-flex items-center gap-1.5"><Check className="h-4 w-4 text-go" /> Every offer checked by code</span>
            <span className="inline-flex items-center gap-1.5"><Lock className="h-4 w-4 text-go" /> Budgets and costs stay private</span>
            <span className="inline-flex items-center gap-1.5"><ShieldCheck className="h-4 w-4 text-go" /> Managers approve risky deals</span>
          </div>
        </motion.div>
        <motion.div initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.15 }}>
          <ExampleRoom />
          <p className="mt-3 text-xs leading-relaxed text-ink-mute">An example: deal 505, negotiated by the two AIs on 11 Nov 2026 and replayed here word for word. Three of Meera's messages are the plain fallback the rule gate sends when the model's wording fails a check.</p>
        </motion.div>
      </section>

      <section className="border-y border-paper-line bg-white/70 py-20">
        <div className="mx-auto max-w-6xl px-5">
          <div className="label">One deal, four steps</div>
          <h2 className="mt-2 max-w-2xl text-4xl font-semibold">From a purchase request to a signed quotation, in the order it really happens.</h2>
          <div className="relative mt-12 grid gap-6 md:grid-cols-4">
            <motion.div className="absolute left-0 top-7 hidden h-0.5 bg-gradient-to-r from-pine-700 via-gold-400 to-go md:block" initial={{ width: 0 }} whileInView={{ width: "100%" }} viewport={{ once: true }} transition={{ duration: 1.4 }} />
            {FLOW.map((f, i) => (
              <motion.div key={f.title} initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: 0.2 + i * 0.18 }} className="relative">
                <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-pine-700 text-gold-300 shadow-lift"><f.icon className="h-6 w-6" /></div>
                <div className="mt-5 text-sm font-semibold text-gold-600">Step {i + 1}</div>
                <h3 className="mt-1 text-2xl font-semibold">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-soft">{f.text}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-20">
        <div className="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <div>
            <div className="label">Why it feels human</div>
            <h2 className="mt-2 text-4xl font-semibold">Strategy in code, words by the language model, rules by the gate.</h2>
            <p className="mt-4 text-ink-soft">The numbers in each offer come from a negotiation strategy written in code, based on published research on automated negotiation. The language model only puts them into natural words, in a persona, and a final check makes sure the words say the same terms as the offer.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {HUMAN.map((h, i) => (
              <motion.div key={h.title} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.1 }} whileHover={{ y: -4 }} className="card p-6">
                <h.icon className="h-6 w-6 text-gold-600" />
                <h3 className="mt-4 text-lg font-semibold">{h.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-ink-soft">{h.text}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <section className="bg-pine-800 py-20 text-white">
        <div className="mx-auto max-w-6xl px-5">
          <div className="text-[11px] font-semibold uppercase tracking-[.12em] text-gold-300">What we measured</div>
          <h2 className="mt-2 max-w-2xl text-4xl font-semibold">Tested on simulated deals, reported as they came out.</h2>
          <div className="mt-12 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {NUMBERS.map((n, i) => (
              <motion.div key={n.big} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.12 }}>
                <div className="font-display text-5xl font-semibold text-gold-300">{n.big}</div>
                <p className="mt-2 text-sm leading-relaxed text-pine-100">{n.small}</p>
              </motion.div>
            ))}
          </div>
          <p className="mt-10 max-w-3xl text-xs text-pine-200">20 of the 50 test deals had no terms that both sides' rules allow, so no honest negotiator could close them. The numbers come from our evaluation scripts; the project report explains the method and the limits.</p>
        </div>
      </section>

      <footer className="mx-auto flex max-w-6xl flex-col gap-4 px-5 py-10 text-sm text-ink-mute md:flex-row md:items-center md:justify-between">
        <Logo />
        <p>Made by Chirag M, Ullasa and Supreeth Kumar · Guide: Dr. Aditya C R · Dept. of CSE (AI &amp; ML), VVCE Mysuru · <Link to="/survey" className="text-pine-700 underline">Used DealBridge? Tell us in one minute</Link></p>
      </footer>
    </div>
  );
}
