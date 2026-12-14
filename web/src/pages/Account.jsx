// My account: who I am in DealBridge, and my own password. A temporary password from the administrator is changed here first.
import { motion } from "framer-motion";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { companyName, useAuth } from "../auth";
import { Avatar, Badge, Button, Card, Field, useToast } from "../components/ui";
import { api } from "../lib";

export default function Account() {
  const { user, setUser, health } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [f, setF] = useState({ current: "", new: "", again: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = user.must_change;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const save = async (e) => {
    e.preventDefault();
    setError("");
    if (f.new.length < 8) return setError("The new password must have at least 8 characters.");
    if (f.new !== f.again) return setError("The two new passwords are not the same.");
    setBusy(true);
    try {
      const u = await api("/api/me/password", { method: "POST", body: { current: f.current, new: f.new } });
      setUser(u);
      setF({ current: "", new: "", again: "" });
      toast("Your password is changed.");
      if (first) navigate("/app");
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="mx-auto max-w-4xl">
      <div className="label">Your account</div>
      <h1 className="mt-1 text-4xl font-semibold">My account</h1>
      {first && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-4 rounded-2xl border border-gold-300 bg-gold-50 p-4 text-sm text-pine-900">
          <b>Choose your own password to start.</b> Your administrator gave you a temporary one. Choose a password only you know; nobody at DealBridge will ask you for it.
        </motion.div>
      )}
      <div className="mt-6 grid gap-6 md:grid-cols-[1fr_1.25fr]">
        <Card className="p-5">
          <div className="flex items-center gap-3">
            <Avatar name={user.name} tint="bg-gold-400 text-pine-900" size="h-12 w-12" />
            <div><div className="font-display text-xl font-semibold">{user.name}</div><div className="text-sm text-ink-mute">{user.label}</div></div>
          </div>
          <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-ink-mute">Username</dt><dd className="font-medium">{user.username}</dd>
            <dt className="text-ink-mute">Company</dt><dd className="font-medium">{user.company || companyName(health, user.side)}</dd>
            <dt className="text-ink-mute">In a deal</dt><dd>{user.side === "seller" ? "The selling side" : "The buying side"}</dd>
          </dl>
          {user.is_admin && <Badge tone="gold" className="mt-4"><ShieldCheck className="h-3.5 w-3.5" /> Administrator of your company</Badge>}
          <p className="mt-4 text-xs text-ink-mute">Your name and role are set by your company's administrator on the Admin page.</p>
        </Card>
        <Card className="p-5">
          <h2 className="text-xl font-semibold">{first ? "Choose your password" : "Change your password"}</h2>
          <form onSubmit={save} className="mt-4 grid gap-4">
            <Field label={first ? "Temporary password" : "Current password"}><input className="input" type="password" autoComplete="current-password" value={f.current} onChange={set("current")} required /></Field>
            <Field label="New password" hint="At least 8 characters, not your username, and not an easy one such as password1.">
              <input className="input" type="password" autoComplete="new-password" value={f.new} onChange={set("new")} required />
            </Field>
            <Field label="New password again"><input className="input" type="password" autoComplete="new-password" value={f.again} onChange={set("again")} required /></Field>
            {error && <p className="text-sm text-stop">{error}</p>}
            <Button type="submit" loading={busy}><KeyRound className="h-4 w-4" /> Save the new password</Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
