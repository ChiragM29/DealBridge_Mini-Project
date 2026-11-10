// Step 1 for the buyer: read vendor quotations (PDF or a phone photo), find the fees hidden in the small print, compare real totals.
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Crown, FileSearch, ScanLine, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, Empty, Field, useToast } from "../components/ui";
import { api, rupees, short } from "../lib";

const LISTED = "#00897A", HIDDEN = "#B97800";

function Compare({ rows }) {
  const max = Math.max(...rows.map((r) => r.total));
  return (
    <Card className="p-5">
      <h2 className="text-xl font-semibold">What each quote really costs</h2>
      <div className="mb-4 mt-1 flex gap-4 text-xs text-ink-soft">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: LISTED }} />the vendor's total</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: HIDDEN }} />fees hidden in the small print</span>
      </div>
      <div className="space-y-4">
        {rows.map((r, i) => (
          <div key={r.quote}>
            <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
              <span className="flex items-center gap-1.5 font-medium">{r.rank_by_total === 1 && <Crown className="h-4 w-4 text-gold-600" />}{r.vendor}</span>
              <span className="tabular-nums"><b>{rupees(r.total)}</b>{r.within_budget === false && <Badge tone="stop" className="ml-2">over budget</Badge>}</span>
            </div>
            <div className="flex h-7 gap-0.5" title={`${r.vendor}: ${rupees(r.headline)} + hidden ${rupees(r.hidden)}`}>
              <motion.div className="flex h-full items-center rounded-l-md px-2 text-[11px] font-medium text-white" style={{ background: LISTED }} initial={{ width: 0 }} animate={{ width: `${(r.headline / max) * 100}%` }} transition={{ delay: i * 0.15, duration: 0.7 }}>{short(r.headline)}</motion.div>
              {r.hidden > 0 && <motion.div className="h-full rounded-r-md" style={{ background: HIDDEN }} initial={{ width: 0 }} animate={{ width: `${(r.hidden / max) * 100}%` }} transition={{ delay: 0.5 + i * 0.15, duration: 0.6 }} title={`hidden ${rupees(r.hidden)}`} />}
            </div>
            <div className="mt-0.5 text-[11px] text-ink-mute">ranked {r.rank_by_headline} by the vendor's own total, {r.rank_by_total} by the real total{r.hidden > 0 ? ` · ${rupees(r.hidden)} hidden` : ""}</div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function QuoteCard({ q, index }) {
  const [lines, setLines] = useState(false);
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.1 }}>
      <Card className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div><div className="text-xs text-ink-mute">{q.name}</div><h3 className="text-xl font-semibold">{q.vendor || "Unknown vendor"}</h3></div>
          <Badge tone="mute"><ScanLine className="h-3 w-3" />{q.method}{q.confidence != null ? ` · ${Math.round(q.confidence * 100)}% sure` : ""} · {q.seconds.toFixed(1)} s</Badge>
        </div>
        <div className="mt-4 grid grid-cols-3 gap-2 text-center text-sm">
          <div className="rounded-xl bg-paper p-2"><div className="text-[11px] text-ink-mute">They say</div><div className="font-semibold">{short(q.headline)}</div></div>
          <div className={`rounded-xl p-2 ${q.hidden > 0 ? "bg-gold-50" : "bg-paper"}`}><div className="text-[11px] text-ink-mute">Hidden fees</div><div className={`whitespace-nowrap font-semibold ${q.hidden > 0 ? "text-gold-600" : ""}`}>{q.hidden > 0 ? `+${short(q.hidden).replace("Rs ", "Rs ")}` : "none"}</div></div>
          <div className="rounded-xl bg-pine-50 p-2"><div className="text-[11px] text-ink-mute">Real total</div><div className="font-semibold text-pine-700">{short(q.total)}</div></div>
        </div>
        <div className="mt-4 space-y-1.5 text-sm">
          {q.fees.map((f, i) => (
            <motion.div key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.3 + i * 0.08 }} className="flex items-start justify-between gap-3">
              <span><span className="capitalize">{f.category}</span>{f.recurring && " (recurring)"} <span className="text-xs text-ink-mute">· {f.why}</span></span>
              <span className={`shrink-0 tabular-nums ${f.hidden ? "font-semibold text-gold-600" : ""}`}>{rupees(f.amount)}</span>
            </motion.div>
          ))}
        </div>
        <div className="mt-3 text-xs text-ink-soft">{q.items.map((it) => `${it.qty} × ${it.description}`).join(", ")} · {q.discount != null ? `${q.discount}% off` : "no discount stated"} · {q.payment_days ? `${q.payment_days} days to pay` : "payment days not stated"}{q.advance != null ? ` · ${q.advance}% advance` : ""}</div>
        {q.warnings.length > 0 && <ul className="mt-2 text-xs text-warn">{q.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        <button onClick={() => setLines(!lines)} className="mt-3 text-xs font-medium text-ink-mute hover:text-ink">{lines ? "Hide" : "Show"} what was read</button>
        {lines && <pre className="mt-2 max-h-48 overflow-auto rounded-xl bg-paper p-3 text-[11px] leading-relaxed text-ink-soft">{q.lines.join("\n")}</pre>}
      </Card>
    </motion.div>
  );
}

