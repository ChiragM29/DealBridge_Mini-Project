// The charts. Colours: amber for the seller (Meera) and teal for the buyer (Rohan), checked for colour-blind readers with the
// dataviz palette validator (worst pair Delta E 11.2, contrast above 3:1 on white). Health zones use the status colours with words.
import { useState } from "react";
import { Area, Bar, CartesianGrid, ComposedChart, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { short } from "../lib";
import { Tabs } from "./ui";

export const SERIES = { seller: "#B97800", buyer: "#00897A", muted: "#C9C2B3" };
const GRID = "#EFEBE2";
const AXIS = { fontSize: 11, fill: "#6F7F7A" };

function Key({ color, label, box }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-soft">
      {box ? <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} /> : <span className="h-0.5 w-4 rounded-full" style={{ background: color }} />}
      {label}
    </span>
  );
}

function Tip({ active, payload, label, title, unit = "", fmt }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-paper-line bg-white px-3 py-2 text-xs shadow-card">
      <div className="mb-1 text-ink-mute">{title ? title(label) : label}</div>
      {payload.filter((p) => p.value != null).map((p) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="h-0.5 w-3 rounded-full" style={{ background: p.color || p.stroke }} />
          <span className="font-semibold text-ink tabular-nums">{fmt ? fmt(p.value) : `${+(+p.value).toFixed(1)}${unit}`}</span>
          <span className="text-ink-mute">{p.name}</span>
        </div>
      ))}
    </div>
  );
}

const ring = (color) => ({ r: 4, fill: color, stroke: "#fff", strokeWidth: 2 });

// How the two sides' offers moved, round by round, on one term at a time.
const TERMS = [{ id: "discount", label: "Discount", unit: "%" }, { id: "advance", label: "Advance", unit: "%" }, { id: "days", label: "Days to pay", unit: " d" }];
export function ConvergenceChart({ chart, height = 220 }) {
  const [term, setTerm] = useState("discount");
  const [table, setTable] = useState(false);
  const t = TERMS.find((x) => x.id === term);
  const rounds = [...new Set(chart.map((c) => c.round))];
  const data = rounds.map((r) => {
    const row = { round: r };
    chart.filter((c) => c.round === r).forEach((c) => { row[c.side] = c[term]; });
    return row;
  });
  const last = (side) => [...chart].reverse().find((c) => c.side === side)?.[term];
  if (!chart.length) return <div className="flex h-40 items-center justify-center text-sm text-ink-mute">The chart starts with the first offer.</div>;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Tabs tabs={TERMS} value={term} onChange={setTerm} />
        <button onClick={() => setTable(!table)} className="text-xs font-medium text-ink-mute hover:text-ink">{table ? "Show chart" : "Show table"}</button>
      </div>
      <div className="mb-2 flex gap-4">
        <Key color={SERIES.seller} label={`Seller · ${last("seller") != null ? `now ${last("seller")}${t.unit}` : "no offer yet"}`} />
        <Key color={SERIES.buyer} label={`Buyer · ${last("buyer") != null ? `now ${last("buyer")}${t.unit}` : "no offer yet"}`} />
      </div>
      {table ? (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-ink-mute"><th className="py-1 font-medium">Round</th><th className="py-1 text-right font-medium">Seller</th><th className="py-1 text-right font-medium">Buyer</th></tr></thead>
          <tbody>{data.map((r) => <tr key={r.round} className="border-t border-paper-line tabular-nums"><td className="py-1.5">{r.round}</td><td className="py-1.5 text-right">{r.seller ?? "–"}{r.seller != null && t.unit}</td><td className="py-1.5 text-right">{r.buyer ?? "–"}{r.buyer != null && t.unit}</td></tr>)}</tbody>
        </table>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="round" tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} tickFormatter={(r) => `R${r}`} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} width={44} tickFormatter={(v) => `${v}${t.unit.trim()}`} domain={["auto", "auto"]} />
            <Tooltip content={<Tip unit={t.unit} title={(r) => `Round ${r}`} />} cursor={{ stroke: "#AFC8BF", strokeWidth: 1 }} />
            <Line type="monotone" dataKey="seller" name="seller" stroke={SERIES.seller} strokeWidth={2} dot={ring(SERIES.seller)} activeDot={{ ...ring(SERIES.seller), r: 6 }} connectNulls isAnimationActive animationDuration={700} />
            <Line type="monotone" dataKey="buyer" name="buyer" stroke={SERIES.buyer} strokeWidth={2} dot={ring(SERIES.buyer)} activeDot={{ ...ring(SERIES.buyer), r: 6 }} connectNulls isAnimationActive animationDuration={700} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}

