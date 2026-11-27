import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setUnauthorizedHandler } from "./api";
import { flushQueue } from "./audio";
import { Icon } from "./icons";
import { Spinner, ToastProvider } from "./ui";
import { Login, FirstRun } from "./Login";
import { StudentApp } from "./student/StudentApp";
import { StaffApp } from "./staff/StaffApp";

// ---------- tiny hash router ----------
export function useRoute(): string[] {
  const get = () => (location.hash.replace(/^#\/?/, "") || "").split("/").filter(Boolean);
  const [r, setR] = useState(get);
  useEffect(() => {
    const f = () => setR(get());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return r;
}
export const go = (path: string) => {
  location.hash = "#/" + path.replace(/^\//, "");
};

// ---------- who is logged in ----------
export type Me =
  | { kind: "student"; id: number; student_id: string; full_name: string; help_language: string; voice_pref: string; mic_checked: number; madrasa: string }
  | { kind: "staff"; id: number; display_name: string; role: "admin" | "teacher" };

type Ctx = { me: Me | null; refresh: () => Promise<void>; logout: () => Promise<void>; help: Record<string, string>; helpLang: string; translated: string[] };
const MeCtx = createContext<Ctx>({ me: null, refresh: async () => {}, logout: async () => {}, help: {}, helpLang: "en", translated: [] });
export const useMe = () => useContext(MeCtx);

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [help, setHelp] = useState<{ text: Record<string, string>; lang: string; translated: string[] }>({ text: {}, lang: "en", translated: [] });

  const refresh = useCallback(async () => {
    try {
      const m = await api.get<Me>("/api/me");
      setMe(m);
      const lang = m.kind === "student" ? m.help_language : "en";
      api.get("/api/help", { lang }).then((h) => setHelp({ text: h.text, lang, translated: h.translated || [] }));
    } catch {
      setMe(null);
      const s = await api.get("/api/setup/status").catch(() => ({ needs_setup: false }));
      setNeedsSetup(!!s.needs_setup);
      api.get("/api/help", { lang: "en" }).then((h) => setHelp({ text: h.text, lang: "en", translated: [] })).catch(() => {});
    }
  }, []);

  useEffect(() => {
    // A refused request only logs out if the session itself has ended.
    let checking = false;
    setUnauthorizedHandler(() => {
      if (checking) return;
      checking = true;
      fetch("/api/me", { credentials: "same-origin" })
        .then((r) => {
          if (r.status === 401) setMe((m) => (m ? null : m));
        })
        .catch(() => {})
        .finally(() => (checking = false));
    });
    refresh();
    flushQueue();
  }, []);

  const logout = useCallback(async () => {
    await flushQueue();
    await api.post("/api/logout").catch(() => {});
    setMe(null);
    go("");
  }, []);

  if (me === undefined)
    return (
      <div style={{ padding: 40 }}>
        <Spinner label="Opening Spoken English for Madrasah…" />
      </div>
    );
  return (
    <ToastProvider>
      <MeCtx.Provider value={{ me, refresh, logout, help: help.text, helpLang: help.lang, translated: help.translated }}>
        {me === null ? needsSetup ? <FirstRun onDone={refresh} /> : <Login onDone={refresh} /> : me.kind === "student" ? <StudentApp /> : <StaffApp />}
      </MeCtx.Provider>
    </ToastProvider>
  );
}

// ---------- shared frame ----------
export type NavItem = { path: string; label: string; icon: string; badge?: number; group?: string };

export function Frame(p: { nav: NavItem[]; route: string[]; children: React.ReactNode; who: string }) {
  const { logout } = useMe();
  const top = p.route[0] || "";
  let lastGroup: string | undefined;
  return (
    <div className="frame">
      <aside className="side">
        <div className="brand">
          <span className="brand-mark">
            <Icon name="mic" size={20} />
          </span>
          Spoken English for Madrasah
        </div>
        <nav className="nav" aria-label="Main">
          {p.nav.map((n) => {
            const showGroup = n.group && n.group !== lastGroup;
            lastGroup = n.group;
            const on = (n.path.split("/")[0] || "") === top;
            return (
              <React.Fragment key={n.path}>
                {showGroup && <div className="group">{n.group}</div>}
                <a href={"#/" + n.path} className={on ? "on" : ""} aria-current={on ? "page" : undefined}>
                  <Icon name={n.icon} />
                  {n.label}
                  {!!n.badge && <span className="badge">{n.badge}</span>}
                </a>
              </React.Fragment>
            );
          })}
        </nav>
        <div className="side-foot">
          <div className="who">{p.who}</div>
          <div className="nav">
            <button onClick={logout}>
              <Icon name="logout" />
              Log out
            </button>
          </div>
        </div>
      </aside>
      <main className="main">{p.children}</main>
    </div>
  );
}

/** Help text in the student's language (Urdu right-to-left). */
export function Help({ k, className }: { k: string; className?: string }) {
  const { help, helpLang, translated } = useMe();
  const t = help[k];
  if (!t) return null;
  // Only a real translation gets the language's font and direction; English fallback stays English.
  const lang = translated.includes(k) ? helpLang : "en";
  return (
    <p className={"help-text muted " + (className || "")} lang={lang} dir={lang === "ur" ? "rtl" : undefined}>
      {t}
    </p>
  );
}
