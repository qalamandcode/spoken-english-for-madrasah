import { useState } from "react";
import { api, mins, when } from "../api";
import { go } from "../App";
import { Banner, Button, Field, Loading, Tabs, useAction, useLoad } from "../ui";

type Tab = "students" | "low" | "ranking" | "lessons" | "trends";

export function Reports({ tab }: { tab?: string }) {
  const [t, setT] = useState<Tab>((["students", "low", "ranking", "lessons", "trends"].includes(tab || "") ? tab : "students") as Tab);
  const [frm, setFrm] = useState("");
  const [to, setTo] = useState("");
  const [gran, setGran] = useState("day");
  const a = useAction();
  const url = { students: "/api/staff/reports/students", low: "/api/staff/reports/low-practice", ranking: "/api/staff/reports/ranking", lessons: "/api/staff/reports/lessons", trends: "/api/staff/reports/trends" }[t];
  const params = t === "low" ? {} : t === "trends" ? { granularity: gran, frm, to } : { frm, to };
  const s = useLoad(() => api.get(url, params), [t, frm, to, gran]);
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Reports</h1>
        <Button icon="download" disabled={a.busy} onClick={() => a.run(() => api.download(url, { ...params, format: "xlsx" }))}>
          Export to Excel
        </Button>
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <Tabs
        value={t}
        onChange={setT}
        items={[
          ["students", "All students", "users"],
          ["low", "Low practice", "flag"],
          ["ranking", "Activity ranking", "star"],
          ["lessons", "Per lesson", "book"],
          ["trends", "Trends", "chart"],
        ]}
      />
      {t !== "low" && (
        <div className="row" style={{ marginBottom: 12 }}>
          <Field label="From">
            <input type="date" value={frm} onChange={(e) => setFrm(e.target.value)} />
          </Field>
          <Field label="To">
            <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </Field>
          {t === "trends" && (
            <Field label="Group by">
              <select value={gran} onChange={(e) => setGran(e.target.value)}>
                <option value="day">Day</option>
                <option value="week">Week</option>
                <option value="month">Month</option>
              </select>
            </Field>
          )}
          {(frm || to) && (
            <Button kind="ghost" onClick={() => { setFrm(""); setTo(""); }} style={{ alignSelf: "flex-end" }}>
              All dates
            </Button>
          )}
        </div>
      )}
      <Loading s={s}>
        {(d: any) => {
          if (t === "lessons") return <LessonsTable rows={d} />;
          if (t === "trends") return <TrendsTable rows={d} />;
          const rows = t === "low" ? d.students : d;
          return (
            <>
              {t === "low" && <p className="muted">Students with less than {d.threshold_minutes} minutes of active practice in the last 7 days.</p>}
              {t === "ranking" && <p className="muted">Ordered by active practice time (listening plus recording). This is not a ranking of speaking ability.</p>}
              <StudentsTable rows={rows} rank={t === "ranking"} />
            </>
          );
        }}
      </Loading>
    </>
  );
}

function StudentsTable({ rows, rank }: { rows: any[]; rank?: boolean }) {
  if (!rows.length) return <div className="empty">No students to show.</div>;
  return (
    <div className="table-wrap">
      <table className="t">
        <thead>
          <tr>
            {rank && <th className="num">#</th>}
            <th>Student</th>
            <th className="num">Lessons</th>
            <th className="num">Active practice</th>
            <th className="num">Session time</th>
            <th className="num">Listens</th>
            <th className="num">Recordings</th>
            <th className="num">Cancelled / failed</th>
            <th className="num">Last 7 days</th>
            <th>Video</th>
            <th>Last active</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.student_id} className="click" onClick={() => go(`students/${r.student_id}`)}>
              {rank && <td className="num">{r.rank}</td>}
              <td>
                {r.full_name} <span className="small muted">{r.code}</span> {r.low_practice && <span className="tag amber">low</span>}
              </td>
              <td className="num">{r.lessons_practised}</td>
              <td className="num">{mins(r.active_ms)}</td>
              <td className="num">{mins(r.session_ms)}</td>
              <td className="num">{r.listen_count}</td>
              <td className="num">{r.rec_count}</td>
              <td className="num">
                {r.rec_cancelled} / {r.rec_failed}
              </td>
              <td className="num">{mins(r.active_ms_7d)}</td>
              <td>{r.video_review}</td>
              <td className="small">{when(r.last_active)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LessonsTable({ rows }: { rows: any[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const det = useLoad(() => (open ? api.get(`/api/staff/reports/lesson/${open}`) : Promise.resolve(null)), [open]);
  const a = useAction();
  return (
    <div className="stack">
      <div className="table-wrap">
        <table className="t">
          <thead>
            <tr>
              <th>Lesson</th>
              <th>Category</th>
              <th>Status</th>
              <th className="num">Students</th>
              <th className="num">Listens</th>
              <th className="num">Recordings</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.lesson_id} className="click" onClick={() => setOpen(r.lesson_id)}>
                <td>{r.title}</td>
                <td>{r.category}</td>
                <td>{r.status}</td>
                <td className="num">{r.students}</td>
                <td className="num">{r.listens}</td>
                <td className="num">{r.recordings}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open && det.data && (
        <div className="panel">
          <div className="row">
            <h2 className="grow">{det.data.title}</h2>
            <Button size="small" icon="download" onClick={() => a.run(() => api.download(`/api/staff/reports/lesson/${open}`, { format: "xlsx" }))}>
              Export this lesson
            </Button>
          </div>
          <div className="grid2">
            <div>
              <h3>Students</h3>
              <table className="t">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th className="num">Visits</th>
                    <th className="num">Time</th>
                    <th className="num">Recordings</th>
                  </tr>
                </thead>
                <tbody>
                  {det.data.students.map((s: any) => (
                    <tr key={s.student_id}>
                      <td>{s.full_name}</td>
                      <td className="num">{s.sessions}</td>
                      <td className="num">{mins(s.session_ms)}</td>
                      <td className="num">{s.recordings}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <h3>Sentences</h3>
              <table className="t">
                <thead>
                  <tr>
                    <th>v / No.</th>
                    <th>Sentence</th>
                    <th className="num">Listens</th>
                    <th className="num">Recordings</th>
                  </tr>
                </thead>
                <tbody>
                  {det.data.sentences.map((s: any, i: number) => (
                    <tr key={i}>
                      <td>
                        {s.version_no} / {s.ord}
                      </td>
                      <td className="small">{s.text}</td>
                      <td className="num">{s.listens}</td>
                      <td className="num">{s.recordings}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function TrendsTable({ rows }: { rows: any[] }) {
  if (!rows.length) return <div className="empty">No activity in this period.</div>;
  const max = Math.max(1, ...rows.map((r) => r.active_ms));
  return (
    <div className="table-wrap">
      <table className="t">
        <thead>
          <tr>
            <th>Period</th>
            <th className="num">Students</th>
            <th className="num">Listens</th>
            <th className="num">Recordings</th>
            <th className="num">Active practice</th>
            <th style={{ width: "30%" }}></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.period}>
              <td>{r.period}</td>
              <td className="num">{r.active_students}</td>
              <td className="num">{r.listens}</td>
              <td className="num">{r.recordings}</td>
              <td className="num">{mins(r.active_ms)}</td>
              <td>
                <div style={{ height: 12, width: `${(r.active_ms / max) * 100}%`, background: "var(--green)", borderRadius: 4, minWidth: 2 }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
