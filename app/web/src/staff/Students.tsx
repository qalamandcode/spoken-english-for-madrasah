import React, { useState } from "react";
import { api, mins, when } from "../api";
import { go } from "../App";
import { DateField } from "../DateField";
import { Banner, Button, Field, Loading, Modal, Stat, useAction, useLoad, useToast } from "../ui";

const LANGS: [string, string][] = [["en", "English"], ["ur", "Urdu"], ["ta", "Tamil"], ["te", "Telugu"], ["kn", "Kannada"], ["bn", "Bengali"], ["hi", "Hindi"]];

type Student = { id: number; student_id: string; full_name: string; dob: string; father_name: string | null; madrasa: string; help_language: string; email: string | null; phone: string | null; active: number };

export function Students() {
  const [q, setQ] = useState("");
  const [inactive, setInactive] = useState(false);
  const s = useLoad(() => api.get<Student[]>("/api/staff/students", { q, include_inactive: inactive }), [q, inactive]);
  const [edit, setEdit] = useState<Student | "new" | null>(null);
  const [imp, setImp] = useState(false);
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Students</h1>
        <Button icon="upload" onClick={() => setImp(true)}>
          Import CSV
        </Button>
        <Button kind="primary" icon="plus" onClick={() => setEdit("new")}>
          Add a student
        </Button>
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <input type="search" placeholder="Find by name, father's name or Student ID" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 420 }} />
        <label className="checkbox">
          <input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> Show deactivated
        </label>
      </div>
      <Loading s={s}>
        {(rows) =>
          rows.length ? (
            <div className="table-wrap">
              <table className="t">
                <thead>
                  <tr>
                    <th>Student ID</th>
                    <th>Name</th>
                    <th>Father's name</th>
                    <th>Date of birth</th>
                    <th>Madrasa</th>
                    <th>Help</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="click" onClick={() => go(`students/${r.id}`)}>
                      <td>{r.student_id}</td>
                      <td>
                        {r.full_name} {!r.active && <span className="tag grey">deactivated</span>}
                      </td>
                      <td>{r.father_name || "—"}</td>
                      <td>{r.dob.split("-").reverse().join("-")}</td>
                      <td>{r.madrasa}</td>
                      <td>{r.help_language}</td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <Button size="small" icon="edit" onClick={() => setEdit(r)}>
                          Edit
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty">{q ? "No student matches." : "No students yet. Add one, or import a CSV file."}</div>
          )
        }
      </Loading>
      {edit && <StudentForm s={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); s.reload(); }} />}
      {imp && <ImportCsv onClose={() => { setImp(false); s.reload(); }} />}
    </>
  );
}

