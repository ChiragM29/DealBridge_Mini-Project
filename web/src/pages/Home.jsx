// "Today": what needs this person now, the same digest the Telegram bot sends each morning, and the money still to come in.
import { motion } from "framer-motion";
import { ArrowRight, BellRing, CalendarClock, CheckCircle2, ClipboardList, Clock3, FileCheck2, FileSearch, Handshake, IndianRupee, MessageCircle, PenLine, Plus, Send, ShieldCheck, Trophy } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Card, Empty, fadeUp, Stat, stagger, useToast } from "../components/ui";
import { api, lakh, PAYMENT_ROLES, rupees, short } from "../lib";

const TASKS = "/app/approvals";
// What to do next, by role; the amounts are the company's own sign-off amounts (Admin page), L("legal_value") = "Rs 10 lakh"
const NEXT = (L, lim) => ({
  requester: { text: "When your department needs something, raise a purchase requisition. The Purchase Manager approves it, then Procurement asks the vendor.", primary: { to: "/app/requisitions", label: "Raise a requisition", icon: ClipboardList } },
  purchase_manager: { text: `Approve the requisitions that need you, and sign off purchases of ${L("purchase_manager_value")} or more.`, primary: { to: TASKS, label: "Open my tasks", icon: ShieldCheck }, secondary: { to: "/app/requisitions", label: "Requisitions", icon: ClipboardList } },
  stores: { text: "When goods arrive against a purchase order, check them and record the goods received note (GRN).", primary: { to: TASKS, label: "Open my tasks", icon: FileCheck2 } },
  accounts_payable: { text: "Match each purchase order, goods received note and tax invoice, then release the payment.", primary: { to: TASKS, label: "Open my tasks", icon: IndianRupee } },
  credit_controller: { text: "Sign off deals that give long credit to medium- or high-risk customers. The dashboard shows the cash still to come in.", primary: { to: TASKS, label: "Open my sign-offs", icon: PenLine }, secondary: { to: "/app/insights", label: "Dashboard", icon: Trophy } },
  legal_manager: { text: `Review the contract of every deal of ${L("legal_value")} or more before it is signed. The contract checker reads clauses for you.`, primary: { to: TASKS, label: "Open my sign-offs", icon: PenLine }, secondary: { to: "/app/contracts", label: "Check a contract", icon: FileSearch } },
  director: { text: `Sign deals of ${L("director_value")} or more and any discount of ${lim ? `${+lim.director_discount}%` : "..."} or more. The dashboard and the audit log show the whole picture.`, primary: { to: TASKS, label: "Open my sign-offs", icon: PenLine }, secondary: { to: "/app/insights", label: "Dashboard", icon: Trophy } },
  accounts_receivable: { text: "Issue the tax invoice once the sales order is confirmed, and confirm each payment when the money arrives.", primary: { to: TASKS, label: "Open my tasks", icon: FileCheck2 }, secondary: { to: "/app/insights", label: "Cash forecast", icon: Trophy } },
  procurement_officer: { text: "Start with a purchase request, or prepare first by reading the vendors' quotations.", primary: { to: "/app/deals?new=1", label: "New purchase request", icon: Plus }, secondary: { to: "/app/quotes", label: "Read quotations", icon: FileSearch } },
  salesperson: { text: "Requests from buyers arrive in Deals. Meera negotiates for you inside the rules; open a deal to watch her or take over.", primary: { to: "/app/deals", label: "Open my deals", icon: Handshake } },
  sales_manager: { text: "Approve the deals that need you, then check the dashboard for cash coming in and anything unusual.", primary: { to: "/app/approvals", label: "Open approvals", icon: ShieldCheck }, secondary: { to: "/app/insights", label: "Dashboard", icon: Trophy } },
  finance_head: { text: "Approve the purchases that need you, and check quotations and contracts before money leaves.", primary: { to: "/app/approvals", label: "Open approvals", icon: ShieldCheck }, secondary: { to: "/app/contracts", label: "Check a contract", icon: FileSearch } },
});

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

