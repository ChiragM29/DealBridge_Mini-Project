// Who is logged in, shared with every page. The login itself is a cookie set by api.py.
import { createContext, useContext, useEffect, useState } from "react";
import { api } from "./lib";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = still checking, null = logged out
  const [lang, setLang] = useState(() => localStorage.getItem("db_lang") || "en");

  useEffect(() => {
    api("/api/me").then(setUser).catch(() => setUser(null));
  }, []);
  useEffect(() => {
    try { localStorage.setItem("db_lang", lang); } catch { /* private mode */ }
  }, [lang]);

  const logout = async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    setUser(null);
  };
  return <AuthContext.Provider value={{ user, setUser, logout, lang, setLang }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