function StudentForm({ s, onClose, onSaved }: { s: Student | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({
    full_name: s?.full_name || "",
    dob: s?.dob || "",
    father_name: s?.father_name || "",
    madrasa: s?.madrasa || "",
    student_id: s?.student_id || "",
    help_language: s?.help_language || "en",
    email: s?.email || "",
    phone: s?.phone || "",
    active: s ? !!s.active : true,
  });
  const a = useAction();
  const toast = useToast();
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    a.run(async () => {
      if (s) await api.put(`/api/staff/students/${s.id}`, f);
      else await api.post("/api/staff/students", f);
      toast(s ? "Student saved" : "Student added");
      onSaved();
    });
  };
  return (
    <Modal title={s ? `Edit ${s.full_name}` : "Add a student"} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <Field label="Full name" hint="As the student will find it at login.">
          <input type="text" value={f.full_name} onChange={set("full_name")} required />
        </Field>
        <div className="grid2">
          <div className="date-cell">
            <span>Date of birth</span>
            <DateField label="Date of birth" value={f.dob} onChange={(dob) => setF((old) => ({ ...old, dob }))} required compact />
          </div>
          <Field label="Father's name" hint="Needed only if two students share a name and birthday.">
            <input type="text" value={f.father_name} onChange={set("father_name")} />
          </Field>
          <Field label="Madrasa">
            <input type="text" value={f.madrasa} onChange={set("madrasa")} required />
          </Field>
          <Field label="Student ID" hint={s ? "Can never change." : "Leave blank and the app makes one."}>
            <input type="text" value={f.student_id} onChange={set("student_id")} disabled={!!s} />
          </Field>
          <Field label="Help language">
            <select value={f.help_language} onChange={set("help_language")}>
              {LANGS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Phone">
            <input type="text" value={f.phone} onChange={set("phone")} />
          </Field>
        </div>
        <Field label="Email">
          <input type="text" value={f.email} onChange={set("email")} />
        </Field>
        {s && (
          <label className="checkbox">
            <input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Active (can log in)
          </label>
        )}
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div className="row end">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button kind="primary" type="submit" disabled={a.busy}>
            {s ? "Save" : "Add student"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function ImportCsv({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<any>(null);
  const [skip, setSkip] = useState<number[]>([]);
  const [done, setDone] = useState<any>(null);
  const a = useAction();
  const check = (fl: File) => {
    setFile(fl);
    setReport(null);
    const fd = new FormData();
    fd.append("file", fl);
    a.run(async () => {
      const r = await api.post("/api/staff/students/import/check", fd);
      setReport(r);
      setSkip([]);
    });
  };
  const commit = () => {
    const fd = new FormData();
    fd.append("file", file!);
    a.run(async () => setDone(await api.post("/api/staff/students/import/commit", fd, { skip_rows: skip.join(",") })));
  };
  return (
    <Modal title="Import students from CSV" onClose={onClose} wide>
      {done ? (
        <div className="stack">
          <Banner kind="ok">
            {done.imported} students imported{done.skipped ? `, ${done.skipped} skipped` : ""}.
          </Banner>
          <div className="row end">
            <Button kind="primary" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      ) : (
        <div className="stack">
          <p className="muted">
            Columns: name, dob, father_name, madrasa, student_id, help_language, email, phone. Save from Excel as <strong>CSV UTF-8</strong>. The whole file is checked before anything is saved.
          </p>
          <input type="file" accept=".csv,text/csv" onChange={(e) => e.target.files?.[0] && check(e.target.files[0])} />
          {a.error && <Banner kind="error">{a.error}</Banner>}
          {report && (
            <>
              {report.errors.length ? (
                <Banner kind="error">
                  {report.errors.length} row(s) have errors. Fix them in the file and choose it again. Nothing was imported.
                  <ul>
                    {report.errors.slice(0, 30).map((e: any) => (
                      <li key={e.row}>
                        Row {e.row}: {e.error}
                      </li>
                    ))}
                  </ul>
                </Banner>
              ) : (
                <Banner kind="ok">All {report.ok} rows are valid.</Banner>
              )}
              {!report.errors.length && report.lookalikes.length > 0 && (
                <div className="panel">
                  <h3>These may be the same person. Tick to skip.</h3>
                  {report.lookalikes.map((l: any) => (
                    <label key={l.row} className="checkbox" style={{ display: "flex" }}>
                      <input type="checkbox" checked={skip.includes(l.row)} onChange={() => setSkip((x) => (x.includes(l.row) ? x.filter((y) => y !== l.row) : [...x, l.row]))} />
                      Row {l.row}: <strong>{l.name}</strong> ({l.dob}) looks like {l.similar_to.join(", ")}
                    </label>
                  ))}
                </div>
              )}
              <div className="row end">
                <Button onClick={onClose}>Cancel</Button>
                <Button kind="primary" icon="upload" disabled={!!report.errors.length || a.busy} onClick={commit}>
                  Import {report.ok - skip.length} students
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}

export function StudentDetail({ id }: { id: number }) {
  const s = useLoad(() => api.get(`/api/staff/reports/student/${id}`), [id]);
  const a = useAction();
  return (
    <Loading s={s}>
      {(r) => (
        <>
          <div className="page-head">
            <div className="grow">
              <a href="#/students" className="small">Students</a>
              <h1>{r.student.full_name}</h1>
              <div className="muted">
                {r.student.student_id}, {r.student.madrasa}
                {r.student.father_name ? `, son of ${r.student.father_name}` : ""}
              </div>
            </div>
            <Button icon="headphones" onClick={() => go(`review/student-${id}`)}>
              Recordings
            </Button>
            <Button icon="download" disabled={a.busy} onClick={() => a.run(() => api.download(`/api/staff/reports/student/${id}`, { format: "xlsx" }))}>
              Export to Excel
            </Button>
          </div>
          {a.error && <Banner kind="error">{a.error}</Banner>}
          {r.totals.low_practice && <Banner kind="warn" icon="flag">Low practice: {mins(r.totals.active_ms_7d)} in the last 7 days.</Banner>}
          <div className="stats">
            <Stat k="Lessons practised" v={r.totals.lessons_practised} />
            <Stat k="Active practice" v={mins(r.totals.active_ms)} />
            <Stat k="Time in lessons" v={mins(r.totals.session_ms)} />
            <Stat k="Listens (completed)" v={`${r.totals.listen_count} (${r.totals.listen_completed})`} />
            <Stat k="Recordings" v={r.totals.rec_count} />
            <Stat k="Cancelled / failed" v={`${r.totals.rec_cancelled} / ${r.totals.rec_failed}`} />
            <Stat k="Video review" v={r.totals.video_review} />
            <Stat k="Last active" v={when(r.totals.last_active)} />
          </div>
          <div className="panel">
            <h2>Lessons</h2>
            <table className="t">
              <thead>
                <tr>
                  <th>Lesson</th>
                  <th>Last opened</th>
                  <th className="num">Visits</th>
                  <th className="num">Time</th>
                  <th className="num">Listens</th>
                  <th className="num">Recordings</th>
                  <th className="num">Sentences</th>
                  <th>Parts finished</th>
                </tr>
              </thead>
              <tbody>
                {r.lessons.map((l: any) => (
                  <tr key={l.lesson_id}>
                    <td>{l.title}</td>
                    <td className="small">{when(l.last_opened)}</td>
                    <td className="num">{l.sessions}</td>
                    <td className="num">{mins(l.session_ms)}</td>
                    <td className="num">{l.listens}</td>
                    <td className="num">{l.recordings}</td>
                    <td className="num">
                      {l.sentences_recorded}/{l.sentences_total}
                    </td>
                    <td className="small">{l.parts_completed || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Loading>
  );
}
