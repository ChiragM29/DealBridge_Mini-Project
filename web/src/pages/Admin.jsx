// The Admin page: each company's own set-up, for its administrators. Its people and their roles; its details printed on the
// documents; its rules (the AIs and the rule checker follow them from the next move) and the amounts that decide who signs; and
// its lists: the seller's products and customers, the buyer's vendors, typed in or brought from an Excel file.
import { motion } from "framer-motion";
import { Download, FileSpreadsheet, KeyRound, Pencil, Plus, RotateCcw, Save, Search, Send, ShieldCheck, Trash2, Upload, UserPlus, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { companyName, useAuth } from "../auth";
import { Badge, Button, Card, Empty, Field, Modal, Tabs, useToast } from "../components/ui";
import { api, rupees } from "../lib";

const TABS = {
  seller: [{ id: "staff", label: "People" }, { id: "company", label: "Company" }, { id: "rules", label: "Rules" }, { id: "products", label: "Products" }, { id: "customers", label: "Customers" }],
  buyer: [{ id: "staff", label: "People" }, { id: "company", label: "Company" }, { id: "rules", label: "Rules" }, { id: "vendors", label: "Vendors" }],
};

export default function Admin() {
  const { user, health } = useAuth();
  const [tab, setTab] = useState("staff");
  const [keeper, setKeeper] = useState(null); // the main company that keeps the rules and lists the companies on this side share
  useEffect(() => { api("/api/admin/settings").then((x) => setKeeper(x.kept_by || null)).catch(() => {}); }, []);
  const shared = keeper && tab !== "staff" && !(tab === "company" && user.side === "seller");
  return (
    <div className="mx-auto max-w-6xl">
      <div className="label">Your company</div>
      <h1 className="mt-1 text-4xl font-semibold">Admin · {user.company || companyName(health, user.side)}</h1>
      <p className="mt-1 max-w-3xl text-ink-soft">Your company's own set-up: who works here and what each person may do, the details on your documents, your rules and sign-off amounts, and your lists. Every change is written to the audit log.</p>
      <div className="mt-6 max-w-full overflow-x-auto"><Tabs tabs={TABS[user.side]} value={tab} onChange={setTab} /></div>
      <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-6">
        {shared && <p className="mb-4 rounded-xl bg-gold-50 px-4 py-3 text-sm text-ink-soft">The {user.side === "seller" ? "selling" : "buying"} companies share this part. <b>{keeper}</b> keeps it; you can read it here but not change it.</p>}
        {tab === "staff" && <Staff />}
        {tab === "company" && <Company />}
        {tab === "rules" && <Rules />}
        {["products", "customers", "vendors"].includes(tab) && <List key={tab} kind={tab} />}
      </motion.div>
    </div>
  );
}

function Confirm({ ask, onClose }) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={!!ask} onClose={onClose} title={ask?.title || ""}>
      <p className="text-sm text-ink-soft">{ask?.text}</p>
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="danger" loading={busy} onClick={async () => { setBusy(true); try { await ask.action(); } finally { setBusy(false); onClose(); } }}>{ask?.yes || "Yes"}</Button>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------ people

// A temporary password easy to read out to the person; they must choose their own at their first login.
function suggestPassword() {
  const words = ["Mango", "River", "Cedar", "Lotus", "Coral", "Amber", "Maple", "Tiger", "Pearl", "Delta", "Spice", "Kaveri", "Nilgiri", "Monsoon"];
  const r = () => crypto.getRandomValues(new Uint32Array(1))[0];
  return `${words[r() % words.length]}-${words[r() % words.length]}-${1000 + (r() % 9000)}`;
}

function PasswordInput({ value, onChange }) {
  return (
    <div className="flex gap-2">
      <input className="input font-mono" value={value} onChange={(e) => onChange(e.target.value)} autoComplete="off" spellCheck="false" required />
      <Button type="button" variant="ghost" onClick={() => onChange(suggestPassword())} title="Suggest a temporary password"><Wand2 className="h-4 w-4" /> Suggest</Button>
    </div>
  );
}

function HandOver({ name, username, password, onDone }) {
  return (
    <div>
      <p className="text-sm text-ink-soft">Give {name} these by hand or by phone (not in a group chat). They choose their own password when they first log in.</p>
      <div className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-xl bg-paper-deep px-4 py-3 text-sm">
        <span className="text-ink-mute">Username</span><span className="font-mono font-semibold">{username}</span>
        <span className="text-ink-mute">Temporary password</span><span className="font-mono font-semibold">{password}</span>
      </div>
      <div className="mt-5 flex justify-end"><Button onClick={onDone}>Done</Button></div>
    </div>
  );
}

function Staff() {
  const { user, setUser } = useAuth();
  const toast = useToast();
  const [data, setData] = useState(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [resetting, setResetting] = useState(null);
  const load = () => api("/api/admin/staff").then(setData).catch((e) => toast(e.message, "stop"));
  useEffect(() => { load(); }, []);
  if (!data) return <div className="skeleton h-64" />;
  const me = (p) => p.username.toLowerCase() === user.username.toLowerCase();
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">People</h2>
          <p className="text-sm text-ink-mute">{data.staff.filter((p) => p.active).length} can log in. Each person sees the pages of their role; an administrator also sees this page.</p>
        </div>
        <Button onClick={() => setAdding(true)}><UserPlus className="h-4 w-4" /> Add a person</Button>
      </div>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-ink-mute"><th className="pb-2 font-medium">Person</th><th className="hidden pb-2 font-medium sm:table-cell">Role</th><th className="pb-2 font-medium">Account</th><th /></tr></thead>
          <tbody>
            {data.staff.map((p) => (
              <tr key={p.username} className="border-t border-paper-line">
                <td className={`py-3 pr-3 ${p.active ? "" : "opacity-60"}`}><div className="font-semibold">{p.name}{me(p) && <span className="ml-1.5 text-xs font-normal text-ink-mute">(you)</span>}</div><div className="text-xs text-ink-soft sm:hidden">{p.label}</div><div className="font-mono text-xs text-ink-mute">{p.username}</div></td>
                <td className={`hidden py-3 pr-3 sm:table-cell ${p.active ? "" : "opacity-60"}`}>{p.label}</td>
                <td className={`py-3 pr-3 ${p.active ? "" : "opacity-60"}`}>
                  <div className="flex flex-wrap gap-1.5">
                    {p.active ? <Badge tone="go">Can log in</Badge> : <Badge tone="mute">Switched off</Badge>}
                    {p.all_roles && <Badge tone="pine">Company login<span className="hidden sm:inline">: every role</span></Badge>}
                    {p.is_admin && <Badge tone="gold"><ShieldCheck className="h-3 w-3" /> Administrator</Badge>}
                    {p.must_change && p.active && <Badge tone="warn">Temporary password</Badge>}
                    {p.telegram && <Badge tone="pine"><Send className="h-3 w-3" /> Telegram</Badge>}
                  </div>
                </td>
                <td className="sticky right-0 bg-white py-3 pl-2 text-right">{/* stays in view while the table scrolls sideways on a phone */}
                  <div className="flex justify-end gap-1.5">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(p)} title="Change" aria-label="Change"><Pencil className="h-3.5 w-3.5" /><span className="hidden sm:inline">Change</span></Button>
                    {!me(p) && <Button size="sm" variant="ghost" onClick={() => setResetting(p)} title="New password" aria-label="New password"><KeyRound className="h-3.5 w-3.5" /><span className="hidden sm:inline">New password</span></Button>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <AddPerson open={adding} roles={data.roles} onClose={() => setAdding(false)} onDone={load} />
      <EditPerson person={editing} roles={data.roles} self={editing && me(editing)} onClose={() => setEditing(null)}
        onDone={(name) => { if (editing && me(editing) && name) setUser({ ...user, name }); load(); }} />
      <ResetPassword person={resetting} onClose={() => setResetting(null)} onDone={load} />
    </Card>
  );
}

function AddPerson({ open, roles, onClose, onDone }) {
  const blank = { full_name: "", username: "", role: roles[0]?.role || "", password: "", is_admin: false };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [made, setMade] = useState(null);
  useEffect(() => { if (open) { setF({ ...blank, password: suggestPassword() }); setMade(null); setError(""); } }, [open]);
  const set = (k) => (e) => { const v = e.target.type === "checkbox" ? e.target.checked : e.target.value; setF((x) => ({ ...x, [k]: v })); };
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const r = await api("/api/admin/staff", { method: "POST", body: f });
      setMade({ name: f.full_name.trim(), username: r.username, password: f.password });
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title={made ? `${made.name} is added` : "Add a person"}>
      {made ? <HandOver {...made} onDone={onClose} /> : (
        <form onSubmit={save} className="grid gap-4">
          <Field label="Full name"><input className="input" value={f.full_name} onChange={set("full_name")} required /></Field>
          <Field label="Username" hint="3 to 30 letters, digits, dots, dashes or underscores; for example ravi.k"><input className="input" value={f.username} onChange={set("username")} autoCapitalize="none" spellCheck="false" required /></Field>
          <Field label="Role"><select className="input" value={f.role} onChange={set("role")}>{roles.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}</select></Field>
          <Field label="Temporary password" hint="At least 8 characters. They must change it when they first log in."><PasswordInput value={f.password} onChange={(password) => setF((x) => ({ ...x, password }))} /></Field>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={f.is_admin} onChange={set("is_admin")} /><span><b>Administrator</b>: may also use this Admin page.</span></label>
          {error && <p className="text-sm text-stop">{error}</p>}
          <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}><UserPlus className="h-4 w-4" /> Add</Button></div>
        </form>
      )}
    </Modal>
  );
}

function EditPerson({ person, roles, self, onClose, onDone }) {
  const toast = useToast();
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { if (person) { setF({ full_name: person.name, role: person.role, is_admin: person.is_admin, active: person.active }); setError(""); } }, [person]);
  if (!person || !f) return <Modal open={false} onClose={onClose} />;
  const set = (k) => (e) => { const v = e.target.type === "checkbox" ? e.target.checked : e.target.value; setF((x) => ({ ...x, [k]: v })); };
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    const body = {};
    if (f.full_name.trim() !== person.name) body.full_name = f.full_name;
    if (!self) {
      if (f.role !== person.role) body.role = f.role;
      if (f.is_admin !== person.is_admin) body.is_admin = f.is_admin;
      if (f.active !== person.active) body.active = f.active;
    }
    try {
      if (Object.keys(body).length) {
        await api(`/api/admin/staff/${encodeURIComponent(person.username)}`, { method: "POST", body });
        toast(self ? "Saved." : `${f.full_name.trim()}: saved.${body.role || body.active === false || body.is_admin !== undefined ? " They log in again to see the change." : ""}`);
      }
      onDone(body.full_name ? f.full_name.trim().split(/\s+/).join(" ") : null);
      onClose();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`Change ${person.name}`}>
      <form onSubmit={save} className="grid gap-4">
        <Field label="Full name"><input className="input" value={f.full_name} onChange={set("full_name")} required /></Field>
        <Field label="Role" hint={self ? "Another administrator can change your role." : ""}>
          <select className="input" value={f.role} onChange={set("role")} disabled={self}>{roles.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}</select>
        </Field>
        <label className={`flex items-start gap-2 text-sm ${self ? "opacity-60" : ""}`}><input type="checkbox" className="mt-1" checked={f.is_admin} onChange={set("is_admin")} disabled={self} /><span><b>Administrator</b>: may use this Admin page. Your company always keeps at least one.</span></label>
        <label className={`flex items-start gap-2 text-sm ${self ? "opacity-60" : ""}`}><input type="checkbox" className="mt-1" checked={f.active} onChange={set("active")} disabled={self} /><span><b>Can log in</b>. Switch it off when someone leaves: their deals and history stay.</span></label>
        {error && <p className="text-sm text-stop">{error}</p>}
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}><Save className="h-4 w-4" /> Save</Button></div>
      </form>
    </Modal>
  );
}

