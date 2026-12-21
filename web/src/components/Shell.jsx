// The frame around every page after login: the sidebar (only the pages this role may open, and the Admin page for the company's
// administrators), the top bar, and page transitions.
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeftRight, ClipboardCheck, ClipboardList, Cpu, FileSearch, FileText, GraduationCap, Handshake, Languages, LineChart, LogOut, ScrollText, Settings2, ShieldCheck, Store, Sun, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { companyName, useAuth } from "../auth";
import { api, ROLE_NAV } from "../lib";
import { Avatar } from "./ui";

// How the AIs are speaking, shown only when there is something to know: practice mode (python serve_web.py --demo, for rehearsing),
// or the local model standing in because Groq's free daily limit is used up or Groq cannot be reached.
function ModelStatus() {
  const { health: h, refreshHealth } = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const t = setInterval(refreshHealth, 15000);
    return () => clearInterval(t);
  }, []);
  const s = h?.llm;
  if (!s) return null;
  const paused = s.paused?.[s.provider];
  const practice = h.demo_mode;
  if (!practice && !paused) return null; // the real system with Groq answering: nothing to say
  const used = s.today?.[s.provider]?.calls || 0; // Groq's free plan counts requests a day, for each model on its own
  const limit = s.daily_requests;
  const models = s.models?.length || 1;
  const share = limit ? Math.min(1, used / limit) : 0;
  const local = `the local model${s.fallback ? ` (${s.fallback})` : ""}`;
  return (
    <div className="relative">
      <button onClick={() => setOpen(!open)} className={`chip whitespace-nowrap border ${paused ? "border-warn/40 bg-warn/10 text-warn" : "border-gold-300 bg-gold-50 text-gold-600"}`}>
        {practice ? <><GraduationCap className="h-3.5 w-3.5" /> Practice mode</> : <><Cpu className="h-3.5 w-3.5" /> Local model speaking</>}
        {practice && limit && <span className="hidden opacity-80 sm:inline">· Groq {used} of {limit} today</span>}
        {practice && paused && <span className="hidden sm:inline">· local model speaking</span>}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} className="card fixed inset-x-3 top-16 z-40 p-4 text-sm sm:absolute sm:inset-x-auto sm:right-0 sm:top-10 sm:w-80">
            {practice ? (
              <>
                <div className="font-semibold">Practice mode is on</div>
                <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-ink-soft">
                  <li>For rehearsing a presentation: the starting accounts can log in with one click.</li>
                  <li>When the AIs meet a situation they have negotiated before, they use the words they wrote then ({s.usage?.reused ?? 0} replies reused since the server started).</li>
                  <li>A refused message is rewritten once at most, then the safe fallback message is sent.</li>
                  <li>{models > 1 ? `When one of Groq's ${models} models has used up its own daily limit, the next one speaks; when all have, or Groq cannot be reached, ` : "If Groq's daily limit is used up or Groq cannot be reached, "}{local} speaks instead.</li>
                </ul>
                {paused && <p className="mt-2 rounded-lg bg-warn/10 px-2.5 py-1.5 text-xs text-warn">Groq is paused because {paused}: {local} is speaking, so turns are slower.</p>}
              </>
            ) : (
              <>
                <div className="font-semibold">The local model is speaking</div>
                <p className="mt-2 text-xs leading-relaxed text-ink-soft">Groq is paused because {paused}, so {local} on this computer writes the AIs' words. Turns are slower; every offer is checked against the rules the same way.</p>
              </>
            )}
            {limit && (
              <div className="mt-3">
                <div className="flex justify-between text-xs"><span className="text-ink-mute">Groq requests used today</span><span className="font-semibold tabular-nums">{used.toLocaleString("en-IN")} of {limit.toLocaleString("en-IN")}</span></div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-paper-deep"><div className={`h-full rounded-full ${share < 0.6 ? "bg-go" : share < 0.9 ? "bg-warn" : "bg-stop"}`} style={{ width: `${share * 100}%` }} /></div>
                <p className="mt-1 text-[11px] text-ink-mute">{models > 1 ? `${limit / models} a day for each of ${models} models. ` : ""}Counted by DealBridge on this computer today; other apps using the same key are not included.</p>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

const NAV = {
  home: { to: "/app", label: "Today", icon: Sun, end: true },
  requisitions: { to: "/app/requisitions", label: "Requisitions", icon: ClipboardList },
  deals: { to: "/app/deals", label: "Deals", icon: Handshake },
  approvals: { to: "/app/approvals", label: "Approvals & tasks", icon: ShieldCheck },
  insights: { to: "/app/insights", label: "Insights", icon: LineChart },
  audit: { to: "/app/audit", label: "Audit log", icon: ScrollText },
  quotes: { to: "/app/quotes", label: "Quotations", icon: FileSearch },
  vendors: { to: "/app/vendors", label: "Vendors", icon: Store },
  contracts: { to: "/app/contracts", label: "Contract check", icon: FileText },
  survey: { to: "/app/survey", label: "Classmate survey", icon: ClipboardCheck },
  admin: { to: "/app/admin", label: "Admin", icon: Settings2 },
  account: { to: "/app/account", label: "My account", icon: UserRound },
};
// The sidebar follows the order of a deal, so the pages are found where they are used.
const GROUPS = [
  { title: "", items: ["home"] },
  { title: "1 · Prepare", items: ["requisitions", "quotes", "vendors", "contracts"] },
  { title: "2 · Negotiate", items: ["deals"] },
  { title: "3 · Approve", items: ["approvals"] },
  { title: "4 · Close and track", items: ["insights", "audit", "survey"] },
  { title: "Your company", items: ["admin"] },
];
const LANGS = [{ id: "en", label: "English" }, { id: "hi", label: "हिन्दी" }, { id: "kn", label: "ಕನ್ನಡ" }];

// compact: on a phone only the mark is shown (the name comes back from 640 px), so the top bar fits a 360 px screen
export function Logo({ light, compact }) {
  return (
    <div className="flex shrink-0 items-center gap-2.5" aria-label="DealBridge">
      <svg width="34" height="34" viewBox="0 0 64 64" aria-hidden>
        <rect width="64" height="64" rx="16" fill={light ? "#E3A13B" : "#0F3D33"} />
        <path d="M16 26h26l-7-7M48 38H22l7 7" stroke={light ? "#0F3D33" : "#E3A13B"} strokeWidth="6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={`${compact ? "hidden sm:inline" : ""} font-display text-xl font-semibold ${light ? "text-white" : "text-pine-800"}`}>DealBridge</span>
    </div>
  );
}

// A company login (buyer, seller) works in any role of its own company: this menu switches the role, and the page starts again on
// Today for that role. A person's own login has one role and does not show it.
function RoleSwitch() {
  const { user, setUser } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const change = async (role) => {
    setBusy(true);
    try { setUser(await api("/api/me/role", { method: "POST", body: { role } })); navigate("/app"); }
    catch (e) { window.alert(e.message); }
    finally { setBusy(false); }
  };
  return (
    <label className="flex min-w-0 items-center gap-1.5 text-sm" title="Switch to another role of your company">
      <ArrowLeftRight className="h-4 w-4 shrink-0 text-gold-600" />
      <span className="whitespace-nowrap text-ink-mute">Working as</span>
      <select value={user.role} disabled={busy} onChange={(e) => change(e.target.value)} aria-label="Working as"
        className="min-w-0 rounded-lg border border-gold-300 bg-gold-50 px-2 py-1 text-sm font-semibold text-pine-800">
        {user.roles.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}
      </select>
    </label>
  );
}

export default function Shell() {
  const { user, logout, lang, setLang, health } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  // a temporary password from the administrator: only My account until the person chooses their own
  const allowed = user.must_change ? [] : [...(ROLE_NAV[user.role] || []), ...(user.is_admin ? ["admin"] : [])];
  const groups = GROUPS.map((g) => ({ ...g, items: g.items.filter((k) => allowed.includes(k)).map((k) => NAV[k]) })).filter((g) => g.items.length);
  const out = async () => { await logout(); navigate("/login"); };
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-pine-800 px-4 py-6 text-pine-100 md:flex">
        <div className="px-2"><Logo light /></div>
        <nav className="mt-8 flex flex-1 flex-col gap-4 overflow-y-auto">
          {groups.map((g) => (
            <div key={g.title || "top"}>
              {g.title && <div className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-[.16em] text-pine-400">{g.title}</div>}
              <div className="flex flex-col gap-0.5">
                {g.items.map(({ to, label, icon: Icon, end }) => (
                  <NavLink key={to} to={to} end={end} className={({ isActive }) => `group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${isActive ? "text-white" : "text-pine-200 hover:text-white"}`}>
                    {({ isActive }) => (
                      <>
                        {isActive && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-xl bg-white/10" transition={{ type: "spring", damping: 30, stiffness: 380 }} />}
                        <Icon className={`relative h-4 w-4 ${isActive ? "text-gold-300" : ""}`} />
                        <span className="relative">{label}</span>
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <div className="rounded-2xl bg-white/5 p-3">
          <NavLink to="/app/account" className="flex items-center gap-3 rounded-xl p-1 transition hover:bg-white/5" title="My account">
            <Avatar name={user.name} tint="bg-gold-400 text-pine-900" />
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-white">{user.name}</div>
              <div className="truncate text-xs text-pine-200">{user.label}{user.is_admin ? " · administrator" : ""}</div>
            </div>
          </NavLink>
          <div className="mt-2 grid grid-cols-2 gap-1">
            <NavLink to="/app/account" className="flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs text-pine-200 hover:bg-white/10 hover:text-white"><UserRound className="h-3.5 w-3.5" /> My account</NavLink>
            <button onClick={out} className="flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs text-pine-200 hover:bg-white/10 hover:text-white"><LogOut className="h-3.5 w-3.5" /> Log out</button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-paper-line bg-paper/85 px-3 py-3 backdrop-blur sm:gap-3 sm:px-5 md:px-8">
          <div className="flex items-center gap-3 md:hidden"><Logo compact /></div>
          {user.all_roles && !user.must_change
            ? <div className="hidden items-center gap-2 text-sm text-ink-mute md:flex"><span className="whitespace-nowrap">{user.company || companyName(health, user.side)} ·</span><RoleSwitch /></div>
            : <div className="hidden text-sm text-ink-mute md:block">{user.company || companyName(health, user.side)} · {user.label}</div>}
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            <ModelStatus />
            <Languages className="hidden h-4 w-4 shrink-0 text-ink-mute sm:block" />
            <select value={lang} onChange={(e) => setLang(e.target.value)} className="rounded-lg border border-paper-line bg-white px-2 py-1 text-sm" title="Language of the deal explanations">
              {LANGS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
            <NavLink to="/app/account" className="rounded-lg p-1.5 text-ink-mute hover:bg-pine-50 md:hidden" title="My account"><UserRound className="h-4 w-4" /></NavLink>
            <button onClick={out} className="rounded-lg p-1.5 text-ink-mute hover:bg-pine-50 md:hidden" title="Log out"><LogOut className="h-4 w-4" /></button>
          </div>
        </header>
        {user.all_roles && !user.must_change && <div className="flex border-b border-paper-line bg-paper px-3 py-2 md:hidden"><RoleSwitch /></div>}
        {groups.length > 0 && (
          <nav className="flex gap-1 overflow-x-auto border-b border-paper-line bg-white px-3 py-2 md:hidden">
            {groups.flatMap((g) => g.items).map(({ to, label, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium ${isActive ? "bg-pine-700 text-white" : "text-ink-soft"}`}>{label}</NavLink>
            ))}
          </nav>
        )}
        <main className="flex-1 overflow-x-hidden px-5 py-6 md:px-8 md:py-8">
          {/* each page slides in; no exit animation, so a new page never waits for the old one to leave */}
          <motion.div key={`${location.pathname}|${user.role}`} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}>
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  );
}
