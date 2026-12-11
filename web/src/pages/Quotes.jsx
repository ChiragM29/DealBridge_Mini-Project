// Step 1 for the buyer: read vendor quotations (PDF or a phone photo), find the fees hidden in the small print, compare real totals.
// Exactly the quotations in the "Chosen for reading" list are read, each once and in that order. Every result carries the same
// number and file name as the list, and opens the very document it was read from. Changing the list takes the old results away.
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Crown, ExternalLink, FileSearch, ScanLine, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, Empty, Field, useToast } from "../components/ui";
import { api, rupees, short } from "../lib";

const LISTED = "#00897A", HIDDEN = "#B97800";
const DEMO = ["quote_demo_a.pdf", "quote_demo_b.pdf"];
const TYPES = [".pdf", ".jpg", ".jpeg", ".png"];
const MAX_FILES = 10, MAX_MB = 15; // the same limits as api.py
// quote_demo_a.pdf -> "example A" (the two quotations made for comparing; the files keep their names, which the report uses)
const sampleLabel = (n) => n.replace("quote_", "").replace(/\.(pdf|jpg)$/, (m) => (m === ".jpg" ? " (photo)" : "")).replace(/^demo_([a-z])/, (m, x) => `example ${x.toUpperCase()}`);
const sampleEntry = (n) => ({ key: `s:${n}`, kind: "sample", name: n, url: `/api/quotes/samples/${encodeURIComponent(n)}` });
const sameFile = (a, b) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;
// The names the server gives the list (quotes.unique_name), so the list and the results agree: a second "Quotation.pdf" is "Quotation (2).pdf"
const labels = (list) => {
  const taken = new Set();
  return list.map((c) => {
    const dot = c.name.lastIndexOf(".");
    const [stem, suffix] = dot > 0 ? [c.name.slice(0, dot), c.name.slice(dot)] : [c.name, ""];
    let label = c.name;
    for (let n = 2; taken.has(label.toLowerCase()); n += 1) label = `${stem} (${n})${suffix}`;
    taken.add(label.toLowerCase());
    return label;
  });
};
const EACH = { monthly: "each month", quarterly: "each quarter", yearly: "each year" };
const years = (n) => `${n} year${n === 1 ? "" : "s"}`;
// GST is added on top of the prices (and so on the hidden fees too) unless the quotation says its prices include it
const gstAdded = (q) => q.tax_percent > 0 && !q.tax_included;

function Place({ n }) {
  return <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-pine-700 text-[11px] font-semibold text-white">{n}</span>;
}

