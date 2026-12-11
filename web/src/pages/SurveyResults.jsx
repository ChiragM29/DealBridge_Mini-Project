// The survey's results, exactly as answered: per statement how many gave each score, the average and the share who agreed.
// Colours: a diverging scale (amber = disagree, grey = neutral, teal = agree), each arm checked with the dataviz validator.
import { motion } from "framer-motion";
import { ClipboardCheck, Download, Smartphone } from "lucide-react";
import { useEffect, useState } from "react";
import { Card, Empty, useToast } from "../components/ui";
import { api } from "../lib";

const COLORS = ["#B07A0C", "#D9B061", "#D8D2C6", "#6BBFB2", "#0B7F71"];
const NAMES = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"];
const INK = ["#fff", "#16201C", "#16201C", "#16201C", "#fff"]; // the label inside each block, by the block's lightness

function Split({ counts, n }) {
  return (
    <div className="flex h-7 w-full gap-0.5 overflow-hidden rounded" role="img" aria-label={NAMES.map((name, i) => `${name}: ${counts[i]}`).join(", ")}>
      {counts.map((c, i) => c > 0 && (
        <motion.div key={i} initial={{ width: 0 }} animate={{ width: `${(c / n) * 100}%` }} transition={{ duration: 0.6, delay: i * 0.05 }}
          className="flex h-full items-center rounded-[4px] px-1.5 text-[11px] font-semibold" style={{ background: COLORS[i], color: INK[i] }} title={`${NAMES[i]}: ${c} of ${n}`}>
          {c / n >= 0.12 ? `${Math.round((c / n) * 100)}%` : ""}
        </motion.div>
      ))}
    </div>
  );
}

export default function SurveyResults() {
  const toast = useToast();
  const [r, setR] = useState(null);
  const [table, setTable] = useState(false);
  useEffect(() => {
    const load = () => api("/api/survey/results").then(setR).catch((e) => toast(e.message, "stop"));
    load();
    const t = setInterval(load, 10000); // new answers appear while classmates fill it in
    return () => clearInterval(t);
  }, []);
  if (!r) return <div className="mx-auto max-w-5xl space-y-4"><div className="skeleton h-24" /><div className="skeleton h-72" /></div>;
  const link = `${window.location.origin}/survey`;
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Step 4 · Close and track</div>
          <h1 className="mt-1 text-4xl font-semibold">Classmate survey</h1>
          <p className="mt-1 text-ink-soft">One minute, no names. The numbers below are exactly as answered, for the report.</p>
        </div>
        <a href="/api/survey.csv" className="inline-flex items-center gap-2 self-start rounded-xl border border-paper-line bg-white px-4 py-2 text-sm font-medium hover:border-pine-200"><Download className="h-4 w-4" /> Download all answers (CSV)</a>
      </div>

      <Card className="flex flex-col gap-4 p-5 md:flex-row md:items-center md:justify-between">
        <div className="flex items-start gap-3">
          <Smartphone className="mt-1 h-5 w-5 text-pine-700" />
          <div>
            <div className="font-semibold">Ask people to open the survey</div>
            <div className="text-sm text-ink-soft">On this laptop: <a className="text-pine-700 underline" href="/survey" target="_blank" rel="noreferrer">{link}</a></div>
            {r.share.wifi && <div className="text-sm text-ink-soft">On phones on the same Wi-Fi: <b>{r.share.wifi}</b>{!r.share.open_to_wifi && <span className="text-warn"> (start the site with HOST=0.0.0.0 first)</span>}</div>}
          </div>
        </div>
        <div className="text-right"><div className="font-display text-5xl font-semibold">{r.responses}</div><div className="text-xs text-ink-mute">answers so far</div></div>
      </Card>

      {r.responses === 0 ? <Empty icon={ClipboardCheck} title="No answers yet.">After a presentation, ask classmates to open the survey link. Their ratings appear here within seconds.</Empty> : (
        <>
          <Card className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xl font-semibold">The five statements</h2>
              <button onClick={() => setTable(!table)} className="text-xs font-medium text-ink-mute hover:text-ink">{table ? "Show bars" : "Show table"}</button>
            </div>
            <div className="mt-2 flex flex-wrap gap-3">{NAMES.map((name, i) => <span key={name} className="inline-flex items-center gap-1.5 text-xs text-ink-soft"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: COLORS[i] }} />{name}</span>)}</div>
            {table ? (
              <table className="mt-4 w-full text-sm">
                <thead><tr className="text-left text-xs text-ink-mute"><th className="py-1.5 font-medium">Statement</th>{[1, 2, 3, 4, 5].map((v) => <th key={v} className="py-1.5 text-right font-medium">{v}</th>)}<th className="py-1.5 text-right font-medium">Average</th><th className="py-1.5 text-right font-medium">Agree</th></tr></thead>
                <tbody>{r.questions.map((x) => <tr key={x.key} className="border-t border-paper-line tabular-nums"><td className="py-2 pr-3">{x.text}</td>{x.counts.map((c, i) => <td key={i} className="py-2 text-right">{c}</td>)}<td className="py-2 text-right">{x.average?.toFixed(2)}</td><td className="py-2 text-right">{Math.round(x.agree_share * 100)}%</td></tr>)}</tbody>
              </table>
            ) : (
              <div className="mt-5 space-y-5">
                {r.questions.map((x) => (
                  <div key={x.key}>
                    <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm"><span>{x.text}</span><span className="shrink-0 text-ink-mute"><b className="text-ink">{x.average?.toFixed(1)}</b> of 5 · {Math.round(x.agree_share * 100)}% agree</span></div>
                    <Split counts={x.counts} n={x.n} />
                  </div>
                ))}
              </div>
            )}
          </Card>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-5">
              <h2 className="text-xl font-semibold">What felt most human</h2>
              <ul className="mt-3 space-y-2 text-sm">
                {Object.entries(r.most_human).sort((a, b) => b[1] - a[1]).map(([k, c]) => (
                  <li key={k} className="flex items-center gap-3"><span className="w-56 shrink-0 text-ink-soft">{r.labels.most_human[k]}</span><span className="h-2 flex-1 rounded-full bg-paper-deep"><span className="block h-2 rounded-full bg-pine-400" style={{ width: `${r.responses ? (c / r.responses) * 100 : 0}%` }} /></span><span className="w-6 text-right tabular-nums">{c}</span></li>
                ))}
              </ul>
            </Card>
            <Card className="p-5">
              <h2 className="text-xl font-semibold">Comments ({r.comments.length})</h2>
              <ul className="mt-3 max-h-72 space-y-2 overflow-y-auto text-sm">{r.comments.map((c, i) => <li key={i} className="rounded-xl bg-paper px-3 py-2"><span className="text-ink-soft">{c.text}</span>{c.who && <span className="ml-2 text-xs text-ink-mute">· {r.labels.who[c.who] || c.who}</span>}</li>)}</ul>
              {!r.comments.length && <p className="mt-3 text-sm text-ink-mute">No comments yet.</p>}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
