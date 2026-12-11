// Who is logged in, shared with every page, and how the server is set (the two companies' names, practice mode). The login itself
// is a cookie set by api.py, and every tab of the browser shares it. So when one tab logs in, logs out or switches to another
// account, the other tabs follow (they reload): a page left open in another tab never shows one person while it acts, and
// refreshes itself, as someone else (which once wrote "permission denied" lines to the audit log for a person who had done
// nothing). A tab whose login the server ended (the person was switched off or given a new password, or the server restarted)
// goes to the login page. Two people at once need two browsers, a private window or two devices.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api } from "./lib";

const AuthContext = createContext(null);
const LOGIN_KEY = "db_login"; // written at every login, logout and switch; the other tabs hear it as a "storage" event

function announce(username) {
  try { localStorage.setItem(LOGIN_KEY, JSON.stringify({ username, at: Date.now() })); } catch { /* private mode: the tabs just do not follow */ }
}

export function AuthProvider({ children }) {
  const [user, setUserState] = useState(undefined); // undefined = still checking, null = logged out
  const [health, setHealth] = useState(null);
  const [lang, setLang] = useState(() => localStorage.getItem("db_lang") || "en");
  const current = useRef(user);
  current.current = user;
  const checking = useRef(false);

  const refreshHealth = () => api("/api/health").then(setHealth).catch(() => {});
  useEffect(() => {
    api("/api/me").then(setUserState).catch(() => setUserState(null));
    refreshHealth();
  }, []);
  useEffect(() => {
    try { localStorage.setItem("db_lang", lang); } catch { /* private mode */ }
  }, [lang]);

  useEffect(() => {
    // another tab logged in, logged out or switched account: follow it
    const onStorage = (e) => {
      if (e.key !== LOGIN_KEY || !e.newValue) return;
      let username = null;
      try { username = JSON.parse(e.newValue).username ?? null; } catch { /* not ours */ }
      if (username === (current.current?.username ?? null)) return;
      if (username && window.location.pathname === "/login") window.location.assign("/app");
      else window.location.reload();
    };
    // a request was refused (lib.js): ask once who is logged in now. Nobody: the login page. Someone else (the login changed
    // without this tab hearing it): start again as that person, on their Today page. The same person: carry on, and follow a new
    // role or a new temporary password if their administrator changed it.
    const recheck = () => {
      if (!current.current || checking.current) return;
      checking.current = true;
      api("/api/me")
        .then((u) => {
          const was = current.current;
          if (!was) return;
          if (u.username !== was.username) window.location.assign("/app");
          else if (u.role !== was.role || u.is_admin !== was.is_admin || u.must_change !== was.must_change) setUserState(u);
        })
        .catch((e) => { if (e.status === 401) setUserState(null); }) // 401: nobody; the server unreachable: nothing to follow yet
        .finally(() => { checking.current = false; });
    };
    window.addEventListener("storage", onStorage);
    window.addEventListener("db:recheck-login", recheck);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("db:recheck-login", recheck);
    };
  }, []);

  // A login, a logout or a switch to another account in this tab is announced to the other tabs; a change to the same person
  // (a new name, their own new password) is not.
  const setUser = (next) => {
    if (typeof next !== "function" && (current.current?.username ?? null) !== (next?.username ?? null)) announce(next?.username ?? null);
    setUserState(next);
  };
  const logout = async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    setUser(null);
  };
  return <AuthContext.Provider value={{ user, setUser, logout, lang, setLang, health, setHealth, refreshHealth }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

// The name of a person's own company, as its administrator set it (the seller's short name; the buying company once chosen).
export function companyName(health, side) {
  if (side === "seller") return health?.companies?.seller || "The selling company";
  return health?.companies?.buyer || "The buying company";
}
