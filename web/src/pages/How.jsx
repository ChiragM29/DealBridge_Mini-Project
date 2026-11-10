// How it works, in plain words: who decides the numbers, who writes the words, and what keeps both inside the rules.
import { motion } from "framer-motion";
import { ArrowRight, Brain, Database, Lock, MessageSquareText, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Shell";

const LAYERS = [
  { icon: Brain, title: "1. Strategy, in code", text: "Decides the next offer: concede step by step as the rounds run out, answer the other side's moves in kind, trade one term for another, and ask for an extra round when close. No language model is involved here." },
  { icon: Database, title: "2. Company rules, retrieved", text: "Each side's rule handbook is searched (RAG with ChromaDB) so the agent knows and can cite the rules that apply to this offer." },
  { icon: MessageSquareText, title: "3. Words, by the language model", text: "Groq's gpt-oss-120b, or a local model through Ollama, turns the chosen offer into a natural message in the persona of Meera or Rohan, with the mood the strategy picked." },
  { icon: ShieldCheck, title: "4. The gate, in code", text: "Before anything is sent, code checks the terms against every rule, checks that the words say the same terms, and that no private figure leaks. A failed message is replaced by a safe one." },
  { icon: Lock, title: "5. Each side sees only its own", text: "The seller's costs and the buyer's budget never reach the other side. Risky but allowed deals wait for the right manager." },
];

export default function How() {
  return (
    <div className="grain min-h-screen">
      <header className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5"><Link to="/"><Logo /></Link><Link to="/login" className="rounded-xl bg-pine-700 px-4 py-2 text-sm font-medium text-white">Try the demo</Link></header>
      <main className="mx-auto max-w-5xl px-5 pb-20 pt-6">
        <h1 className="text-5xl font-semibold">How DealBridge works</h1>
        <p className="mt-4 max-w-2xl text-lg text-ink-soft">Every message in a negotiation goes through the same five layers, in this order.</p>
        <div className="mt-10 space-y-4">
          {LAYERS.map((l, i) => (
            <motion.div key={l.title} initial={{ opacity: 0, x: -16 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.08 }} className="card flex items-start gap-5 p-6">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-pine-700 text-gold-300"><l.icon className="h-6 w-6" /></span>
              <div><h2 className="text-2xl font-semibold">{l.title}</h2><p className="mt-1 leading-relaxed text-ink-soft">{l.text}</p></div>
            </motion.div>
          ))}
        </div>
        <p className="mt-10 text-sm text-ink-mute">Built with free tools: Python, FastAPI, LangGraph, ChromaDB, scikit-learn, React, Tailwind CSS and Framer Motion.</p>
        <Link to="/login" className="mt-6 inline-flex items-center gap-2 rounded-xl bg-pine-700 px-6 py-3 font-medium text-white shadow-lift">Try the live demo <ArrowRight className="h-4 w-4" /></Link>
      </main>
    </div>
  );
}
