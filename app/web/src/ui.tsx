import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Icon } from "./icons";

export function Button(
  p: React.ButtonHTMLAttributes<HTMLButtonElement> & { icon?: string; kind?: string; size?: "big" | "small" },
) {
  const { icon, kind, size, className, children, ...rest } = p;
  return (
    <button {...rest} className={["btn", kind, size, className].filter(Boolean).join(" ")}>
      {icon && <Icon name={icon} size={size === "big" ? 24 : 20} />}
      {children}
    </button>
  );
}

export function Field(p: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="field">
      <span>{p.label}</span>
      {p.children}
      {p.hint && <span className="hint">{p.hint}</span>}
    </label>
  );
}

export function Banner(p: { kind?: "info" | "warn" | "error" | "ok"; children: React.ReactNode; icon?: string }) {
  const kind = p.kind || "info";
  const icon = p.icon || { info: "help", warn: "flag", error: "x", ok: "check" }[kind];
  return (
    <div className={`banner ${kind}`} role={kind === "error" ? "alert" : undefined}>
      <Icon name={icon} />
      <div>{p.children}</div>
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="row" role="status">
      <span className="spinner" />
      {label && <span className="muted">{label}</span>}
    </span>
  );
}

export function Modal(p: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && p.onClose();
    document.addEventListener("keydown", k);
    ref.current?.querySelector<HTMLElement>("input, textarea, select, button")?.focus();
    return () => document.removeEventListener("keydown", k);
  }, []);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && p.onClose()}>
      <div className={"modal" + (p.wide ? " wide" : "")} role="dialog" aria-modal="true" aria-label={p.title} ref={ref}>
        <div className="row" style={{ marginBottom: 12 }}>
          <h2 className="grow" style={{ margin: 0 }}>
            {p.title}
          </h2>
          <Button kind="ghost" icon="x" onClick={p.onClose} aria-label="Close" />
        </div>
        {p.children}
      </div>
    </div>
  );
}

export function Confirm(p: {
  title: string;
  message: React.ReactNode;
  yes: string;
  danger?: boolean;
  onYes: () => void;
  onNo: () => void;
}) {
  return (
    <Modal title={p.title} onClose={p.onNo}>
      <div style={{ marginBottom: 18 }}>{p.message}</div>
      <div className="row end">
        <Button onClick={p.onNo}>Cancel</Button>
        <Button kind={p.danger ? "danger solid" : "primary"} onClick={p.onYes}>
          {p.yes}
        </Button>
      </div>
    </Modal>
  );
}

export function Tabs<T extends string>(p: { value: T; onChange: (v: T) => void; items: [T, string, string?][] }) {
  return (
    <div className="tabs" role="tablist">
      {p.items.map(([v, label, icon]) => (
        <button key={v} role="tab" aria-selected={p.value === v} className={p.value === v ? "on" : ""} onClick={() => p.onChange(v)}>
          {icon && <Icon name={icon} size={18} />}
          {label}
        </button>
      ))}
    </div>
  );
}

export function Stat({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="stat">
      <div className="v">{v}</div>
      <div className="k">{k}</div>
    </div>
  );
}

// ---------- toast ----------
const ToastCtx = createContext<(msg: string) => void>(() => {});
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [msg, setMsg] = useState<string | null>(null);
  const t = useRef<number>();
  const show = useCallback((m: string) => {
    setMsg(m);
    window.clearTimeout(t.current);
    t.current = window.setTimeout(() => setMsg(null), 3200);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {msg && (
        <div className="toast" role="status">
          {msg}
        </div>
      )}
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// ---------- data loading ----------
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(() => {
    setLoading(true);
    return fn()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e.message || String(e)))
      .finally(() => setLoading(false));
  }, deps);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export function Loading<T>(p: { s: { data: T | null; error: string | null; loading: boolean }; children: (d: T) => React.ReactNode }) {
  if (p.s.error) return <Banner kind="error">{p.s.error}</Banner>;
  if (p.s.data === null) return <Spinner label="Loading…" />;
  return <>{p.children(p.s.data)}</>;
}

/** Runs an async action, shows its error, and blocks double clicks. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <T,>(f: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await f();
    } catch (e: any) {
      setError(e?.message || String(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, setError, run };
}

/** Text in Arabic or Urdu, with the right font and direction. */
export function RTL({ lang, children }: { lang: "ar" | "ur"; children: React.ReactNode }) {
  return (
    <span lang={lang} dir="rtl">
      {children}
    </span>
  );
}
