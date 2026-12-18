// Step 4 for the Sales Manager: how sales are going, the money expected in the coming weeks, payments still due and odd deals.
import { motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Clock3, IndianRupee, Percent, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ForecastChart, MonthlyChart } from "../components/charts";
import { Card, fadeUp, Stat, stagger, useToast } from "../components/ui";
import { api, rupees, short } from "../lib";

export default function Insights() {
  const toast = useToast();
  const [d, setD] = useState(null);
  useEffect(() => { api("/api/dashboard").then(setD).catch((e) => toast(e.message, "stop")); }, []);
  if (!d) return <div className="mx-auto max-w-6xl space-y-4"><div className="skeleton h-24" /><div className="grid grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-28" />)}</div><div className="skeleton h-80" /></div>;
  const k = d.kpis, f = d.forecast;
  return (
    <motion.div variants={stagger} initial="hidden" animate="show" className="mx-auto max-w-6xl space-y-6">
      <motion.div variants={fadeUp}>
        <div className="label">Step 4 · Close and track</div>
        <h1 className="mt-1 text-4xl font-semibold">Insights</h1>
        <p className="mt-1 text-ink-soft">Your company's own deals: its past ones plus the ones negotiated here.</p>
      </motion.div>
      <motion.div variants={fadeUp} className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Win rate" value={k.win_rate == null ? "–" : k.win_rate * 100} format={(v) => `${v.toFixed(0)}%`} icon={CheckCircle2} tone="go" hint={`${k.won} won, ${k.lost} lost`} />
        <Stat label="Average margin" value={k.avg_margin ?? "–"} format={(v) => `${v.toFixed(1)}%`} icon={Percent} hint="on won deals" />
        <Stat label="Revenue won" value={k.revenue_won} format={(v) => short(v)} icon={IndianRupee} tone="gold" />
        <Stat label="Still to collect" value={k.pending_amount} format={(v) => short(v)} icon={Wallet} tone="warn" hint={`${k.pending_count} deals · ${k.overdue_count} overdue`} />
      </motion.div>
      <div className="grid gap-6 lg:grid-cols-2">
        <motion.div variants={fadeUp}><Card className="p-5"><h2 className="text-xl font-semibold">Deals won and lost each month</h2><p className="mb-3 text-xs text-ink-mute">{k.avg_days_late == null ? "No payment has been recorded yet." : `Customers pay ${Math.round(k.avg_days_late)} days late on average.`}</p><MonthlyChart monthly={d.monthly} /></Card></motion.div>
        <motion.div variants={fadeUp}>
          <Card className="p-5">
            <h2 className="text-xl font-semibold">Cash expected, week by week</h2>
            {f ? (
              <>
                <p className="mb-3 text-xs text-ink-mute">Forecast made on {new Date(f.origin).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })} by the cash-flow model{f.actual ? ", with what really arrived" : ""}.</p>
                <ForecastChart weeks={f.weeks} />
                <div className="mt-4 grid grid-cols-3 gap-2 text-center text-sm">
                  {Object.entries(f.totals).map(([span, v]) => (
                    <div key={span} className="rounded-xl bg-paper p-2.5"><div className="text-[11px] text-ink-mute">next {span}</div><div className="font-semibold">{short(v)}</div>{f.actual && <div className="text-[11px] text-ink-mute">actual {short(f.actual[span])}</div>}</div>
                  ))}
                </div>
              </>
            ) : <p className="py-10 text-center text-sm text-ink-mute">Not enough payment history yet for a forecast.</p>}
          </Card>
        </motion.div>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <motion.div variants={fadeUp}>
          <Card className="p-5">
            <div className="flex items-center gap-2"><Clock3 className="h-4 w-4 text-warn" /><h2 className="text-xl font-semibold">Payments still due</h2></div>
            <table className="mt-3 w-full text-sm">
              <thead><tr className="text-left text-xs text-ink-mute"><th className="pb-2 font-medium">Deal</th><th className="pb-2 font-medium">Customer</th><th className="pb-2 text-right font-medium">Balance</th><th className="pb-2 text-right font-medium">Due</th></tr></thead>
              <tbody>{d.pending.map((p) => <tr key={p.Deal} className="border-t border-paper-line"><td className="py-2"><Link className="text-pine-700 hover:underline" to={`/app/deals/${p.Deal}`}>{p.Deal}</Link></td><td className="py-2">{p.Customer}</td><td className="py-2 text-right tabular-nums">{rupees(p["Balance (Rs)"])}</td><td className={`py-2 text-right ${p["Days overdue"] > 0 ? "text-stop" : ""}`}>{p["Due date"]}{p["Days overdue"] > 0 ? ` (${p["Days overdue"]} d late)` : ""}</td></tr>)}</tbody>
            </table>
            {!d.pending.length && <p className="py-6 text-center text-sm text-ink-mute">Nothing is waiting to be paid.</p>}
          </Card>
        </motion.div>
        <motion.div variants={fadeUp}>
          <Card className="p-5">
            <div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-gold-600" /><h2 className="text-xl font-semibold">Deals that look unusual</h2></div>
            <p className="mt-0.5 text-xs text-ink-mute">Found by an isolation-forest model; worth a second look, not proof of a problem.</p>
            <ul className="mt-3 space-y-2">{d.unusual.slice(0, 6).map((u) => <li key={u.Deal} className="rounded-xl bg-paper px-3 py-2 text-sm"><div className="flex justify-between"><span className="font-medium">Deal {u.Deal} · {u.Customer}</span><span className="text-xs text-ink-mute">{u.Created}</span></div><div className="text-xs text-ink-soft">{u.Why}</div></li>)}</ul>
            {!d.unusual.length && <p className="py-6 text-center text-sm text-ink-mute">{d.notes?.unusual || "None of your deals looks unusual."}</p>}
          </Card>
        </motion.div>
      </div>
    </motion.div>
  );
}
