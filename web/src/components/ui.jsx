// The small building blocks every page uses, so the whole site looks and moves the same way.
import { animate, AnimatePresence, motion, useMotionValue, useTransform } from "framer-motion";
import { Loader2, X } from "lucide-react";
import { createContext, useContext, useEffect, useState } from "react";

export function Button({ variant = "primary", size = "md", className = "", loading, children, ...props }) {
  const look = {
    primary: "bg-pine-700 text-white hover:bg-pine-800 shadow-lift",
    gold: "bg-gold-400 text-pine-900 hover:bg-gold-300",
    ghost: "bg-white text-ink border border-paper-line hover:border-pine-200 hover:bg-pine-50",
    danger: "bg-white text-stop border border-stop/30 hover:bg-stop/5",
    quiet: "text-ink-soft hover:bg-pine-50",
  }[variant];
  const dim = { sm: "px-3 py-1.5 text-xs", md: "px-4 py-2 text-sm", lg: "px-6 py-3 text-base" }[size];
  return (
    <motion.button whileTap={{ scale: 0.97 }} className={`inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-xl font-medium transition disabled:opacity-50 disabled:cursor-not-allowed ${look} ${dim} ${className}`}
      disabled={loading || props.disabled} {...props}>
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </motion.button>
  );
}

export function Card({ className = "", children, ...props }) {
  return <motion.div layout="position" className={`card ${className}`} {...props}>{children}</motion.div>;
}

const TONES = {
  pine: "bg-pine-50 text-pine-700", gold: "bg-gold-100 text-gold-600", go: "bg-go/10 text-go", warn: "bg-warn/10 text-warn",
  stop: "bg-stop/10 text-stop", mute: "bg-paper-deep text-ink-mute", ink: "bg-ink text-white",
};
export function Badge({ tone = "pine", className = "", children }) {
  return <span className={`chip ${TONES[tone] || TONES.pine} ${className}`}>{children}</span>;
}
export const colorTone = (c) => ({ green: "go", yellow: "warn", red: "stop" }[c] || "mute");

export function CountUp({ value, format = (v) => Math.round(v).toLocaleString("en-IN"), duration = 1.1 }) {
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => format(v));
  useEffect(() => {
    const c = animate(mv, Number(value) || 0, { duration, ease: [0.16, 1, 0.3, 1] });
    return () => c.stop();
  }, [value]);
  return <motion.span>{text}</motion.span>;
}

export function Stat({ label, value, format, hint, tone = "pine", icon: Icon }) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        {Icon && <span className={`rounded-lg p-1.5 ${TONES[tone]}`}><Icon className="h-4 w-4" /></span>}
      </div>
      <div className="mt-3 font-display text-3xl font-semibold text-ink">
        {typeof value === "number" ? <CountUp value={value} format={format} /> : value}
      </div>
      {hint && <p className="mt-1 text-xs text-ink-mute">{hint}</p>}
    </Card>
  );
}

export function Avatar({ name, tint = "bg-pine-100 text-pine-700", size = "h-9 w-9", emoji }) {
  return (
    <div className={`relative flex ${size} shrink-0 items-center justify-center rounded-full font-semibold ${tint}`}>
      {(name || "?").slice(0, 1)}
      {emoji && <span className="absolute -bottom-1 -right-1 text-sm leading-none">{emoji}</span>}
    </div>
  );
}

export function Spinner({ label }) {
  return <div className="flex items-center gap-2 text-sm text-ink-mute"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;
}

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-paper-line px-6 py-12 text-center">
      {Icon && <Icon className="mb-3 h-8 w-8 text-pine-200" />}
      <p className="font-display text-lg text-ink">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-ink-mute">{children}</div>}
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div className={`card max-h-[90vh] w-full overflow-y-auto p-6 ${wide ? "max-w-3xl" : "max-w-lg"}`} initial={{ y: 24, scale: 0.97 }} animate={{ y: 0, scale: 1 }}
            exit={{ y: 24, opacity: 0 }} transition={{ type: "spring", damping: 24, stiffness: 300 }} onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-start justify-between gap-4">
              <h3 className="text-xl font-semibold">{title}</h3>
              <button onClick={onClose} className="rounded-lg p-1 text-ink-mute hover:bg-pine-50"><X className="h-5 w-5" /></button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="inline-flex rounded-xl bg-paper-deep p-1">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)} className={`relative rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${value === t.id ? "text-pine-800" : "text-ink-mute hover:text-ink"}`}>
          {value === t.id && <motion.span layoutId={`tab-${tabs.map((x) => x.id).join("")}`} className="absolute inset-0 rounded-lg bg-white shadow-sm" transition={{ type: "spring", damping: 30, stiffness: 400 }} />}
          <span className="relative">{t.label}</span>
        </button>
      ))}
    </div>
  );
}

export function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-xs text-ink-mute">{hint}</span>}
    </label>
  );
}

// A dial that sweeps to the health of an offer: green safe, amber borderline, red risky.
export function HealthDial({ color = "green", label, size = 150 }) {
  const angle = { green: -55, yellow: 0, red: 55 }[color] ?? 0;
  const text = { green: "Safe", yellow: "Borderline", red: "Risky" }[color] || "–";
  return (
    <div className="flex flex-col items-center">
      <svg width={size} height={size * 0.62} viewBox="0 0 120 74">
        <path d="M10 64 A50 50 0 0 1 43 17" stroke="#1F8A5B" strokeWidth="10" fill="none" strokeLinecap="round" />
        <path d="M47 15 A50 50 0 0 1 73 15" stroke="#E3A13B" strokeWidth="10" fill="none" />
        <path d="M77 17 A50 50 0 0 1 110 64" stroke="#C2412D" strokeWidth="10" fill="none" strokeLinecap="round" />
        <motion.g initial={{ rotate: -90 }} animate={{ rotate: angle }} transition={{ type: "spring", damping: 12, stiffness: 90 }} style={{ originX: "60px", originY: "64px" }}>
          <line x1="60" y1="64" x2="60" y2="22" stroke="#16201C" strokeWidth="3" strokeLinecap="round" />
        </motion.g>
        <circle cx="60" cy="64" r="5" fill="#16201C" />
      </svg>
      <div className="-mt-1 text-center">
        <div className={`font-display text-lg font-semibold ${{ green: "text-go", yellow: "text-warn", red: "text-stop" }[color] || ""}`}>{text}</div>
        {label && <div className="text-xs text-ink-mute">{label}</div>}
      </div>
    </div>
  );
}

// Toasts: short messages that slide in at the corner.
const ToastContext = createContext(() => {});
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = (text, tone = "pine") => {
    const id = Math.random();
    setItems((x) => [...x, { id, text, tone }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), 4200);
  };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="fixed bottom-5 right-5 z-[60] flex w-80 flex-col gap-2">
        <AnimatePresence>
          {items.map((t) => (
            <motion.div key={t.id} initial={{ x: 60, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 60, opacity: 0 }}
              className={`rounded-xl border px-4 py-3 text-sm shadow-card ${t.tone === "stop" ? "border-stop/30 bg-white text-stop" : "border-paper-line bg-white text-ink"}`}>
              {t.text}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}
export const useToast = () => useContext(ToastContext);

export const fadeUp = { hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0, transition: { type: "spring", damping: 22, stiffness: 220 } } };
export const stagger = { hidden: {}, show: { transition: { staggerChildren: 0.06 } } };