function Row({ to, title, sub, right, icon: Icon = ArrowRight, tone = "pine" }) {
  return (
    <Link to={to} className="group flex items-center gap-3 rounded-xl px-3 py-3 transition hover:bg-pine-50">
      <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${tone === "stop" ? "bg-stop/10 text-stop" : tone === "warn" ? "bg-warn/10 text-warn" : "bg-pine-50 text-pine-700"}`}><Icon className="h-4 w-4" /></span>
      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{title}</span><span className="block truncate text-xs text-ink-mute">{sub}</span></span>
      {right}
      <ArrowRight className="h-4 w-4 text-ink-mute opacity-0 transition group-hover:translate-x-0.5 group-hover:opacity-100" />
    </Link>
  );
}

export default function Home() {
  const { user, health } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [d, setD] = useState(null);
  const [deals, setDeals] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [lim, setLim] = useState(null);
  const [code, setCode] = useState("");
  const seller = user.side === "seller";
  // the test clock moves "today" for everyone: an administrator's tool (and the seller's staff while rehearsing in practice mode)
  const canMoveClock = seller && (user.is_admin || health?.demo_mode);
  useEffect(() => { api("/api/meta").then((m) => setLim(m.limits)).catch(() => {}); }, []);

  const load = () => {
    api("/api/digest").then(setD).catch((e) => toast(e.message, "stop"));
    api("/api/deals").then(setDeals).catch(() => {});
    api("/api/tasks").then((t) => setTasks(t.filter((x) => x.kind !== "manager" && x.kind !== "accept"))).catch(() => {}); // managers' decisions come with the digest
  };
  useEffect(() => {
    load();
    const t = setInterval(load, 10000); // work done on another device shows up here
    return () => clearInterval(t);
  }, []);

  const clock = async (days) => setD(await api("/api/digest/clock", { method: "POST", body: { days } }));
  const paid = async (id) => {
    try {
      const r = await api(`/api/payments/${id}/paid`, { method: "POST" });
      toast(r.days_late ? `Payment recorded, ${r.days_late} days late.` : "Payment recorded, on time.");
      load();
    } catch (e) { toast(e.message, "stop"); }
  };
  const telegram = async () => setCode((await api("/api/telegram/code", { method: "POST" })).code);

  const count = (lane) => deals.filter((x) => x.lane === lane).length;
  const next = NEXT((k) => (lim ? lakh(lim[k]) : "..."), lim)[user.role];
  const g = d?.digest;
  const day = d ? new Date(d.as_of + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "";
  const needs = g ? [...g.actions.map((a) => ({ ...a, kind: "move" })), ...g.approvals.map((a) => ({ ...a, kind: "approve" }))] : [];
  const taskIcon = { signoff: PenLine, fulfil: FileCheck2, requisition: ClipboardList, order: Handshake };
  const total = needs.length + tasks.length;

  return (
    <motion.div variants={stagger} initial="hidden" animate="show" className="mx-auto max-w-6xl space-y-6">
      <motion.div variants={fadeUp} className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm text-ink-mute">{day || <span className="skeleton h-4 w-40" />}{d?.offset > 0 && <Badge tone="gold">test clock +{d.offset} days</Badge>}</div>
          <h1 className="mt-1 text-4xl font-semibold">{greeting()}, {user.all_roles ? user.label : user.name.split(" ")[0]}.</h1>
          <p className="mt-2 max-w-2xl text-ink-soft">{next.text}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {next.secondary && <Button variant="ghost" onClick={() => navigate(next.secondary.to)}><next.secondary.icon className="h-4 w-4" />{next.secondary.label}</Button>}
          <Button onClick={() => navigate(next.primary.to)}><next.primary.icon className="h-4 w-4" />{next.primary.label}</Button>
        </div>
      </motion.div>

      <motion.div variants={fadeUp} className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Your move" value={count("your_move")} icon={Clock3} tone="gold" hint="deals waiting for your reply" />
        <Stat label="Negotiating" value={count("negotiating")} icon={MessageCircle} hint="the AIs are talking" />
        <Stat label="Needs approval" value={count("approval")} icon={ShieldCheck} tone="warn" hint="waiting for a manager or sign-offs" />
        <Stat label="Won" value={count("won")} icon={CheckCircle2} tone="go" hint="agreed and approved" />
      </motion.div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <motion.div variants={fadeUp}>
          <Card className="p-5">
            <div className="flex items-center justify-between"><h2 className="text-xl font-semibold">Needs you now</h2>{g && <Badge tone={total ? "gold" : "go"}>{total || "all clear"}</Badge>}</div>
            <div className="mt-3 -mx-2">
              {!g && [0, 1].map((i) => <div key={i} className="skeleton mx-2 my-2 h-12" />)}
              {g && total === 0 && <Empty icon={CheckCircle2} title="Nothing needs you right now.">New requests, replies, approvals and steps of the paperwork will show up here, and in the Telegram digest.</Empty>}
              {needs.map((a) => (
                <Row key={`${a.kind}${a.deal_id}`} to={`/app/deals/${a.deal_id}`} icon={a.kind === "move" ? Clock3 : ShieldCheck} tone={a.kind === "move" ? "pine" : "warn"}
                  title={`Deal ${a.deal_id}: ${a.qty} × ${a.product}`} sub={`${seller ? a.customer : a.seller} · ${a.what}`} />
              ))}
              {tasks.map((t) => (
                <Row key={`${t.kind}${t.deal_id || t.requisition_id}${t.step || ""}`} to={t.deal_id ? `/app/deals/${t.deal_id}` : t.kind === "order" ? `/app/deals?new=1&req=${t.requisition_id}` : "/app/requisitions"}
                  icon={taskIcon[t.kind] || ShieldCheck} tone={t.kind === "signoff" ? "warn" : "pine"} title={t.what} sub={t.title} />
              ))}
            </div>
          </Card>

          {seller && (
            <Card className="mt-6 p-5">
              <div className="flex items-center justify-between"><h2 className="text-xl font-semibold">Money still to come in</h2><IndianRupee className="h-5 w-5 text-ink-mute" /></div>
              {g && (g.payments.overdue.length > 0 || g.payments.due_soon.length > 0) && (
                <div className="mt-3 -mx-2">
                  {g.payments.overdue.map((x) => <Row key={`o${x.deal_id}`} to={`/app/deals/${x.deal_id}`} icon={BellRing} tone="stop" title={`${x.customer}: ${short(x.balance)}`} sub={`Deal ${x.deal_id} · ${x.days_overdue} days overdue`} />)}
                  {g.payments.due_soon.map((x) => <Row key={`s${x.deal_id}`} to={`/app/deals/${x.deal_id}`} icon={CalendarClock} tone="warn" title={`${x.customer}: ${short(x.balance)}`} sub={`Deal ${x.deal_id} · due ${x.days_to_due === 0 ? "today" : `in ${x.days_to_due} days`}`} />)}
                </div>
              )}
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-ink-mute"><th className="pb-2 font-medium">Deal</th><th className="pb-2 font-medium">Customer</th><th className="pb-2 text-right font-medium">Balance</th><th className="pb-2 font-medium">Due</th><th /></tr></thead>
                  <tbody>
                    {(d?.waiting_payments || []).map((p) => (
                      <tr key={p.deal_id} className="border-t border-paper-line">
                        <td className="py-2.5"><Link className="font-medium text-pine-700 hover:underline" to={`/app/deals/${p.deal_id}`}>{p.deal_id}</Link></td>
                        <td className="py-2.5">{p.customer}</td>
                        <td className="py-2.5 text-right tabular-nums">{rupees(p.balance)}</td>
                        <td className="py-2.5">{new Date(p.due).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}{p.days_overdue > 0 && <Badge tone="stop" className="ml-2">{p.days_overdue} d late</Badge>}</td>
                        <td className="py-2.5 text-right">{PAYMENT_ROLES.includes(user.role) && <Button size="sm" variant="ghost" onClick={() => paid(p.deal_id)}>Mark paid</Button>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {d && !d.waiting_payments.length && <p className="py-4 text-sm text-ink-mute">No won deal is waiting for its payment.</p>}
              </div>
            </Card>
          )}
        </motion.div>

        <motion.div variants={fadeUp} className="space-y-6">
          {g && g.reminders.length > 0 && (
            <Card className="p-5">
              <h2 className="text-xl font-semibold">Reminders</h2>
              <ul className="mt-3 space-y-2">{g.reminders.map((r) => <li key={r.reminder_id} className="flex gap-2 text-sm"><BellRing className="mt-0.5 h-4 w-4 shrink-0 text-warn" />{r.message}</li>)}</ul>
            </Card>
          )}
          <Card className="overflow-hidden">
            <div className="bg-pine-800 p-5 text-white">
              <div className="flex items-center gap-2 text-gold-300"><Send className="h-4 w-4" /><span className="text-[11px] font-semibold uppercase tracking-[.12em]">On your phone</span></div>
              <h2 className="mt-2 text-xl font-semibold">Get this digest on Telegram</h2>
              <p className="mt-1 text-sm text-pine-100">Each morning the DealBridge bot sends what needs you. You can also reply to a deal from the chat.</p>
            </div>
            <div className="p-5">
              {d?.telegram_linked && <Badge tone="go" className="mb-3">Your Telegram is linked</Badge>}
              {code ? (
                <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}>
                  <div className="text-sm text-ink-soft">Send this to <b>@DealBridge_VVCE_bot</b> on Telegram:</div>
                  <div className="mt-2 rounded-xl bg-paper-deep px-4 py-3 text-center font-mono text-2xl font-semibold tracking-[.3em]">/link {code}</div>
                </motion.div>
              ) : d && !d.telegram_bot ? (
                <p className="text-sm text-ink-soft">The bot runs on the project's own computer, so linking a phone is not offered on this copy of the website. The message it sends is below.</p>
              ) : <Button variant="ghost" onClick={telegram} className="w-full">Get a link code</Button>}
              <details className="mt-4 text-sm"><summary className="cursor-pointer text-ink-mute">Preview today's message</summary><pre className="mt-2 whitespace-pre-wrap rounded-xl bg-paper px-3 py-2 font-sans text-xs text-ink-soft">{d?.text}</pre></details>
            </div>
          </Card>
          {canMoveClock && (
            <Card className="p-5">
              <h2 className="text-lg font-semibold">Test clock</h2>
              <p className="mt-1 text-sm text-ink-mute">To check the payment reminders and overdue alerts before real payments fall due: move the date forward, then reset it. It moves "today" for everyone in both companies.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="ghost" onClick={() => clock(7)}>+7 days</Button>
                <Button size="sm" variant="ghost" onClick={() => clock(30)}>+30 days</Button>
                <Button size="sm" variant="ghost" onClick={() => clock(50)}>+50 days</Button>
                <Button size="sm" variant="quiet" onClick={() => clock(0)}>Reset to today</Button>
              </div>
            </Card>
          )}
        </motion.div>
      </div>
    </motion.div>
  );
}