function ResetPassword({ person, onClose, onDone }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [made, setMade] = useState(null);
  useEffect(() => { if (person) { setPassword(suggestPassword()); setMade(null); setError(""); } }, [person]);
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      await api(`/api/admin/staff/${encodeURIComponent(person.username)}/password`, { method: "POST", body: { password } });
      setMade({ name: person.name, username: person.username, password });
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={!!person} onClose={onClose} title={made ? "Temporary password set" : `A new password for ${person?.name || ""}`}>
      {made ? <HandOver {...made} onDone={onClose} /> : (
        <form onSubmit={save} className="grid gap-4">
          <p className="text-sm text-ink-soft">For someone who forgot their password. They are logged out everywhere, and choose their own at their next login.</p>
          <Field label="Temporary password"><PasswordInput value={password} onChange={setPassword} /></Field>
          {error && <p className="text-sm text-stop">{error}</p>}
          <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}><KeyRound className="h-4 w-4" /> Set it</Button></div>
        </form>
      )}
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------ the company's details

const SELLER_FIELDS = [
  { key: "name", label: "Company name", hint: "As registered; printed on every quotation, order and invoice." },
  { key: "short", label: "Short name", hint: "Used on the website and in the AI's messages." },
  { key: "line", label: "What the company does" },
  { key: "address", label: "Address", area: true },
  { key: "gstin", label: "GSTIN" },
  { key: "cin", label: "CIN" },
  { key: "phone", label: "Phone" },
  { key: "email", label: "Email" },
  { key: "bank", label: "Bank account for payments", hint: "Printed on the tax invoice: bank, account number and IFSC." },
];
const BUYER_FIELDS = [
  { key: "address", label: "Address", area: true, hint: "Printed on your purchase orders and on the invoices you receive." },
  { key: "gstin", label: "GSTIN" },
  { key: "phone", label: "Phone" },
  { key: "email", label: "Email" },
];