function Compare({ rows, budget }) {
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
            {/* flex-wrap: in a narrow column the amount moves under the vendor's name instead of squeezing it to a letter or two */}
            <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
              <span className="flex min-w-0 max-w-full items-center gap-1.5 font-medium"><Place n={r.position} />{r.rank_by_total === 1 && <Crown className="h-4 w-4 shrink-0 text-gold-600" />}<span className="truncate" title={r.vendor || r.quote}>{r.vendor || r.quote}</span></span>
              <span className="ml-auto shrink-0 tabular-nums"><b>{rupees(r.total)}</b>{budget > 0 && r.total > budget && <Badge tone="stop" className="ml-2">over budget</Badge>}</span>
            </div>
            <div className="flex h-7 gap-0.5" title={`${r.vendor}: ${rupees(r.headline)} + hidden ${rupees(r.hidden)}`}>
              <motion.div className="flex h-full items-center rounded-l-md px-2 text-[11px] font-medium text-white" style={{ background: LISTED }} initial={{ width: 0 }} animate={{ width: `${(r.headline / max) * 100}%` }} transition={{ delay: i * 0.15, duration: 0.7 }}>{short(r.headline)}</motion.div>
              {r.hidden > 0 && <motion.div className="h-full rounded-r-md" style={{ background: HIDDEN }} initial={{ width: 0 }} animate={{ width: `${(r.hidden / max) * 100}%` }} transition={{ delay: 0.5 + i * 0.15, duration: 0.6 }} title={`hidden ${rupees(r.hidden)}`} />}
            </div>
            <div className="mt-0.5 break-words text-[11px] text-ink-mute">{r.quote} · ranked {r.rank_by_headline} by the vendor's own total, {r.rank_by_total} by the real total{r.hidden > 0 ? ` · ${rupees(r.hidden)} hidden` : ""}</div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function QuoteCard({ q, index, doc }) {
  const [lines, setLines] = useState(false);
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.1 }}>
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">{/* in a narrow column the reading badge moves down, so the file name and the vendor keep their room */}
          <div className="min-w-0 max-w-full">
            <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-ink-mute">
              <Place n={q.position} /><span className="min-w-0 break-all" title={q.name}>{q.name}</span><span className="shrink-0">· {q.source === "file" ? "your file" : "example"}</span>
              {doc?.url && <a href={doc.url} target="_blank" rel="noreferrer" className="inline-flex shrink-0 items-center gap-0.5 font-medium text-pine-700 hover:underline">open <ExternalLink className="h-3 w-3" /></a>}
            </div>
            <h3 className="text-xl font-semibold">{q.vendor || "Vendor's name not found"}</h3>
          </div>
          <Badge tone="mute" className="ml-auto"><ScanLine className="h-3 w-3" />{q.method}{q.confidence != null ? ` · ${Math.round(q.confidence * 100)}% sure` : ""} · {q.seconds.toFixed(1)} s</Badge>
        </div>
        <div className="mt-4 grid grid-cols-3 gap-2 text-center text-sm">
          <div className="rounded-xl bg-paper p-2" title={rupees(q.headline)}><div className="text-[11px] text-ink-mute">They say</div><div className="font-semibold">{short(q.headline)}</div></div>
          <div className={`rounded-xl p-2 ${q.hidden > 0 ? "bg-gold-50" : "bg-paper"}`} title={q.hidden > 0 ? rupees(q.hidden) : undefined}><div className="text-[11px] text-ink-mute">Hidden fees</div><div className={`whitespace-nowrap font-semibold ${q.hidden > 0 ? "text-gold-600" : ""}`}>{q.hidden > 0 ? `+${short(q.hidden)}` : "none"}</div>{q.hidden > 0 && gstAdded(q) && <div className="text-[10px] text-ink-mute">with {q.tax_percent}% GST</div>}</div>
          <div className="rounded-xl bg-pine-50 p-2" title={rupees(q.total)}><div className="text-[11px] text-ink-mute">Real total</div><div className="font-semibold text-pine-700">{short(q.total)}</div></div>
        </div>
        <div className="mt-4 space-y-1.5 text-sm">
          {q.fees.map((f, i) => (
            <motion.div key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.3 + i * 0.08 }} className="flex items-start justify-between gap-3">
              <span><span className="capitalize">{f.category}</span>{f.recurring && ` (${EACH[f.billing] || "recurring"})`} <span className="text-xs text-ink-mute">· {f.why}</span></span>
              <span className={`shrink-0 tabular-nums ${f.hidden ? "font-semibold text-gold-600" : ""}`}>{rupees(f.amount)}</span>
            </motion.div>
          ))}
        </div>
        <div className="mt-3 text-xs text-ink-soft">{q.items.map((it) => `${it.qty} × ${it.description}`).join(", ")} · {q.discount != null ? `${q.discount}% off` : "no discount stated"} · {q.payment_days ? `${q.payment_days} days to pay` : "payment days not stated"}{q.advance != null ? ` · ${q.advance}% advance` : ""}{q.tax_included ? " · prices include GST" : gstAdded(q) ? ` · GST ${q.tax_percent}% added` : ""}{q.fees.some((f) => f.recurring) ? ` · fees charged each period counted for ${years(q.years)}` : ""}</div>
        {q.warnings.length > 0 && <ul className="mt-2 space-y-0.5 text-xs text-warn">{q.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        <button onClick={() => setLines(!lines)} className="mt-3 text-xs font-medium text-ink-mute hover:text-ink">{lines ? "Hide" : "Show"} what was read</button>
        {lines && <pre className="mt-2 max-h-48 overflow-auto rounded-xl bg-paper p-3 text-[11px] leading-relaxed text-ink-soft">{q.lines.join("\n")}</pre>}
      </Card>
    </motion.div>
  );
}

