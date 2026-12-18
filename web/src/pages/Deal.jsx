// One deal, from start to end: the header, the four steps, and the live play of the AI turns.
// While it is an AI's turn this page asks the server for the next move (POST /advance) and shows "typing..." meanwhile.
import { motion } from "framer-motion";
import { ArrowLeft } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../auth";
import Stepper from "../components/Stepper";
import { Badge, useToast } from "../components/ui";
import { api, LANE, short, sleep } from "../lib";
import Approve from "./deal/Approve";
import Close from "./deal/Close";
import Prepare from "./deal/Prepare";
import Room from "./deal/Room";

const MIN_TYPING_MS = 1800; // even a fast (or reused) reply shows the typing dots for a moment, so people can read along

function defaultStep(deal) {
  return deal.phase === "negotiate" ? "negotiate" : deal.phase === "approve" ? "approve" : "close";
}

export default function Deal() {
  const { id } = useParams();
  const { user, lang } = useAuth();
  const toast = useToast();
  const [deal, setDeal] = useState(null);
  const [error, setError] = useState("");
  const [step, setStep] = useState(null); // null = follow the deal's own step
  const [typingSide, setTypingSide] = useState(null);
  const [paused, setPaused] = useState(false);
  const inFlight = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const load = () => api(`/api/deals/${id}?lang=${lang}`).then((d) => alive.current && setDeal(d)).catch((e) => setError(e.message));
  useEffect(() => { setDeal(null); setStep(null); }, [id]); // another deal: start from its own step
  useEffect(() => { load(); }, [id, lang]); // another language: same step, explanation fetched again in that language

  // The live play: one AI turn at a time, until it is a person's move or the deal is settled.
  useEffect(() => {
    if (!deal || paused || inFlight.current || deal.outcome !== "open" || deal.waiting_for?.kind !== "ai") return;
    inFlight.current = true;
    setTypingSide(deal.waiting_for.side);
    (async () => {
      const started = Date.now();
      try {
        const r = await api(`/api/deals/${deal.id}/advance`, { method: "POST" });
        await sleep(Math.max(0, MIN_TYPING_MS - (Date.now() - started)));
        if (!r.moved) await sleep(2500); // someone else is playing this turn right now; look again shortly
        if (!alive.current) return;
        // the talks just ended: stay in the room (its banner leads on), and reload once for the explanation in the chosen language
        if (r.deal.outcome !== "open") { setTypingSide(null); setStep((s) => s || "negotiate"); await load(); }
        else setDeal(r.deal);
      } catch (e) {
        if (alive.current) { toast(e.message, "stop"); setPaused(true); }
      } finally {
        inFlight.current = false;
        if (alive.current) setTypingSide(null);
      }
    })();
  }, [deal, paused]);

  // While waiting for another person (the other side, or a manager), look for their answer every few seconds.
  const w = deal?.waiting_for;
  const waitingOnOthers = deal && w && w.kind !== "ai" && !deal.my_turn;
  useEffect(() => {
    if (!waitingOnOthers) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [waitingOnOthers, id, lang]);

  if (error) return <div className="mx-auto max-w-3xl py-20 text-center"><h1 className="text-3xl font-semibold">That deal could not be opened.</h1><p className="mt-2 text-ink-soft">{error}</p><Link to="/app/deals" className="mt-4 inline-block text-pine-700 underline">Back to deals</Link></div>;
  if (!deal) return <div className="mx-auto max-w-6xl space-y-4"><div className="skeleton h-16" /><div className="skeleton h-20" /><div className="skeleton h-[60vh]" /></div>;

  const shown = step || defaultStep(deal);
  const onDeal = (d) => { setStep((s) => s || shown); setDeal(d); if (d.outcome !== "open") load(); }; // a change made here keeps this step on screen
  return (
    <div className="mx-auto max-w-[1400px] space-y-5">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <Link to="/app/deals" className="inline-flex items-center gap-1 text-sm text-ink-mute hover:text-ink"><ArrowLeft className="h-4 w-4" /> Deals</Link>
          <motion.h1 layoutId={`deal-${deal.id}`} className="mt-1 text-3xl font-semibold md:text-4xl">{deal.qty} × {deal.product}</motion.h1>
          <p className="mt-1 text-ink-soft">Deal {deal.id} · {deal.customer} buys from {deal.seller} · list {short(deal.list_value)} · you are on the {deal.side} side</p>
        </div>
        <div className="flex items-center gap-2"><Badge tone={LANE[deal.lane]?.tone}>{LANE[deal.lane]?.title}</Badge><Badge tone="mute">{deal.status_text}</Badge></div>
      </div>
      <Stepper deal={deal} value={shown} onChange={setStep} />
      <motion.div key={shown} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
        {shown === "prepare" && <Prepare deal={deal} user={user} />}
        {shown === "negotiate" && <Room deal={deal} onDeal={onDeal} typingSide={typingSide} paused={paused} setPaused={setPaused} goTo={setStep} />}
        {shown === "approve" && <Approve deal={deal} onDeal={onDeal} />}
        {shown === "close" && <Close deal={deal} onDeal={onDeal} />}
      </motion.div>
    </div>
  );
}
