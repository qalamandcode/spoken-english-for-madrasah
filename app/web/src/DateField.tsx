import React, { useEffect, useRef, useState } from "react";
import "./DateField.css";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const FIRST_YEAR = 1940;
const pad = (n: number) => String(n).padStart(2, "0");
const daysIn = (y: number, m: number) => new Date(y, m + 1, 0).getDate();

/** Keeps typed text in day/month/year shape. The slashes appear by themselves. */
function mask(text: string): string {
  const parts = text.replace(/[^\d/.\- ]/g, "").split(/[/.\- ]/);
  const out: string[] = [];
  let carry = "";
  for (let i = 0; i < 3; i++) {
    const all = carry + (parts[i] || "");
    const max = i < 2 ? 2 : 4;
    if (all || i < parts.length) out.push(all.slice(0, max));
    carry = all.slice(max);
  }
  return out.join("/");
}

/** "5/3/2008" gives "2008-03-05". Anything that is not a real past date gives "". */
function toIso(text: string): string {
  const x = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text);
  if (!x) return "";
  const d = +x[1], m = +x[2], y = +x[3];
  if (y < FIRST_YEAR || m < 1 || m > 12 || d < 1 || d > daysIn(y, m - 1)) return "";
  if (new Date(y, m - 1, d) > new Date()) return "";
  return `${y}-${pad(m)}-${pad(d)}`;
}

/** A date that can be typed as DD/MM/YYYY or picked from a small calendar. `onChange` gets YYYY-MM-DD or "". */
export function DateField(props: { label: string; onChange: (iso: string) => void; value?: string; required?: boolean; compact?: boolean; autoFocus?: boolean }) {
  const { label, onChange, value, required, compact, autoFocus } = props;
  // `value` is only the starting date (YYYY-MM-DD); after that the box keeps what is typed.
  const [text, setText] = useState(() => (value ? value.split("-").reverse().join("/") : ""));
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const thisYear = new Date().getFullYear();
  const [view, setView] = useState({ y: thisYear - 18, m: 0 });
  const box = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const iso = toIso(text);
  const bad = !iso && /\/.*\/\d{4}$/.test(text); // a full date is typed, but it is not a real one

  useEffect(() => {
    input.current?.setCustomValidity(required && !iso ? "Type the date as day, month, year." : "");
  }, [required, iso]);

  const type = (v: string) => {
    const t = mask(v);
    setText(t);
    onChange(toIso(t));
  };
  const show = () => {
    if (open) return setOpen(false);
    if (iso) setView({ y: +iso.slice(0, 4), m: +iso.slice(5, 7) - 1 });
    const r = box.current!.getBoundingClientRect();
    setUp(window.innerHeight - r.bottom < 380 && r.top > window.innerHeight - r.bottom);
    setOpen(true);
  };
  const choose = (day: number) => {
    type(`${pad(day)}/${pad(view.m + 1)}/${view.y}`);
    setOpen(false);
    toggle.current?.focus();
  };
  const move = (step: number) => {
    const d = new Date(view.y, view.m + step, 1);
    if (d.getFullYear() >= FIRST_YEAR && d <= new Date()) setView({ y: d.getFullYear(), m: d.getMonth() });
  };
  useEffect(() => {
    if (!open) return;
    const out = (e: Event) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", out);
    document.addEventListener("focusin", out);
    return () => {
      document.removeEventListener("mousedown", out);
      document.removeEventListener("focusin", out);
    };
  }, [open]);
  const keys = (e: React.KeyboardEvent) => {
    if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation(); // Escape closes only the calendar, not the window around it
      setOpen(false);
      toggle.current?.focus();
      return;
    }
    const step = ({ ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 } as Record<string, number>)[e.key];
    const at = (e.target as HTMLElement).dataset.day;
    if (!step || !at) return;
    e.preventDefault();
    box.current?.querySelector<HTMLButtonElement>(`[data-day="${+at + step}"]`)?.focus();
  };

  const blank = new Date(view.y, view.m, 1).getDay();
  return (
    <div className={"datefield" + (compact ? " compact" : "")} ref={box} onKeyDown={keys}>
      <div className="date-row">
        <input
          ref={input}
          required={required}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          aria-label={label + " (day, month, year)"}
          placeholder="DD/MM/YYYY"
          autoFocus={autoFocus}
          value={text}
          onChange={(e) => type(e.target.value)}
        />
        <button type="button" ref={toggle} className="date-open" aria-label="Open the calendar" aria-expanded={open} onClick={show}>
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <rect x="3" y="5" width="18" height="16" rx="2" />
            <path d="M3 10h18M8 3v4M16 3v4" />
          </svg>
        </button>
      </div>
      <p className={"date-note" + (bad ? " bad" : "")} aria-live="polite">
        {iso
          ? `${+iso.slice(8)} ${MONTHS[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`
          : bad
            ? "This date is not correct. Type day, month, year."
            : "Type the date, or press the calendar button."}
      </p>
      {open && (
        <div className={"calendar" + (up ? " up" : "")} role="dialog" aria-label="Choose a date">
          <div className="cal-head">
            <button type="button" aria-label="Month before" onClick={() => move(-1)}>
              ‹
            </button>
            <select aria-label="Month" value={view.m} onChange={(e) => setView({ ...view, m: +e.target.value })}>
              {MONTHS.map((n, i) => (
                <option key={n} value={i}>
                  {n}
                </option>
              ))}
            </select>
            <select aria-label="Year" autoFocus value={view.y} onChange={(e) => setView({ ...view, y: +e.target.value })}>
              {Array.from({ length: thisYear - FIRST_YEAR + 1 }, (_, i) => thisYear - i).map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
            <button type="button" aria-label="Month after" onClick={() => move(1)}>
              ›
            </button>
          </div>
          <div className="cal-grid">
            {["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"].map((n) => (
              <span key={n}>{n}</span>
            ))}
            {Array.from({ length: blank }, (_, i) => (
              <span key={"b" + i} />
            ))}
            {Array.from({ length: daysIn(view.y, view.m) }, (_, i) => {
              const value = `${view.y}-${pad(view.m + 1)}-${pad(i + 1)}`;
              return (
                <button
                  type="button"
                  key={value}
                  data-day={i + 1}
                  className={value === iso ? "on" : ""}
                  aria-pressed={value === iso}
                  disabled={new Date(view.y, view.m, i + 1) > new Date()}
                  onClick={() => choose(i + 1)}
                >
                  {i + 1}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
