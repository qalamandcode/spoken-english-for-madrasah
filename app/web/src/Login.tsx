import React, { useEffect, useState } from "react";
import { api } from "./api";
import { Help } from "./App";
import { Icon } from "./icons";
import { Banner, Button, Field, useAction } from "./ui";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="login">
      <div className="left">
        <div className="row">
          <span className="brand-mark" style={{ width: 44, height: 44 }}>
            <Icon name="mic" size={26} />
          </span>
          <strong style={{ fontSize: 20 }}>Spoken English for Madrasah</strong>
        </div>
        <div>
          <h1>Listen. Repeat. Speak with confidence.</h1>
          <p style={{ color: "#cfe0d6", maxWidth: 420 }}>Spoken English practice for the madrasah. Everything stays on the lab's own computer.</p>
        </div>
        <div lang="ar" dir="rtl" className="ar" style={{ textAlign: "left" }}>
          رَبِّ زِدْنِي عِلْمًا
        </div>
      </div>
      <div className="right">
        <div className="card">{children}</div>
      </div>
    </div>
  );
}

export function Login({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<"student" | "staff">("student");
  return (
    <Shell>
      <div className="tabs">
        <button className={mode === "student" ? "on" : ""} onClick={() => setMode("student")}>
          <Icon name="user" size={18} /> I am a student
        </button>
        <button className={mode === "staff" ? "on" : ""} onClick={() => setMode("staff")}>
          <Icon name="key" size={18} /> Teacher
        </button>
      </div>
      {mode === "student" ? <StudentLogin onDone={onDone} /> : <StaffLogin onDone={onDone} />}
    </Shell>
  );
}

type Hit = { id: number; full_name: string; student_id: string; father_name: string | null };

function StudentLogin({ onDone }: { onDone: () => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [pick, setPick] = useState<Hit | null>(null);
  const [d, setD] = useState("");
  const [m, setM] = useState("");
  const [y, setY] = useState("");
  const a = useAction();
  useEffect(() => {
    if (q.trim().length < 2) return setHits([]);
    const t = setTimeout(() => api.get<Hit[]>("/api/login/students", { q }).then(setHits).catch(() => setHits([])), 200);
    return () => clearTimeout(t);
  }, [q]);
  const year = new Date().getFullYear();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!pick || !d || !m || !y) return;
    const dob = `${y}-${m.padStart(2, "0")}-${d.padStart(2, "0")}`;
    a.run(() => api.post("/api/login/student", { id: pick.id, dob })).then((r) => r && onDone());
  };
  if (!pick)
    return (
      <div className="stack">
        <h2>Find your name</h2>
        <Help k="login" />
        <Field label="Type the first letters of your name">
          <input type="search" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Moh" style={{ fontSize: 20, minHeight: 54 }} />
        </Field>
        <div className="pick" role="listbox" aria-label="Students">
          {hits.map((h) => (
            <button key={h.id} role="option" aria-selected={false} onClick={() => setPick(h)}>
              <strong>{h.full_name}</strong>
              <div className="small muted">
                {h.student_id}
                {h.father_name ? `, son of ${h.father_name}` : ""}
              </div>
            </button>
          ))}
          {q.trim().length >= 2 && !hits.length && <p className="muted">No student found. Check the spelling, or ask your teacher.</p>}
        </div>
      </div>
    );
  return (
    <form className="stack" onSubmit={submit}>
      <Banner kind="ok" icon="user">
        You are <strong>{pick.full_name}</strong>, {pick.student_id}
        {pick.father_name ? `, son of ${pick.father_name}` : ""}.
      </Banner>
      <h2>Your date of birth</h2>
      <div className="dob">
        <select aria-label="Day" value={d} onChange={(e) => setD(e.target.value)} required>
          <option value="">Day</option>
          {Array.from({ length: 31 }, (_, i) => (
            <option key={i} value={String(i + 1)}>
              {i + 1}
            </option>
          ))}
        </select>
        <select aria-label="Month" value={m} onChange={(e) => setM(e.target.value)} required>
          <option value="">Month</option>
          {MONTHS.map((n, i) => (
            <option key={n} value={String(i + 1)}>
              {n}
            </option>
          ))}
        </select>
        <select aria-label="Year" value={y} onChange={(e) => setY(e.target.value)} required>
          <option value="">Year</option>
          {Array.from({ length: 31 }, (_, i) => year - 10 - i).map((v) => (
            <option key={v} value={String(v)}>
              {v}
            </option>
          ))}
        </select>
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <div className="row">
        <Button type="button" icon="arrowleft" onClick={() => setPick(null)}>
          Not me
        </Button>
        <Button type="submit" kind="primary" size="big" className="grow" disabled={a.busy || !d || !m || !y}>
          Start
        </Button>
      </div>
    </form>
  );
}

function StaffLogin({ onDone }: { onDone: () => void }) {
  const [staff, setStaff] = useState<{ id: number; display_name: string; role: string }[]>([]);
  const [pick, setPick] = useState<number | null>(null);
  const [pin, setPin] = useState("");
  const a = useAction();
  useEffect(() => {
    api.get("/api/login/staff").then(setStaff).catch(() => {});
  }, []);
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (pick == null) return;
    a.run(() => api.post("/api/login/staff", { id: pick, pin })).then((r) => (r ? onDone() : setPin("")));
  };
  return (
    <form className="stack" onSubmit={submit}>
      <h2>Choose your name</h2>
      <div className="pick">
        {staff.map((s) => (
          <button type="button" key={s.id} className={pick === s.id ? "on" : ""} onClick={() => setPick(s.id)}>
            <strong>{s.display_name}</strong> <span className="tag grey">{s.role}</span>
          </button>
        ))}
      </div>
      {pick != null && (
        <Field label="PIN">
          <input type="password" inputMode="numeric" autoFocus className="pin" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
        </Field>
      )}
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <Button type="submit" kind="primary" size="big" disabled={a.busy || pick == null || pin.length < 4}>
        Log in
      </Button>
    </form>
  );
}

export function FirstRun({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const a = useAction();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (pin !== pin2) return a.setError("The two PINs are different.");
    a.run(() => api.post("/api/setup/admin", { display_name: name, pin })).then((r) => r && onDone());
  };
  return (
    <Shell>
      <form className="stack" onSubmit={submit}>
        <h2>Set up the admin account</h2>
        <p className="muted">This is the first time the app has started. Create the admin account. The admin adds teachers and changes settings.</p>
        <Field label="Your name">
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
        </Field>
        <Field label="Admin PIN" hint="Exactly 6 digits. Keep it secret.">
          <input type="password" inputMode="numeric" className="pin" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
        </Field>
        <Field label="Type the PIN again">
          <input type="password" inputMode="numeric" className="pin" maxLength={6} value={pin2} onChange={(e) => setPin2(e.target.value.replace(/\D/g, ""))} />
        </Field>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <Button type="submit" kind="primary" size="big" disabled={a.busy || !name || pin.length !== 6}>
          Create admin account
        </Button>
      </form>
    </Shell>
  );
}
