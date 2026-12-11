// Step 1 for both sides: check a contract before signing. Risky clauses are found by rules (and, if asked, the language model).
import { motion } from "framer-motion";
import { FileText, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { useAuth } from "../auth";
import { Badge, Button, Card, Empty, Tabs, useToast } from "../components/ui";
import { api } from "../lib";

const SEV = { high: "stop", medium: "warn", low: "mute" };

export default function Contracts() {
  const { user } = useAuth();
  const toast = useToast();
  const [how, setHow] = useState("sample");
  const [samples, setSamples] = useState([]);
  const [sample, setSample] = useState("contract_300.txt");
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);
  const [useModel, setUseModel] = useState(false);
  const [mineOnly, setMineOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null);
  useEffect(() => { api("/api/meta").then((m) => setSamples(m.samples.contracts)); }, []);
  const check = async () => {
    const form = new FormData();
    if (how === "sample") form.append("sample", sample);
    if (how === "paste") form.append("text", text);
    if (how === "file" && file) form.append("file", file);
    form.append("use_model", useModel ? "true" : "false");
    setBusy(true);
    try { setR(await api("/api/contracts/check", { method: "POST", form })); } catch (e) { toast(e.message, "stop"); } finally { setBusy(false); }
  };
  const shown = (r?.findings || []).filter((f) => !mineOnly || f.mine);
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Step 1 · Prepare</div>
      <h1 className="mt-1 text-4xl font-semibold">Contract check</h1>
      <p className="mt-1 max-w-2xl text-ink-soft">Find the clauses that put your side at risk before you sign: open-ended charges, payment terms outside policy, missing protections.</p>
      <div className="mt-6 grid gap-6 lg:grid-cols-[380px_1fr]">
        <Card className="h-fit space-y-4 p-5">
          <Tabs tabs={[{ id: "sample", label: "Example" }, { id: "paste", label: "Paste" }, { id: "file", label: "Upload" }]} value={how} onChange={setHow} />
          {how === "sample" && <select className="input" value={sample} onChange={(e) => setSample(e.target.value)}>{samples.map((s) => <option key={s}>{s}</option>)}</select>}
          {how === "paste" && <textarea className="input min-h-[180px]" placeholder="Paste the contract text" value={text} onChange={(e) => setText(e.target.value)} />}
          {how === "file" && <input type="file" accept=".pdf,.jpg,.jpeg,.png,.txt" onChange={(e) => setFile(e.target.files[0])} className="text-sm" />}
          <label className="flex items-start gap-3 rounded-xl bg-paper p-3 text-sm"><input type="checkbox" className="mt-1" checked={useModel} onChange={(e) => setUseModel(e.target.checked)} /><span><b>Also ask the language model</b><span className="block text-xs text-ink-mute">The rules run always; the model can add findings the rules miss (slower).</span></span></label>
          <Button className="w-full" onClick={check} loading={busy}><ShieldAlert className="h-4 w-4" /> Check the contract</Button>
        </Card>
        <div className="space-y-4">
          {!r && <Empty icon={FileText} title="No contract checked yet.">Try an example contract to see what is found.</Empty>}
          {r && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm text-ink-soft">{r.findings.length} findings, {r.findings.filter((f) => f.mine).length} affect the {user.side}{r.numbered ? "" : " (the clauses had no numbers, so they were split by headings)"}</div>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} /> Only what affects my side</label>
            </div>
          )}
          {shown.map((f, i) => (
            <motion.div key={f.risk + i} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.08 }}>
              <Card className="p-5">
                <div className="flex flex-wrap items-center gap-2"><Badge tone={SEV[f.severity] || "mute"}>{f.severity}</Badge><h3 className="text-lg font-semibold">{f.title}</h3>{f.mine && <Badge tone="gold">your side</Badge>}</div>
                <div className="mt-1 text-xs text-ink-mute">{f.missing ? "Missing from the contract" : `Clause ${f.clause ?? "?"}${f.heading ? `, ${f.heading}` : ""}`} · exposes the {f.exposes === "both" ? "seller and the buyer" : f.exposes} · found by {f.source}{f.rule ? ` · rule ${f.rule}` : ""}</div>
                {f.excerpt && <blockquote className="mt-3 border-l-4 border-gold-300 bg-gold-50 px-4 py-2 text-sm italic text-ink-soft">{f.excerpt}</blockquote>}
                <p className="mt-3 text-sm text-ink-soft"><b className="text-ink">Why it matters:</b> {f.why}</p>
                {f.fix && <p className="mt-1 text-sm text-ink-soft"><b className="text-ink">Ask for:</b> {f.fix}</p>}
              </Card>
            </motion.div>
          ))}
          {r?.notes?.length > 0 && <p className="text-xs text-ink-mute">{r.notes.join(" ")}</p>}
        </div>
      </div>
    </div>
  );
}