// The seller's margin at every discount, with the rule zones behind it and the offer being looked at marked.
const ZONE = { green: { fill: "#1F8A5B", word: "Safe" }, yellow: { fill: "#C58A12", word: "Borderline" }, red: { fill: "#C2412D", word: "Risky" } };
export function MarginCurve({ curve, discount, height = 230 }) {
  const zones = [];
  curve.forEach((p, i) => {
    const prev = zones[zones.length - 1];
    if (prev && prev.color === p.color) prev.to = p.discount;
    else zones.push({ color: p.color, from: i ? (curve[i - 1].discount + p.discount) / 2 : p.discount, to: p.discount });
  });
  zones.forEach((z, i) => { if (zones[i + 1]) z.to = zones[i + 1].from; });
  const here = curve.reduce((best, p) => (Math.abs(p.discount - discount) < Math.abs(best.discount - discount) ? p : best), curve[0] || {});
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-4">
        {Object.entries(ZONE).filter(([c]) => zones.some((z) => z.color === c)).map(([c, z]) => <Key key={c} box color={`${z.fill}33`} label={`${z.word} under the seller rules`} />)}
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={curve} margin={{ top: 18, right: 12, bottom: 0, left: -12 }}>
          {zones.map((z, i) => <ReferenceArea key={i} x1={z.from} x2={z.to} fill={ZONE[z.color]?.fill} fillOpacity={0.1} strokeOpacity={0} ifOverflow="hidden" />)}
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="discount" type="number" domain={["dataMin", "dataMax"]} tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} tickFormatter={(v) => `${v}%`} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={44} tickFormatter={(v) => `${v}%`} />
          <Tooltip content={<Tip title={(d) => `At ${d}% off`} fmt={(v) => `${v.toFixed(1)}% margin`} />} cursor={{ stroke: "#AFC8BF" }} />
          <ReferenceLine y={10} stroke="#C2412D" strokeOpacity={0.5} label={{ value: "10% margin floor", position: "insideTopRight", fontSize: 10, fill: "#6F7F7A" }} />
          <Line type="monotone" dataKey="margin" name="margin" stroke={SERIES.seller} strokeWidth={2} dot={false} isAnimationActive animationDuration={600} />
          {here && <ReferenceLine x={here.discount} stroke="#16201C" strokeOpacity={0.35} label={{ value: `this offer: ${here.margin}%`, position: "top", fontSize: 11, fill: "#16201C" }} />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

// Deals won and lost each month (won highlighted, lost in grey).
export function MonthlyChart({ monthly, height = 240 }) {
  const data = monthly.map((m) => ({ ...m, label: new Date(m.month + "-01").toLocaleDateString("en-IN", { month: "short", year: "2-digit" }) }));
  return (
    <div>
      <div className="mb-2 flex gap-4"><Key box color={SERIES.buyer} label="Won" /><Key box color={SERIES.muted} label="Lost" /></div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -18 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} interval="preserveStartEnd" minTickGap={18} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} />
          <Tooltip content={<Tip fmt={(v) => `${v} deals`} />} cursor={{ fill: "#EEF3F1" }} />
          <Bar dataKey="won" name="won" stackId="a" fill={SERIES.buyer} stroke="#fff" strokeWidth={2} maxBarSize={24} />
          <Bar dataKey="lost" name="lost" stackId="a" fill={SERIES.muted} stroke="#fff" strokeWidth={2} maxBarSize={24} radius={[4, 4, 0, 0]} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

// Money expected each week: all of it, and the part from deals already won.
export function ForecastChart({ weeks, height = 240 }) {
  return (
    <div>
      <div className="mb-2 flex gap-4"><Key color={SERIES.buyer} label="All money expected" /><Key color={SERIES.seller} label="From deals already won" /></div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={weeks} margin={{ top: 8, right: 8, bottom: 0, left: 4 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="week" tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={16} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => (v ? `${Math.round(v / 1e5)} L` : "0")} />
          <Tooltip content={<Tip title={(w) => `Week of ${w}`} fmt={(v) => short(v)} />} cursor={{ stroke: "#AFC8BF" }} />
          <Area type="monotone" dataKey="total" name="all expected" stroke={SERIES.buyer} strokeWidth={2} fill={SERIES.buyer} fillOpacity={0.1} dot={false} />
          <Line type="monotone" dataKey="won" name="from won deals" stroke={SERIES.seller} strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