export default function Quotes() {
  const toast = useToast();
  const [samples, setSamples] = useState([]);
  const [chosen, setChosen] = useState([]); // in the order chosen: {key, kind: "sample" | "file", name, file?, url}
  const [budget, setBudget] = useState(900000);
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null); // the answer, with `sent`: the list exactly as it was when it was read
  const input = useRef(null);
  const request = useRef(0); // which reading the page is waiting for; any change to the list makes an answer on its way stale
  const nextKey = useRef(0);
  const live = useRef(new Set()); // links to uploaded files, given back to the browser when they leave the list
  useEffect(() => { api("/api/meta").then((m) => setSamples(m.samples.quotes)); }, []);
  useEffect(() => () => live.current.forEach((u) => URL.revokeObjectURL(u)), []);

  const change = (next) => {
    if (busy) return;
    chosen.filter((c) => c.kind === "file" && !next.some((n) => n.key === c.key)).forEach((c) => { URL.revokeObjectURL(c.url); live.current.delete(c.url); });
    request.current += 1;
    setR(null); // results belong to the list they were read from
    setChosen(next);
  };
  const toggle = (n) => change(chosen.some((c) => c.key === `s:${n}`) ? chosen.filter((c) => c.key !== `s:${n}`) : [...chosen, sampleEntry(n)]);
  const addFiles = (list) => {
    if (busy) return;
    const added = [];
    for (const f of list) {
      const type = (f.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
      if (!TYPES.includes(type)) { toast(`${f.name} is not a PDF or a picture (JPG or PNG).`, "stop"); continue; }
      if (f.size > MAX_MB * 1024 * 1024) { toast(`${f.name} is larger than ${MAX_MB} MB.`, "stop"); continue; }
      if ([...chosen, ...added].some((c) => c.kind === "file" && sameFile(c.file, f))) { toast(`${f.name} is already in the list.`, "stop"); continue; }
      const url = URL.createObjectURL(f);
      live.current.add(url);
      added.push({ key: `f:${++nextKey.current}`, kind: "file", name: f.name, file: f, url });
    }
    if (chosen.length + added.length > MAX_FILES) {
      added.forEach((c) => { URL.revokeObjectURL(c.url); live.current.delete(c.url); });
      return toast(`Read at most ${MAX_FILES} quotations at a time.`, "stop");
    }
    if (added.length) change([...chosen, ...added]);
  };
  const read = async () => {
    if (!chosen.length) return toast("Choose a quotation first: upload one, or pick an example.", "stop");
    const sent = chosen;
    const mine = ++request.current;
    setBusy(true); setR(null);
    const form = new FormData();
    sent.forEach((c) => c.kind === "file" && form.append("files", c.file));
    form.append("samples", sent.filter((c) => c.kind === "sample").map((c) => c.name).join(","));
    form.append("order", sent.map((c) => c.kind).join(","));
    form.append("budget", String(budget || 0));
    try {
      const res = await api("/api/quotes/read", { method: "POST", form });
      if (mine !== request.current) return; // the list changed while this was being read
      // the same samples, and files of the same sizes, in the same places: names are not compared, a browser may send an unusual name differently
      const asked = sent.map((c) => (c.kind === "sample" ? `sample:${c.name}` : `file:${c.file.size}`)).join("|");
      const answered = (res.chosen || []).map((c) => (c.source === "sample" ? `sample:${c.file}` : `file:${c.size}`)).join("|");
      if (asked !== answered) throw new Error("The answer was for a different set of quotations, so it is not shown. Read them again.");
      setR({ ...res, sent });
    } catch (e) {
      if (mine === request.current) toast(e.message, "stop");
    } finally {
      setBusy(false);
    }
  };
  const doc = (q) => r?.sent?.[q.position - 1];
  const cheapestLooking = r?.compare?.find((c) => c.rank_by_headline === 1);
  const cheapest = r?.compare?.find((c) => c.rank_by_total === 1);
  const named = (c) => `${c.position}. ${c.vendor || c.quote}`;
  const names = labels(chosen);
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Step 1 · Prepare</div>
      <h1 className="mt-1 text-4xl font-semibold">Read vendor quotations</h1>
      <p className="mt-1 max-w-2xl text-ink-soft">Upload the quotations you received, as PDFs or photos. DealBridge reads exactly the ones in your list, finds fees that are only in the small print, and compares what each one really costs.</p>
      <div className="mt-6 grid gap-6 lg:grid-cols-[380px_minmax(0,1fr)]">
        <Card className={`h-fit space-y-5 p-5 ${busy ? "pointer-events-none opacity-70" : ""}`}>
          <div onClick={() => input.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); addFiles([...e.dataTransfer.files]); }}
            className="flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed border-paper-line px-4 py-8 text-center transition hover:border-pine-200 hover:bg-pine-50">
            <Upload className="h-6 w-6 text-pine-400" /><div className="mt-2 text-sm font-medium">Drop quotations here, or click</div><div className="text-xs text-ink-mute">PDF, JPG or PNG</div>
            <input ref={input} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" className="hidden" onChange={(e) => { addFiles([...e.target.files]); e.target.value = ""; }} />
          </div>
          <div>
            <div className="flex items-center justify-between"><span className="label">Or pick example quotations</span><button onClick={() => change(DEMO.map(sampleEntry))} className="text-xs font-medium text-pine-700 hover:underline">just the two examples</button></div>
            <div className="mt-2 flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">{samples.map((n) => {
              const at = chosen.findIndex((c) => c.key === `s:${n}`);
              return <button key={n} onClick={() => toggle(n)} aria-pressed={at >= 0} title={at >= 0 ? `Number ${at + 1} in the list: click to take it out` : `Add ${n} to the list`} className={`chip border ${at >= 0 ? "border-pine-700 bg-pine-700 text-white" : "border-paper-line bg-white text-ink-soft"}`}>{at >= 0 && <b className="mr-0.5">{at + 1}.</b>}{sampleLabel(n)}</button>;
            })}</div>
          </div>
          <div>
            <div className="flex items-center justify-between"><span className="label">Chosen for reading ({chosen.length})</span>{chosen.length > 0 && <button onClick={() => change([])} className="text-xs font-medium text-ink-mute hover:text-ink">Clear the list</button>}</div>
            {chosen.length === 0
              ? <p className="mt-1 text-xs text-ink-mute">Nothing yet. Only the quotations listed here are read, in this order.</p>
              : <ol className="mt-2 space-y-1 text-sm">{chosen.map((c, i) => (
                <li key={c.key} className="flex items-center gap-2 rounded-lg bg-paper px-3 py-1.5">
                  <Place n={i + 1} />
                  <span className="min-w-0 flex-1 truncate" title={names[i] === c.name ? c.name : `${c.name}, shown as ${names[i]} because an earlier one has the same name`}>{names[i]}</span>
                  <span className="shrink-0 text-[11px] text-ink-mute">{c.kind === "file" ? "your file" : "example"}</span>
                  <a href={c.url} target="_blank" rel="noreferrer" title="Open this quotation" className="shrink-0 text-ink-mute hover:text-pine-700"><ExternalLink className="h-3.5 w-3.5" /></a>
                  <button onClick={() => change(chosen.filter((x) => x.key !== c.key))} title="Take it out of the list" className="shrink-0"><X className="h-3.5 w-3.5 text-ink-mute" /></button>
                </li>))}</ol>}
          </div>
          <Field label="Your budget (optional)"><input className="input" type="number" value={budget} onChange={(e) => setBudget(+e.target.value)} /></Field>
          <Button className="w-full" onClick={read} loading={busy} disabled={!chosen.length}><FileSearch className="h-4 w-4" /> {chosen.length > 1 ? `Read these ${chosen.length} quotations` : "Read this quotation"}</Button>
          {busy && <p className="text-center text-xs text-ink-mute">Photos are read with OCR, a few seconds each. The list is locked until they are read.</p>}
        </Card>
        <div className="min-w-0 space-y-6">{/* min-w-0 and minmax(0,1fr): the results take the room there is, and long names are cut short with "…" instead of pushing the column past the edge of the screen */}
          {!r && !busy && (chosen.length
            ? <Empty icon={FileSearch} title="Ready to read.">Press the button to read exactly the {chosen.length > 1 ? `${chosen.length} quotations` : "quotation"} in your list.</Empty>
            : <Empty icon={FileSearch} title="Nothing read yet.">Pick the two example quotations to see a cheaper-looking quote that is not really cheaper.</Empty>)}
          {busy && <div className="space-y-4"><div className="skeleton h-40" /><div className="skeleton h-64" /></div>}
          {r && <p className="text-sm text-ink-soft">Read {r.sent.length > 1 ? `these ${r.sent.length} quotations, in the order of your list` : "this quotation"}: {r.chosen.map((c) => `${c.position}. ${c.name}`).join(", ")}.</p>}
          <AnimatePresence>
            {r?.misleading && cheapestLooking && cheapest && (
              <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="flex gap-3 rounded-2xl border border-gold-300 bg-gold-50 p-4 text-sm">
                <AlertTriangle className="h-5 w-5 shrink-0 text-gold-600" />
                <div><b>The cheapest-looking quote is not the cheapest.</b> {named(cheapestLooking)} shows the lowest total, but with its hidden fees it costs {rupees(cheapestLooking.total - cheapest.total)} more than {named(cheapest)}.</div>
              </motion.div>
            )}
          </AnimatePresence>
          {r?.compare?.length > 0 && <Compare rows={r.compare} budget={budget} />}
          {r?.errors?.length > 0 && <Card className="p-4 text-sm text-stop">{r.errors.map((e) => <div key={e}>Could not read {e}</div>)}</Card>}
          <div className="grid grid-cols-1 gap-4 2xl:grid-cols-2">{(r?.quotes || []).map((q, i) => <QuoteCard key={q.name} q={q} index={i} doc={doc(q)} />)}</div>
        </div>
      </div>
    </div>
  );
}
