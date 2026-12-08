// The frame around every page after login: the sidebar (only the pages this role may open), the top bar, and page transitions.
import { AnimatePresence, motion } from "framer-motion";
import { ClipboardCheck, ClipboardList, FileSearch, FileText, Handshake, Languages, LineChart, LogOut, MonitorPlay, ScrollText, ShieldCheck, Store, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { api, ROLE_NAV } from "../lib";
import { Avatar } from "./ui";

// Demo mode (python serve_web.py): what it changes, how much of Groq's free daily limit is used, and whether the local model
// is standing in. Shown on every page so it is always clear how the AIs are speaking.
function DemoStatus() {
  const [h, setH] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const load = () => api("/api/health").then(setH).catch(() => {});
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, []);
  if (!h?.demo_mode) return null;
  const s = h.llm;
  const used = s.today?.[s.provider]?.tokens || 0;
  const limit = s.daily_tokens;
  const share = limit ? Math.min(1, used / limit) : 0;
  const paused = s.paused?.[s.provider];
  return (
    <div className="relative">
      <button onClick={() => setOpen(!open)} className={`chip whitespace-nowrap border ${paused ? "border-warn/40 bg-warn/10 text-warn" : "border-gold-300 bg-gold-50 text-gold-600"}`}>
        <MonitorPlay className="h-3.5 w-3.5" /> Demo mode
        {limit && <span className="hidden opacity-80 sm:inline">· Groq {Math.round(used / 1000)}k of {Math.round(limit / 1000)}k today</span>}
        {paused && <span className="hidden sm:inline">· local model speaking</span>}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} className="card fixed inset-x-3 top-16 z-40 p-4 text-sm sm:absolute sm:inset-x-auto sm:right-0 sm:top-10 sm:w-80">
            <div className="font-semibold">Demo mode is on</div>
            <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-ink-soft">
              <li>When the AIs meet a situation they have negotiated before, they use the words they wrote then ({s.usage.reused} replies reused since the server started).</li>
              <li>A refused message is rewritten once at most, then the safe fallback message is sent.</li>
              <li>If Groq's daily limit is used up or Groq cannot be reached, the local model{s.fallback ? ` (${s.fallback})` : ""} speaks instead.</li>
            </ul>
            {paused && <p className="mt-2 rounded-lg bg-warn/10 px-2.5 py-1.5 text-xs text-warn">Groq is paused because {paused}: the local model is speaking, so turns are slower.</p>}
            {limit && (
              <div className="mt-3">
                <div className="flex justify-between text-xs"><span className="text-ink-mute">Groq tokens used today</span><span className="font-semibold tabular-nums">{used.toLocaleString("en-IN")} of {limit.toLocaleString("en-IN")}</span></div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-paper-deep"><div className={`h-full rounded-full ${share < 0.6 ? "bg-go" : share < 0.9 ? "bg-warn" : "bg-stop"}`} style={{ width: `${share * 100}%` }} /></div>
                <p className="mt-1 text-[11px] text-ink-mute">Counted by DealBridge on this laptop today; other apps using the same key are not included.</p>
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
};
// The sidebar follows the order of a deal, so the pages are found where they are used.
const GROUPS = [
  { title: "", items: ["home"] },
  { title: "1 · Prepare", items: ["requisitions", "quotes", "vendors", "contracts"] },
  { title: "2 · Negotiate", items: ["deals"] },
  { title: "3 · Approve", items: ["approvals"] },
  { title: "4 · Close and track", items: ["insights", "audit", "survey"] },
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

export default function Shell() {
  const { user, logout, lang, setLang } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const allowed = ROLE_NAV[user.role] || [];
  const groups = GROUPS.map((g) => ({ ...g, items: g.items.filter((k) => allowed.includes(k)).map((k) => NAV[k]) })).filter((g) => g.items.length);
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
          <div className="flex items-center gap-3">
            <Avatar name={user.name} tint="bg-gold-400 text-pine-900" />
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-white">{user.name}</div>
              <div className="truncate text-xs text-pine-200">{user.label}</div>
            </div>
          </div>
          <button onClick={async () => { await logout(); navigate("/login"); }} className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg py-1.5 text-xs text-pine-200 hover:bg-white/10 hover:text-white">
            <LogOut className="h-3.5 w-3.5" /> Log out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-paper-line bg-paper/85 px-3 py-3 backdrop-blur sm:gap-3 sm:px-5 md:px-8">
          <div className="flex items-center gap-3 md:hidden"><Logo compact /></div>
          <div className="hidden text-sm text-ink-mute md:block">{user.side === "seller" ? "Seller side" : "Buyer side"} · {user.label}</div>
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            <DemoStatus />
            <Languages className="hidden h-4 w-4 shrink-0 text-ink-mute sm:block" />
            <select value={lang} onChange={(e) => setLang(e.target.value)} className="rounded-lg border border-paper-line bg-white px-2 py-1 text-sm" title="Language of the deal explanations">
              {LANGS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
            <button onClick={async () => { await logout(); navigate("/login"); }} className="rounded-lg p-1.5 text-ink-mute hover:bg-pine-50 md:hidden" title="Log out"><LogOut className="h-4 w-4" /></button>
          </div>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b border-paper-line bg-white px-3 py-2 md:hidden">
          {groups.flatMap((g) => g.items).map(({ to, label, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium ${isActive ? "bg-pine-700 text-white" : "text-ink-soft"}`}>{label}</NavLink>
          ))}
        </nav>
        <main className="flex-1 overflow-x-hidden px-5 py-6 md:px-8 md:py-8">
          {/* each page slides in; no exit animation, so a new page never waits for the old one to leave */}
          <motion.div key={location.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}>
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  );
}
