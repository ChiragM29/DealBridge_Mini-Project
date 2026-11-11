// The one-minute classmate survey (/survey): no login and no names, just five ratings, one choice and an optional comment.
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Shell";
import { Button } from "../components/ui";
import { api } from "../lib";

const SCALE = [
  { v: 1, label: "Strongly disagree" }, { v: 2, label: "Disagree" }, { v: 3, label: "Neutral" }, { v: 4, label: "Agree" }, { v: 5, label: "Strongly agree" },
];

export default function Survey() {
  const [q, setQ] = useState(null);
  const [answers, setAnswers] = useState({});
  const [mostHuman, setMostHuman] = useState("");
  const [who, setWho] = useState("student");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  useEffect(() => { api("/api/survey/questions").then(setQ).catch((e) => setError(e.message)); }, []);
  const missing = q ? q.questions.filter((x) => !answers[x.key]).length : 5;

  const send = async () => {
    setBusy(true); setError("");
    try { await api("/api/survey", { method: "POST", body: { answers, most_human: mostHuman, who, comment } }); setDone(true); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="grain min-h-screen">
      <header className="mx-auto flex max-w-2xl items-center justify-between px-5 py-5"><Link to="/"><Logo /></Link><span className="text-xs text-ink-mute">about one minute</span></header>
      <main className="mx-auto max-w-2xl px-5 pb-16">
        <AnimatePresence mode="wait">
          {done ? (
            <motion.div key="done" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} className="card mt-6 p-8 text-center">
              <CheckCircle2 className="mx-auto h-12 w-12 text-go" />
              <h1 className="mt-3 text-3xl font-semibold">Thank you!</h1>
              <p className="mt-2 text-ink-soft">Your answers are saved. They go into our project report exactly as given.</p>
              <Button variant="ghost" className="mt-5" onClick={() => { setDone(false); setAnswers({}); setMostHuman(""); setComment(""); }}>Answer for another person</Button>
            </motion.div>
          ) : (
            <motion.div key="form" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <h1 className="text-4xl font-semibold">How did DealBridge feel?</h1>
              <p className="mt-2 text-ink-soft">You just saw two AIs negotiate a business deal. Tell us honestly what you think. We do not ask for your name.</p>
              {!q && !error && <div className="skeleton mt-6 h-96" />}
              {q && (
                <div className="mt-6 space-y-4">
                  {q.questions.map((x, i) => (
                    <div key={x.key} className="card p-4">
                      <div className="text-sm font-medium"><span className="mr-1 text-gold-600">{i + 1}.</span>{x.text}</div>
                      <div className="mt-3 grid grid-cols-5 gap-1.5">
                        {SCALE.map((s) => (
                          <button key={s.v} onClick={() => setAnswers((a) => ({ ...a, [x.key]: s.v }))} title={s.label}
                            className={`rounded-xl border px-1 py-2 text-center transition ${answers[x.key] === s.v ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white hover:border-pine-200"}`}>
                            <div className="font-display text-lg font-semibold">{s.v}</div>
                            <div className="text-[10px] leading-tight opacity-80">{s.label}</div>
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                  <div className="card p-4">
                    <div className="text-sm font-medium">What made the negotiation feel most human? <span className="text-ink-mute">(optional)</span></div>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {Object.entries(q.most_human).map(([k, label]) => (
                        <button key={k} onClick={() => setMostHuman(mostHuman === k ? "" : k)} className={`chip border ${mostHuman === k ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white text-ink-soft"}`}>{label}</button>
                      ))}
                    </div>
                  </div>
                  <div className="card p-4">
                    <div className="text-sm font-medium">You are</div>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {Object.entries(q.who).map(([k, label]) => (
                        <button key={k} onClick={() => setWho(k)} className={`chip border ${who === k ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white text-ink-soft"}`}>{label}</button>
                      ))}
                    </div>
                    <textarea className="input mt-4 min-h-[80px] resize-none" maxLength={500} placeholder="What should we improve? (optional, no names please)" value={comment} onChange={(e) => setComment(e.target.value)} />
                  </div>
                  {error && <p className="text-sm text-stop">{error}</p>}
                  <Button size="lg" className="w-full" onClick={send} loading={busy} disabled={missing > 0}>
                    <Send className="h-4 w-4" /> {missing > 0 ? `Rate ${missing} more statement${missing > 1 ? "s" : ""}` : "Send my answers"}
                  </Button>
                </div>
              )}
              {error && !q && <p className="mt-6 text-sm text-stop">{error}</p>}
            </motion.div>
          )}
        </AnimatePresence>
      </main>
    </div>
  );
}
