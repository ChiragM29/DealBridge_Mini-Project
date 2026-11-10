// The audit log: every move the rules stopped, every safe fallback, refused permission and manager decision, newest first.
import { AnimatePresence, motion } from "framer-motion";
import { ScrollText } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Card, Empty } from "../components/ui";
import { api } from "../lib";

const TONE = { blocked_ai_move: "warn", fallback_used: "mute", blocked_human_move: "warn", permission_denied: "stop", manager_decision: "pine", login_failed: "stop" };

// The database keeps UTC (SQLite CURRENT_TIMESTAMP); people read their own clock.
function localTime(ts) {
  const d = new Date(String(ts).replace(" ", "T") + "Z");
  return isNaN(d) ? ts : d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function detail(raw) {
  try {
    const d = JSON.parse(raw || "{}");
    const parts = [];
    if (d.round) parts.push(`round ${d.round}`);
    if (d.problems?.length) parts.push(d.problems.join(" "));
    if (d.tried) parts.push(`tried to ${d.tried}`);
    if (d.approved !== undefined) parts.push(d.approved ? "approved" : "rejected");
    return parts.join(" · ") || "";
  } catch { return raw || ""; }
}

export default function Audit() {
  const [data, setData] = useState(null);
  const [event, setEvent] = useState("");
  useEffect(() => { api(`/api/audit${event ? `?event=${event}` : ""}`).then(setData); }, [event]);
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Step 4 · Close and track</div>
      <h1 className="mt-1 text-4xl font-semibold">Audit log</h1>
      <p className="mt-1 text-ink-soft">What the guard rails did. A blocked AI move never reaches the other side: a safe offer made by code is sent instead.</p>
      <div className="mt-5 flex flex-wrap gap-2">
        <button onClick={() => setEvent("")} className={`chip border ${!event ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white"}`}>All</button>
        {data && Object.entries(data.labels).map(([k, label]) => (
          <button key={k} onClick={() => setEvent(k)} className={`chip border ${event === k ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white"}`}>{label} <span className="opacity-70">{data.counts[k] || 0}</span></button>
        ))}
      </div>
      <Card className="mt-5 overflow-hidden">
        {!data && <div className="skeleton m-4 h-64" />}
        {data && data.rows.length === 0 && <div className="p-6"><Empty icon={ScrollText} title="Nothing recorded yet." /></div>}
        {data && data.rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-paper text-left text-xs text-ink-mute"><tr><th className="px-4 py-2.5 font-medium">When</th><th className="px-4 py-2.5 font-medium">What</th><th className="px-4 py-2.5 font-medium">Who</th><th className="px-4 py-2.5 font-medium">Deal</th><th className="px-4 py-2.5 font-medium">Details</th></tr></thead>
              <tbody>
                <AnimatePresence initial={false}>
                  {data.rows.map((r, i) => (
                    <motion.tr key={r.log_id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: Math.min(i, 20) * 0.015 }} className="border-t border-paper-line align-top">
                      <td className="whitespace-nowrap px-4 py-2.5 tabular-nums text-ink-mute">{localTime(r.ts)}</td>
                      <td className="px-4 py-2.5"><Badge tone={TONE[r.event] || "mute"}>{data.labels[r.event] || r.event}</Badge></td>
                      <td className="px-4 py-2.5">{r.actor}</td>
                      <td className="px-4 py-2.5">{r.deal_id ? <Link className="text-pine-700 hover:underline" to={`/app/deals/${r.deal_id}`}>{r.deal_id}</Link> : "–"}</td>
                      <td className="max-w-md px-4 py-2.5 text-xs text-ink-soft">{detail(r.detail)}</td>
                    </motion.tr>
                  ))}
                </AnimatePresence>
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