function Company() {
  const { user, refreshHealth } = useAuth();
  const toast = useToast();
  const [s, setS] = useState(null);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [ask, setAsk] = useState(null);
  const seller = user.side === "seller";
  const take = (x) => { setS(x); setF({ ...x.company.current, customer_id: x.company.current.customer_id ?? "" }); };
  useEffect(() => { api("/api/admin/settings").then(take).catch((e) => toast(e.message, "stop")); }, []);
  if (!s || !f) return <div className="skeleton h-80" />;
  const set = (k) => (e) => { const v = e.target.value; setF((x) => ({ ...x, [k]: v })); };
  const fields = seller ? SELLER_FIELDS : BUYER_FIELDS;
  const save = async (e) => {
    e.preventDefault(); setBusy("save"); setError("");
    try {
      const details = seller ? Object.fromEntries(SELLER_FIELDS.map((x) => [x.key, f[x.key] || ""])) : { customer_id: +f.customer_id || null, ...Object.fromEntries(BUYER_FIELDS.map((x) => [x.key, f[x.key] || ""])) };
      take(await api("/api/admin/company", { method: "POST", body: { details } }));
      refreshHealth();
      toast("Company details saved. New documents carry them.");
    } catch (err) { setError(err.message); } finally { setBusy(""); }
  };
  const reset = async () => {
    take(await api("/api/admin/company", { method: "POST", body: { reset: true } }));
    refreshHealth();
    toast(seller ? "Back to the built-in details." : "No company chosen now.");
  };
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">{seller ? "Your letterhead" : "Your company"}</h2>
          <p className="max-w-2xl text-sm text-ink-mute">{seller ? "What every quotation, purchase order and tax invoice says about your company. Deals already agreed keep the documents they have." : "Which company you are in the customer list. Your staff then buy for it only, and its address and GSTIN go on your purchase orders and on the invoices you receive."}</p>
        </div>
        {s.company.own ? <Badge tone="go">Your own details</Badge> : <Badge tone="mute">{seller ? "Built-in example company" : "Not chosen yet"}</Badge>}
      </div>
      <form onSubmit={save} className="mt-5 grid gap-4 md:grid-cols-2">
        {!seller && (
          <div className="md:col-span-2">
            <Field label="Your company" hint="Missing from the list? The selling company adds its customers on its own Admin page.">
              <select className="input" value={f.customer_id} onChange={set("customer_id")} required>
                <option value="">Choose your company...</option>
                {s.customers.map((c) => <option key={c.id} value={c.id}>{c.name}, {c.city}</option>)}
              </select>
            </Field>
          </div>
        )}
        {fields.map((x) => (
          <div key={x.key} className={x.area ? "md:col-span-2" : ""}>
            <Field label={x.label} hint={x.hint}>
              {x.area ? <textarea className="input min-h-[72px]" value={f[x.key] || ""} onChange={set(x.key)} /> : <input className="input" value={f[x.key] || ""} onChange={set(x.key)} required={x.key === "name"} />}
            </Field>
          </div>
        ))}
        {error && <p className="text-sm text-stop md:col-span-2">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2 md:col-span-2">
          {s.company.own && <Button type="button" variant="ghost" onClick={() => setAsk({ title: seller ? "Use the built-in details?" : "Forget your company?", text: seller ? "The documents go back to the built-in example company's letterhead." : "Your staff could then buy for any company in the list again.", yes: seller ? "Use the built-in details" : "Forget it", action: reset })}><RotateCcw className="h-4 w-4" /> {seller ? "Use the built-in details" : "Clear"}</Button>}
          <Button type="submit" loading={busy === "save"}><Save className="h-4 w-4" /> Save</Button>
        </div>
      </form>
      <Confirm ask={ask} onClose={() => setAsk(null)} />
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ rules and sign-off amounts

const RISKS = ["low", "medium", "high"];
const RULES = {
  seller: [
    { key: "min_margin_percent", code: "S1", label: "Smallest margin we accept", unit: "%" },
    { key: "max_discount_percent", code: "S2", label: "Largest discount", unit: "%" },
    { key: "max_freebies_percent", code: "S3", label: "Free items, at most", unit: "% of the deal" },
    { key: "max_payment_days", code: "S4", label: "Longest payment period", unit: "days" },
    { key: "cost_of_capital_percent", code: "S5", label: "Cost of capital", unit: "% a year", hint: "What waiting for the money costs; used to price the payment period." },
    { key: "required_advance_percent", code: "S6", label: "Advance at least, by the customer's risk", unit: "%", risks: true },
    { key: "max_credit_exposure", code: "S7", label: "Credit limit, by the customer's risk", unit: "Rs lakh", risks: true, lakh: true, hint: "The most a customer may owe on a deal after the advance." },
  ],
  buyer: [
    { key: "min_payment_days", code: "B3", label: "Shortest payment period we accept", unit: "days" },
    { key: "max_advance_percent", code: "B4", label: "Largest advance we pay", unit: "%" },
  ],
};
const SIGN_OFFS = {
  seller: [
    { key: "credit_days", code: "DOA-S2", label: "Credit Controller signs credit longer than", unit: "days", hint: "To a medium- or high-risk customer." },
    { key: "legal_value", code: "DOA-S3", label: "Legal Manager reviews deals from", unit: "Rs lakh", lakh: true },
    { key: "director_value", code: "DOA-S4", label: "Director signs deals from", unit: "Rs lakh", lakh: true },
    { key: "director_discount", code: "DOA-S4", label: "Director signs discounts from", unit: "%" },
  ],
  buyer: [
    { key: "purchase_manager_value", code: "DOA-B1", label: "Purchase Manager signs purchases from", unit: "Rs lakh", lakh: true },
    { key: "finance_value", code: "DOA-B0, B2", label: "Finance Head approves requisitions and signs purchases from", unit: "Rs lakh", lakh: true },
  ],
};
const toText = (v, lakh) => (v == null ? "" : String(lakh ? +(v / 1e5).toFixed(2) : v));
const toValue = (t, lakh) => {
  const x = Number(String(t).replace(/,/g, "").trim());
  return String(t).trim() === "" || Number.isNaN(x) ? t : lakh ? Math.round(x * 1e5) : x;
};

function NumberBox({ value, onChange, unit, changed }) {
  return (
    <div className="relative">
      <input className={`input pr-20 tabular-nums ${changed ? "border-gold-400 bg-gold-50/40" : ""}`} inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} />
      <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-xs text-ink-mute">{unit}</span>
    </div>
  );
}

function Rules() {
  const { user } = useAuth();
  const toast = useToast();
  const side = user.side;
  const [s, setS] = useState(null);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ask, setAsk] = useState(null);
  const take = (x) => {
    setS(x);
    const p = x.policy.current, l = x.limits.current;
    const form = { blocked: [...(p.blocked_vendor_risk || [])] };
    for (const r of RULES[side]) form[r.key] = r.risks ? Object.fromEntries(RISKS.map((k) => [k, toText(p[r.key][k], r.lakh)])) : toText(p[r.key], r.lakh);
    for (const r of SIGN_OFFS[side]) form[r.key] = toText(l[r.key], r.lakh);
    setF(form);
  };
  useEffect(() => { api("/api/admin/settings").then(take).catch((e) => toast(e.message, "stop")); }, []);
  if (!s || !f) return <div className="skeleton h-96" />;
  const d = s.policy.defaults, dl = s.limits.defaults;
  const differs = (text, def, lakh) => toValue(text, lakh) !== def;
  const save = async () => {
    setBusy(true); setError("");
    const policy = {}, sign_offs = {};
    for (const r of RULES[side]) policy[r.key] = r.risks ? Object.fromEntries(RISKS.map((k) => [k, toValue(f[r.key][k], r.lakh)])) : toValue(f[r.key], r.lakh);
    if (side === "buyer") policy.blocked_vendor_risk = f.blocked;
    for (const r of SIGN_OFFS[side]) sign_offs[r.key] = toValue(f[r.key], r.lakh);
    try {
      take(await api("/api/admin/rules", { method: "POST", body: { policy, sign_offs } }));
      toast("Rules saved. The AIs and the rule checker follow them from the next move.");
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  const reset = async () => { take(await api("/api/admin/rules", { method: "POST", body: { reset: true } })); toast("Back to the handbook's rules."); };
  const row = (r, value, onChange, def) => (
    <div key={r.key} className="grid gap-2 border-t border-paper-line py-3 md:grid-cols-[1fr_15rem] md:items-center">
      <div><div className="text-sm font-semibold"><span className="mr-2 font-mono text-xs text-gold-600">{r.code}</span>{r.label}</div>{r.hint && <div className="text-xs text-ink-mute">{r.hint}</div>}<div className="text-xs text-ink-mute">Handbook: {r.lakh ? `Rs ${toText(def, true)} lakh` : `${def} ${r.unit}`}</div></div>
      <NumberBox value={value} onChange={onChange} unit={r.unit} changed={differs(value, def, r.lakh)} />
    </div>
  );
  const riskRow = (r) => (
    <div key={r.key} className="border-t border-paper-line py-3">
      <div className="text-sm font-semibold"><span className="mr-2 font-mono text-xs text-gold-600">{r.code}</span>{r.label}</div>
      {r.hint && <div className="text-xs text-ink-mute">{r.hint}</div>}
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        {RISKS.map((k) => (
          <label key={k} className="block"><span className="text-xs capitalize text-ink-mute">{k} risk · handbook {r.lakh ? toText(d[r.key][k], true) : d[r.key][k]}</span>
            <NumberBox value={f[r.key][k]} unit={r.unit} changed={differs(f[r.key][k], d[r.key][k], r.lakh)} onChange={(v) => setF((x) => ({ ...x, [r.key]: { ...x[r.key], [k]: v } }))} /></label>
        ))}
      </div>
    </div>
  );
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-2xl font-semibold">Your rules</h2>
            <p className="max-w-xl text-sm text-ink-mute">Every offer, from the AI or from a person, is checked against these by code before it is sent. A changed value is marked; deals already agreed keep their terms.</p>
          </div>
          {s.policy.own ? <Badge tone="go">Your own rules</Badge> : <Badge tone="mute">The handbook's</Badge>}
        </div>
        <div className="mt-4">
          {RULES[side].map((r) => (r.risks ? riskRow(r) : row(r, f[r.key], (v) => setF((x) => ({ ...x, [r.key]: v })), d[r.key])))}
          {side === "buyer" && (
            <div className="border-t border-paper-line py-3">
              <div className="text-sm font-semibold"><span className="mr-2 font-mono text-xs text-gold-600">B5</span>We do not buy from vendors of these risk levels</div>
              <div className="text-xs text-ink-mute">Handbook: {d.blocked_vendor_risk.join(", ") || "none"}. A medium-risk vendor not blocked here needs the Finance Head.</div>
              <div className="mt-2 flex gap-4 text-sm">
                {["medium", "high"].map((k) => (
                  <label key={k} className="flex items-center gap-2 capitalize"><input type="checkbox" checked={f.blocked.includes(k)} onChange={(e) => { const on = e.target.checked; setF((x) => ({ ...x, blocked: on ? [...x.blocked.filter((y) => y !== k), k] : x.blocked.filter((y) => y !== k) })); }} />{k} risk</label>
                ))}
              </div>
            </div>
          )}
        </div>
      </Card>
      <div className="space-y-6">
        <Card className="p-5">
          <h2 className="text-2xl font-semibold">Who signs</h2>
          <p className="text-sm text-ink-mute">After a deal is agreed, these amounts decide who in your company signs it off before the order goes out.</p>
          <div className="mt-4">{SIGN_OFFS[side].map((r) => row(r, f[r.key], (v) => setF((x) => ({ ...x, [r.key]: v })), dl[r.key]))}</div>
          {s.limits.own ? <Badge tone="go" className="mt-2">Your own amounts</Badge> : <Badge tone="mute" className="mt-2">The handbook's</Badge>}
        </Card>
        <Card className="p-5">
          {error && <p className="mb-3 text-sm text-stop">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            {(s.policy.own || s.limits.own) && <Button variant="ghost" onClick={() => setAsk({ title: "Back to the handbook's rules?", text: "Your own rules and sign-off amounts are forgotten, and the handbook's apply from the next move.", yes: "Use the handbook's", action: reset })}><RotateCcw className="h-4 w-4" /> Back to the handbook's</Button>}
            <Button onClick={save} loading={busy}><Save className="h-4 w-4" /> Save the rules</Button>
          </div>
          <p className="mt-3 text-xs text-ink-mute">The handbook is the company policy document the AIs read (data/{side}_policy.txt). When you set your own numbers, the AIs are told them with every move, and the rule checker enforces them.</p>
        </Card>
      </div>
      <Confirm ask={ask} onClose={() => setAsk(null)} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the lists

const TABLE_COLS = {
  products: ["name", "unit_cost", "list_price", "hsn"],
  customers: ["name", "sector", "city", "size", "annual_turnover_lakh", "risk_level"],
  vendors: ["name", "city", "risk_level", "price_factor", "delivery_fee_percent", "install_fee_percent"],
};
const RISK_TONE = { low: "go", medium: "warn", high: "stop" };
const ABOUT = {
  products: "What you sell. The unit cost stays private: the buyer and the buyer's AI never see it. A product used in a deal stays in the list; new deals use the new prices.",
  customers: "Who you sell to. The risk level decides the advance (S6) and the credit limit (S7); the credit-risk model learns from the rest.",
  vendors: "Who you buy from, for the vendor comparison. High-risk vendors are blocked by B5 unless your rules say otherwise.",
};

function shown(col, v) {
  if (v == null || v === "") return "–";
  if (col.kind === "money") return rupees(v);
  if (col.kind === "share") return `${Math.round(v * 1000) / 10}%`;
  if (col.kind === "choice") return v[0].toUpperCase() + v.slice(1);
  return String(v);
}
const formText = (col, v) => (v == null ? "" : col.kind === "share" ? `${Math.round(v * 1000) / 10}%` : String(v));

function List({ kind }) {
  const toast = useToast();
  const [d, setD] = useState(null);
  const [q, setQ] = useState("");
  const [row, setRow] = useState(null); // {} to add, a row to change
  const [importing, setImporting] = useState(false);
  const [ask, setAsk] = useState(null);
  const load = () => api(`/api/admin/lists/${kind}`).then(setD).catch((e) => toast(e.message, "stop"));
  useEffect(() => { load(); }, [kind]);
  const rows = useMemo(() => (d?.rows || []).filter((r) => !q || Object.values(r).join(" ").toLowerCase().includes(q.toLowerCase())), [d, q]);
  if (!d) return <div className="skeleton h-96" />;
  const cols = TABLE_COLS[kind].map((k) => d.cols.find((c) => c.key === k));
  const one = d.title.toLowerCase().slice(0, -1);
  const remove = (r) => setAsk({
    title: `Delete ${r.name}?`, text: `${r.name} is taken out of the ${d.title.toLowerCase()} list. Nothing uses it yet, so no deal changes.`, yes: "Delete",
    action: async () => { try { await api(`/api/admin/lists/${kind}/rows/${r.id}`, { method: "DELETE" }); toast(`${r.name} deleted.`); load(); } catch (e) { toast(e.message, "stop"); } },
  });
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">{d.title} <span className="text-base font-normal text-ink-mute">· {d.rows.length}</span></h2>
          <p className="max-w-2xl text-sm text-ink-mute">{ABOUT[kind]}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={`/api/admin/export/${kind}`} download className="inline-flex items-center gap-2 rounded-xl border border-paper-line bg-white px-4 py-2 text-sm font-medium hover:border-pine-200 hover:bg-pine-50"><Download className="h-4 w-4" /> Excel</a>
          <Button variant="ghost" onClick={() => setImporting(true)}><Upload className="h-4 w-4" /> Import</Button>
          <Button onClick={() => setRow({})}><Plus className="h-4 w-4" /> Add a {one}</Button>
        </div>
      </div>
      {d.rows.length > 8 && (
        <div className="relative mt-4 max-w-sm"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-mute" /><input className="input pl-9" placeholder={`Find a ${one}`} value={q} onChange={(e) => setQ(e.target.value)} /></div>
      )}
      {d.rows.length === 0 ? <div className="mt-4"><Empty icon={FileSpreadsheet} title={`No ${d.title.toLowerCase()} yet.`}>Add them one by one, or import an Excel file.</Empty></div> : (
        <div className="mt-4 max-h-[60vh] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white"><tr className="text-left text-xs text-ink-mute">{cols.map((c) => <th key={c.key} className={`pb-2 pr-3 font-medium ${["money", "number", "whole", "share"].includes(c.kind) ? "text-right" : ""}`}>{c.label}</th>)}{kind !== "vendors" && <th className="pb-2 pr-3 text-right font-medium">Used in</th>}<th className="sticky right-0 bg-white" /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-paper-line">
                  {cols.map((c) => (
                    <td key={c.key} className={`py-2.5 pr-3 ${["money", "number", "whole", "share"].includes(c.kind) ? "whitespace-nowrap text-right tabular-nums" : ""}`}>
                      {c.key === "risk_level" ? <Badge tone={RISK_TONE[r[c.key]]}>{shown(c, r[c.key])}</Badge> : c.key === "name" ? <span className="font-semibold">{r.name}{d.buyer_company === r.id && <Badge tone="gold" className="ml-2">the buying company</Badge>}</span> : shown(c, r[c.key])}
                    </td>
                  ))}
                  {kind !== "vendors" && <td className="py-2.5 pr-3 text-right tabular-nums text-ink-mute">{r.used ? `${r.used} deal${r.used === 1 ? "" : "s"}` : "–"}</td>}
                  <td className="sticky right-0 bg-white py-2.5 pl-2 text-right">{/* stays in view while a wide table scrolls sideways on a phone */}
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => setRow(r)} title="Change"><Pencil className="h-3.5 w-3.5" /></Button>
                      <Button size="sm" variant="ghost" onClick={() => remove(r)} disabled={r.used > 0 || d.buyer_company === r.id}
                        title={r.used > 0 ? "Used in deals or requisitions, so it stays. You can still change it." : d.buyer_company === r.id ? "The buying company itself stays in the list." : "Delete"}><Trash2 className="h-3.5 w-3.5" /></Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length === 0 && <p className="py-6 text-center text-sm text-ink-mute">Nothing matches “{q}”.</p>}
        </div>
      )}
      <RowForm kind={kind} cols={d.cols} row={row} one={one} onClose={() => setRow(null)} onDone={() => { setRow(null); load(); }} />
      <Import kind={kind} title={d.title} open={importing} onClose={() => setImporting(false)} onDone={() => { setImporting(false); load(); }} />
      <Confirm ask={ask} onClose={() => setAsk(null)} />
    </Card>
  );
}

function RowForm({ kind, cols, row, one, onClose, onDone }) {
  const toast = useToast();
  const [f, setF] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const adding = row && row.id === undefined;
  useEffect(() => { if (row) { setF(Object.fromEntries(cols.map((c) => [c.key, formText(c, row[c.key])]))); setError(""); } }, [row]);
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      if (adding) await api(`/api/admin/lists/${kind}`, { method: "POST", body: { values: f } });
      else await api(`/api/admin/lists/${kind}/rows/${row.id}`, { method: "POST", body: { values: f } });
      toast(`${(f.name || "").trim()}: ${adding ? "added" : "saved"}.`);
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={!!row} onClose={onClose} title={adding ? `Add a ${one}` : `Change ${row?.name || ""}`} wide>
      <form onSubmit={save} className="grid gap-4 md:grid-cols-2">
        {cols.map((c) => (
          <div key={c.key} className={c.key === "name" ? "md:col-span-2" : ""}>
            <Field label={`${c.label}${c.required ? "" : " (optional)"}`} hint={c.hint}>
              {c.kind === "choice" ? (
                <select className="input" value={f[c.key] || ""} onChange={(e) => { const v = e.target.value; setF((x) => ({ ...x, [c.key]: v })); }} required={c.required}>
                  <option value="">Choose...</option>
                  {c.choices.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}
                </select>
              ) : <input className="input" inputMode={c.kind === "text" ? undefined : "decimal"} value={f[c.key] || ""} onChange={(e) => { const v = e.target.value; setF((x) => ({ ...x, [c.key]: v })); }} required={c.required} />}
            </Field>
          </div>
        ))}
        {!adding && row?.used > 0 && <p className="text-xs text-ink-mute md:col-span-2">Used in {row.used} deal{row.used === 1 ? "" : "s"} or requisitions: those keep the values they were agreed with; new deals use these.</p>}
        {error && <p className="text-sm text-stop md:col-span-2">{error}</p>}
        <div className="flex justify-end gap-2 md:col-span-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}><Save className="h-4 w-4" /> {adding ? "Add" : "Save"}</Button></div>
      </form>
    </Modal>
  );
}

function Import({ kind, title, open, onClose, onDone }) {
  const toast = useToast();
  const [file, setFile] = useState(null);
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { if (open) { setFile(null); setCheck(null); setError(""); } }, [open]);
  const send = (write) => {
    const form = new FormData();
    form.append("file", file);
    form.append("write", write ? "true" : "false");
    return api(`/api/admin/import/${kind}`, { method: "POST", form });
  };
  const look = async () => {
    setBusy("check"); setError(""); setCheck(null);
    try { setCheck(await send(false)); } catch (err) { setError(err.message); } finally { setBusy(""); }
  };
  const write = async () => {
    setBusy("write"); setError("");
    try {
      const r = await send(true);
      if (!r.written) { setCheck(r); return; }
      toast(`${title}: ${r.added} added, ${r.changed} changed.`);
      onDone();
    } catch (err) { setError(err.message); } finally { setBusy(""); }
  };
  const ACTION = { add: { tone: "go", text: "New" }, change: { tone: "gold", text: "Changes" }, same: { tone: "mute", text: "Same" } };
  return (
    <Modal open={open} onClose={onClose} title={`Import ${title.toLowerCase()} from Excel`} wide>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-ink-soft">
        <li>Start from the <a className="font-medium text-pine-700 underline" href={`/api/admin/export/${kind}`} download>current list as Excel</a>: the columns are already right.</li>
        <li>Change rows or add new ones, and save it as .xlsx (or .csv).</li>
        <li>Check it here first. A row whose name is in the list changes that row; any other row is added. Nothing is deleted.</li>
      </ol>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-center">
        <input type="file" accept=".xlsx,.csv" className="text-sm" onChange={(e) => { setFile(e.target.files[0] || null); setCheck(null); }} />
        <Button variant="ghost" onClick={look} disabled={!file} loading={busy === "check"}><FileSpreadsheet className="h-4 w-4" /> Check the file</Button>
      </div>
      {error && <p className="mt-3 text-sm text-stop">{error}</p>}
      {check && (
        <div className="mt-5">
          <div className="flex flex-wrap gap-2 text-sm">
            <Badge tone="go">{check.added} new</Badge><Badge tone="gold">{check.changed} changed</Badge><Badge tone="mute">{check.same} the same</Badge>
            {check.errors.length > 0 && <Badge tone="stop">{check.errors.length} with a problem</Badge>}
          </div>
          {check.ignored?.length > 0 && <p className="mt-2 text-xs text-ink-mute">Columns not used: {check.ignored.join(", ")}.</p>}
          {check.errors.length > 0 && (
            <div className="mt-3 rounded-xl border border-stop/30 bg-stop/5 p-3">
              <p className="text-sm font-semibold text-stop">Nothing is saved while a row has a problem. Fix these rows in the file and check it again.</p>
              <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto text-xs text-ink-soft">{check.errors.map((e) => <li key={`${e.row}${e.message}`}><b>Row {e.row}:</b> {e.message}</li>)}</ul>
            </div>
          )}
          {check.rows.some((r) => r.action !== "same") && (
            <div className="mt-3 max-h-56 overflow-y-auto rounded-xl border border-paper-line">
              <table className="w-full text-xs">
                <tbody>{check.rows.filter((r) => r.action !== "same").map((r) => <tr key={r.row} className="border-t border-paper-line first:border-0"><td className="px-3 py-1.5 text-ink-mute">Row {r.row}</td><td className="px-3 py-1.5"><Badge tone={ACTION[r.action].tone}>{ACTION[r.action].text}</Badge></td><td className="px-3 py-1.5 font-semibold">{r.name}</td></tr>)}</tbody>
              </table>
            </div>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={onClose}>Cancel</Button>
            <Button onClick={write} loading={busy === "write"} disabled={!check.ok || check.added + check.changed === 0}><Save className="h-4 w-4" /> Save {check.added + check.changed} row{check.added + check.changed === 1 ? "" : "s"}</Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