export default function Quotes() {
  const toast = useToast();
  const [samples, setSamples] = useState([]);
  const [picked, setPicked] = useState([]);
  const [files, setFiles] = useState([]);
  const [budget, setBudget] = useState(900000);
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null);
  const input = useRef(null);
  useEffect(() => { api("/api/meta").then((m) => setSamples(m.samples.quotes)); }, []);
  const toggle = (n) => setPicked((p) => (p.includes(n) ? p.filter((x) => x !== n) : [...p, n]));
  const read = async () => {
    if (!files.length && !picked.length) return toast("Add a quotation or pick a sample first.", "stop");
    setBusy(true); setR(null);
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("samples", picked.join(","));
    form.append("budget", String(budget || 0));
    try { setR(await api("/api/quotes/read", { method: "POST", form })); } catch (e) { toast(e.message, "stop"); } finally { setBusy(false); }
  };
  const cheapestLooking = r?.compare?.find((c) => c.rank_by_headline === 1);
  const cheapest = r?.compare?.find((c) => c.rank_by_total === 1);
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Step 1 · Prepare</div>
      <h1 className="mt-1 text-4xl font-semibold">Read vendor quotations</h1>
      <p className="mt-1 max-w-2xl text-ink-soft">Upload the quotations you received, as PDFs or photos. DealBridge reads them, finds fees that are only in the small print, and compares what each one really costs.</p>
      <div className="mt-6 grid gap-6 lg:grid-cols-[380px_1fr]">
        <Card className="h-fit space-y-5 p-5">
          <div onClick={() => input.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); setFiles([...files, ...e.dataTransfer.files]); }}
            className="flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed border-paper-line px-4 py-8 text-center transition hover:border-pine-200 hover:bg-pine-50">
            <Upload className="h-6 w-6 text-pine-400" /><div className="mt-2 text-sm font-medium">Drop quotations here, or click</div><div className="text-xs text-ink-mute">PDF, JPG or PNG</div>
            <input ref={input} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" className="hidden" onChange={(e) => setFiles([...files, ...e.target.files])} />
          </div>
          {files.length > 0 && <ul className="space-y-1 text-sm">{files.map((f, i) => <li key={i} className="flex items-center justify-between rounded-lg bg-paper px-3 py-1.5"><span className="truncate">{f.name}</span><button onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5 text-ink-mute" /></button></li>)}</ul>}
          <div>
            <div className="flex items-center justify-between"><span className="label">Or try samples</span><button onClick={() => setPicked(["quote_demo_a.pdf", "quote_demo_b.pdf"])} className="text-xs font-medium text-pine-700 hover:underline">the two demo quotes</button></div>
            <div className="mt-2 flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">{samples.map((n) => <button key={n} onClick={() => toggle(n)} className={`chip border ${picked.includes(n) ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white text-ink-soft"}`}>{n.replace("quote_", "").replace(/\.(pdf|jpg)$/, (m) => (m === ".jpg" ? " (photo)" : ""))}</button>)}</div>
          </div>
          <Field label="Your budget (optional)"><input className="input" type="number" value={budget} onChange={(e) => setBudget(+e.target.value)} /></Field>
          <Button className="w-full" onClick={read} loading={busy}><FileSearch className="h-4 w-4" /> Read the quotations</Button>
          {busy && <p className="text-center text-xs text-ink-mute">Photos are read with OCR, a few seconds each.</p>}
        </Card>
        <div className="space-y-6">
          {!r && !busy && <Empty icon={FileSearch} title="Nothing read yet.">Pick the two demo quotes to see a cheaper-looking quote that is not really cheaper.</Empty>}
          {busy && <div className="space-y-4"><div className="skeleton h-40" /><div className="skeleton h-64" /></div>}
          <AnimatePresence>
            {r?.misleading && cheapestLooking && cheapest && (
              <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="flex gap-3 rounded-2xl border border-gold-300 bg-gold-50 p-4 text-sm">
                <AlertTriangle className="h-5 w-5 shrink-0 text-gold-600" />
                <div><b>The cheapest-looking quote is not the cheapest.</b> {cheapestLooking.vendor} shows the lowest total, but with its hidden fees it costs {rupees(cheapestLooking.total - cheapest.total)} more than {cheapest.vendor}.</div>
              </motion.div>
            )}
          </AnimatePresence>
          {r?.compare?.length > 0 && <Compare rows={r.compare} />}
          {r?.errors?.length > 0 && <Card className="p-4 text-sm text-stop">{r.errors.map((e) => <div key={e}>{e}</div>)}</Card>}
          <div className="grid gap-4 2xl:grid-cols-2">{(r?.quotes || []).map((q, i) => <QuoteCard key={q.name} q={q} index={i} />)}</div>
        </div>
      </div>
    </div>
  );
}
