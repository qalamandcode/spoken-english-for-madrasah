import { useState } from "react";
import { api, mins, when } from "../api";
import { player } from "../audio";
import { Banner, Button, Confirm, Field, Loading, Modal, Stat, useAction, useLoad, useToast } from "../ui";

// ---------------- teachers ----------------

export function Teachers() {
  const s = useLoad(() => api.get<any[]>("/api/admin/staff"));
  const [add, setAdd] = useState(false);
  const [pinFor, setPinFor] = useState<any>(null);
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Teachers</h1>
        <Button kind="primary" icon="plus" onClick={() => setAdd(true)}>
          Add a teacher
        </Button>
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <Loading s={s}>
        {(rows) => (
          <table className="t">
            <thead>
              <tr>
                <th>Name</th>
                <th>Role</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.display_name}</td>
                  <td>{r.role}</td>
                  <td>{r.active ? (r.locked_until && new Date(r.locked_until) > new Date() ? <span className="tag amber">locked for a few minutes</span> : <span className="tag">active</span>) : <span className="tag grey">deactivated</span>}</td>
                  <td>
                    <div className="row" style={{ justifyContent: "flex-end" }}>
                      <Button size="small" icon="key" onClick={() => setPinFor(r)}>
                        Reset PIN
                      </Button>
                      <Button size="small" onClick={() => a.run(async () => { await api.put(`/api/admin/staff/${r.id}`, { active: !r.active }); toast(r.active ? "Deactivated" : "Activated"); s.reload(); })}>
                        {r.active ? "Deactivate" : "Activate"}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Loading>
      {add && <StaffForm onClose={() => setAdd(false)} onSaved={() => { setAdd(false); s.reload(); }} />}
      {pinFor && <PinForm s={pinFor} onClose={() => setPinFor(null)} />}
    </>
  );
}

function StaffForm({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("teacher");
  const [pin, setPin] = useState("");
  const a = useAction();
  return (
    <Modal title="Add a teacher" onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api.post("/api/admin/staff", { display_name: name, role, pin }); onSaved(); }); }}>
        <Field label="Name">
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} required />
        </Field>
        <Field label="Role">
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="teacher">Teacher</option>
            <option value="admin">Admin</option>
          </select>
        </Field>
        <Field label="PIN" hint={role === "admin" ? "Exactly 6 digits." : "4 to 6 digits."}>
          <input type="password" inputMode="numeric" className="pin" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
        </Field>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div className="row end">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button kind="primary" type="submit" disabled={a.busy}>Add</Button>
        </div>
      </form>
    </Modal>
  );
}

function PinForm({ s, onClose }: { s: any; onClose: () => void }) {
  const [pin, setPin] = useState("");
  const a = useAction();
  const toast = useToast();
  return (
    <Modal title={`New PIN for ${s.display_name}`} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api.put(`/api/admin/staff/${s.id}`, { pin }); toast("PIN changed"); onClose(); }); }}>
        <Field label="New PIN" hint={s.role === "admin" ? "Exactly 6 digits." : "4 to 6 digits."}>
          <input type="password" inputMode="numeric" className="pin" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} autoFocus />
        </Field>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div className="row end">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button kind="primary" type="submit" disabled={a.busy || pin.length < 4}>Save PIN</Button>
        </div>
      </form>
    </Modal>
  );
}

// ---------------- settings ----------------

const SETTINGS: [string, string, string][] = [
  ["max_recording_s", "Recording limit (seconds)", "A recording stops by itself after this long. 180 = 3 minutes."],
  ["idle_timeout_s", "Idle after (seconds)", "With no mouse or keyboard use for this long, time stops counting as active."],
  ["session_timeout_min", "Log students out after (minutes idle)", ""],
  ["disk_low_pct", "Disk 'low' warning at (% full)", "Teachers see an amber warning."],
  ["disk_critical_pct", "Disk 'critical' at (% full)", "New recordings are blocked. Playback still works."],
  ["video_height", "Video size (360, 480 or 720)", "480 is the default. Use 360 for weak PCs."],
  ["low_practice_minutes_per_week", "Low practice below (minutes per 7 days)", ""],
  ["prob_ok", "Speech check: sureness needed for a plain word (0.1–0.99)", "Lower it if correct words are often marked amber. Default 0.60."],
  ["tts_speed", "George's speaking speed (0.6–1.3)", "Applies to audio made from now on."],
  ["asr_workers", "Speech check workers (1–4)", "Takes effect after the server restarts."],
];

export function SettingsPage() {
  const s = useLoad(() => api.get("/api/admin/settings"));
  const [v, setV] = useState<Record<string, string>>({});
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Settings</h1>
      </div>
      <Loading s={s}>
        {(d) => {
          const val = (k: string) => (k in v ? v[k] : d.settings[k]);
          return (
            <div className="panel stack" style={{ maxWidth: 820 }}>
              <div className="grid2">
                {SETTINGS.map(([k, l, h]) => (
                  <Field key={k} label={l} hint={h}>
                    <input type="text" inputMode="decimal" value={val(k)} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
                  </Field>
                ))}
              </div>
              <p className="small muted">
                Data folder: {d.data_root}. Models: {d.models_dir}. Speech checks: {d.speech_ready ? "ready" : "starting or unavailable"}.
              </p>
              {a.error && <Banner kind="error">{a.error}</Banner>}
              <div>
                <Button kind="primary" icon="save" disabled={!Object.keys(v).length || a.busy} onClick={() => a.run(async () => { await api.put("/api/admin/settings", { values: v }); setV({}); toast("Settings saved"); s.reload(); })}>
                  Save settings
                </Button>
              </div>
            </div>
          );
        }}
      </Loading>
    </>
  );
}

// ---------------- help text ----------------

const LANG_NAMES: Record<string, string> = { en: "English", ur: "Urdu", ta: "Tamil", te: "Telugu", kn: "Kannada", bn: "Bengali", hi: "Hindi" };

export function HelpTexts() {
  const s = useLoad(() => api.get("/api/admin/help"));
  const [lang, setLang] = useState("ur");
  const [edits, setEdits] = useState<Record<string, string>>({});
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Help text</h1>
        <Field label="Language">
          <select value={lang} onChange={(e) => { setLang(e.target.value); setEdits({}); }}>
            {Object.entries(LANG_NAMES).map(([k, n]) => (
              <option key={k} value={k}>
                {n}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <p className="muted">Students see help in their chosen language. Where a translation is empty, English is shown.</p>
      <Loading s={s}>
        {(d) => (
          <div className="stack">
            {Object.entries(d.keys as Record<string, Record<string, string>>).map(([k, tr]) => (
              <div className="panel tight" key={k}>
                <div className="small muted">{tr.en}</div>
                {lang !== "en" || true ? (
                  <textarea
                    lang={lang}
                    dir={lang === "ur" ? "rtl" : undefined}
                    value={k in edits ? edits[k] : tr[lang] || ""}
                    onChange={(e) => setEdits({ ...edits, [k]: e.target.value })}
                    style={{ minHeight: 60, marginTop: 6 }}
                  />
                ) : null}
              </div>
            ))}
            {a.error && <Banner kind="error">{a.error}</Banner>}
            <div>
              <Button
                kind="primary"
                icon="save"
                disabled={!Object.keys(edits).length || a.busy}
                onClick={() =>
                  a.run(async () => {
                    for (const [k, t] of Object.entries(edits)) await api.put("/api/admin/help", { key: k, lang, text: t });
                    setEdits({});
                    toast("Help text saved");
                    s.reload();
                  })
                }
              >
                Save {LANG_NAMES[lang]} help text
              </Button>
            </div>
          </div>
        )}
      </Loading>
    </>
  );
}

// ---------------- storage ----------------

export function Storage() {
  const disk = useLoad(() => api.get("/api/staff/disk"));
  const arch = useLoad(() => api.get<any[]>("/api/admin/archived"));
  const [del, setDel] = useState<any>(null);
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Storage and archive</h1>
      </div>
      <Loading s={disk}>
        {(d) => (
          <div className="stats">
            <Stat k="Disk used" v={`${d.used_pct}%`} />
            <Stat k="Free" v={`${d.free_gb} GB`} />
            <Stat k="Status" v={d.level === "normal" ? "Normal" : d.level === "low" ? "Low" : "Critical"} />
          </div>
        )}
      </Loading>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <div className="panel">
        <h2>Recordings students deleted (archive)</h2>
        <p className="muted small">Restore brings a recording back for the student. Delete forever removes the file; its count stays in the reports.</p>
        <Loading s={arch}>
          {(rows) =>
            rows.length ? (
              <table className="t">
                <thead>
                  <tr>
                    <th>Deleted</th>
                    <th>Student</th>
                    <th>Lesson</th>
                    <th>Part</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td className="small">{when(r.archived_at)}</td>
                      <td>
                        {r.full_name} <span className="small muted">{r.code}</span>
                      </td>
                      <td>
                        {r.lesson_title} {r.sentence_ord ? `, sentence ${r.sentence_ord}` : ""}
                      </td>
                      <td>
                        {r.part}, {mins(r.duration_ms)}
                      </td>
                      <td>
                        <div className="row" style={{ justifyContent: "flex-end" }}>
                          <Button size="small" icon="play" onClick={() => (r.kind === "video" ? window.open(`/api/media/recording/${r.id}`) : player.play({ url: `/api/media/recording/${r.id}` }))}>
                            Play
                          </Button>
                          <Button size="small" icon="restore" onClick={() => a.run(async () => { await api.post(`/api/staff/recordings/${r.id}/restore`); toast("Restored"); arch.reload(); })}>
                            Restore
                          </Button>
                          <Button size="small" kind="danger" icon="trash" onClick={() => setDel(r)}>
                            Delete forever
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">The archive is empty.</p>
            )
          }
        </Loading>
      </div>
      {del && (
        <Confirm
          title="Delete this recording forever?"
          message={<p>The file of {del.full_name}'s recording is removed and cannot be brought back. The reports still count it.</p>}
          yes="Delete forever"
          danger
          onNo={() => setDel(null)}
          onYes={() => a.run(async () => { await api.del(`/api/admin/recordings/${del.id}`); setDel(null); toast("Deleted"); arch.reload(); disk.reload(); })}
        />
      )}
    </>
  );
}

// ---------------- voices, terms and aliases ----------------

export function Terms() {
  const t = useLoad(() => api.get<any[]>("/api/admin/terms"));
  const al = useLoad(() => api.get("/api/admin/aliases"));
  const vs = useLoad(() => api.get("/api/admin/voice-status"));
  const set = useLoad(() => api.get("/api/admin/settings"));
  const [edit, setEdit] = useState<any>(null);
  const [na, setNa] = useState({ canonical: "", variant: "" });
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Voices and words</h1>
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <div className="panel stack">
        <h2>Arabic voice (SILMA, George)</h2>
        <Loading s={vs}>
          {(v) => (
            <>
              <p>
                Ready for <strong>{v.arabic_ready}</strong> of {v.published_sentences} published sentences. Waiting: {v.jobs.queued || 0}. Failed: {v.jobs.error || 0}.
              </p>
              {!v.available && <Banner kind="warn">The Arabic voice program is not installed on this server, so its clips cannot be made. Students hear the English voice until it is installed.</Banner>}
              <p className="muted small">Making the Arabic voice is slow (1–2 minutes per sentence) and uses the processor. Turn it on after class hours.</p>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={set.data?.settings?.silma_enabled === "1"}
                  onChange={(e) => a.run(async () => { await api.put("/api/admin/settings", { values: { silma_enabled: e.target.checked ? "1" : "0" } }); set.reload(); vs.reload(); toast(e.target.checked ? "Arabic voice making is on" : "Arabic voice making is paused"); })}
                />
                Make Arabic-voice clips in the background
              </label>
            </>
          )}
        </Loading>
      </div>
      <div className="panel">
        <h2>Arabic and Islamic terms</h2>
        <p className="muted small">
          Arabic: what the Arabic voice says (vowelled Arabic). English voice: the phoneme spelling George uses. After a change, press Remake to remake every published sentence with that term.
        </p>
        <Loading s={t}>
          {(rows) => (
            <table className="t">
              <thead>
                <tr>
                  <th>Term</th>
                  <th>Arabic voice says</th>
                  <th>English voice spelling</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.term}>
                    <td>{r.term}</td>
                    <td lang="ar" dir="rtl">
                      {r.arabic}
                    </td>
                    <td className="small">{r.respell}</td>
                    <td>
                      <div className="row" style={{ justifyContent: "flex-end" }}>
                        <Button size="small" icon="edit" onClick={() => setEdit({ ...r })}>
                          Edit
                        </Button>
                        <Button size="small" icon="refresh" onClick={() => a.run(async () => { const x = await api.post("/api/admin/terms/remake", undefined, { term: r.term }); toast(`${x.sentences} sentences will be remade`); })}>
                          Remake
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Loading>
        <div style={{ marginTop: 10 }}>
          <Button icon="plus" onClick={() => setEdit({ term: "", arabic: "", respell: "" })}>
            Add a term
          </Button>
        </div>
      </div>
      <div className="panel stack">
        <h2>Accepted spellings for the speech check</h2>
        <p className="muted small">When the app hears one of these, it counts as the word. Example: word "quran", heard as "koran".</p>
        <Loading s={al}>
          {(d) => (
            <>
              <table className="t">
                <thead>
                  <tr>
                    <th>Word</th>
                    <th>Also accept</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {d.added.map((r: any) => (
                    <tr key={r.canonical + r.variant}>
                      <td>{r.canonical}</td>
                      <td>{r.variant}</td>
                      <td>
                        <Button size="small" kind="danger" icon="trash" onClick={() => a.run(async () => { await api.del("/api/admin/aliases", r); al.reload(); })}>
                          Remove
                        </Button>
                      </td>
                    </tr>
                  ))}
                  {Object.entries(d.built_in as Record<string, string[]>).map(([k, vs]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td className="small muted">{vs.join(", ")} (built in)</td>
                      <td></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="row">
                <input type="text" placeholder="Word, e.g. masjid" value={na.canonical} onChange={(e) => setNa({ ...na, canonical: e.target.value })} style={{ maxWidth: 220 }} />
                <input type="text" placeholder="Also accept, e.g. masjeed" value={na.variant} onChange={(e) => setNa({ ...na, variant: e.target.value })} style={{ maxWidth: 260 }} />
                <Button icon="plus" disabled={!na.canonical || !na.variant} onClick={() => a.run(async () => { await api.post("/api/admin/aliases", na); setNa({ canonical: "", variant: "" }); al.reload(); })}>
                  Add
                </Button>
              </div>
            </>
          )}
        </Loading>
      </div>
      {edit && (
        <Modal title={edit.term ? `Edit ${edit.term}` : "Add a term"} onClose={() => setEdit(null)}>
          <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api.put("/api/admin/terms", edit); setEdit(null); t.reload(); toast("Saved"); }); }}>
            <Field label="Term as written in English lessons">
              <input type="text" value={edit.term} onChange={(e) => setEdit({ ...edit, term: e.target.value })} required />
            </Field>
            <Field label="Arabic voice says (vowelled Arabic)">
              <input type="text" lang="ar" dir="rtl" value={edit.arabic || ""} onChange={(e) => setEdit({ ...edit, arabic: e.target.value })} />
            </Field>
            <Field label="English voice spelling (phonemes)" hint="Leave empty to let George read the English spelling.">
              <input type="text" value={edit.respell || ""} onChange={(e) => setEdit({ ...edit, respell: e.target.value })} />
            </Field>
            <div className="row end">
              <Button type="button" onClick={() => setEdit(null)}>Cancel</Button>
              <Button kind="primary" type="submit">Save</Button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}

// ---------------- restore and action log ----------------

export function Restore() {
  const log = useLoad(() => api.get<any[]>("/api/admin/actions"));
  const [src, setSrc] = useState("");
  const [ask, setAsk] = useState<any>(null);
  const a = useAction();
  const toast = useToast();
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Restore and log</h1>
      </div>
      <div className="panel stack" style={{ maxWidth: 760 }}>
        <h2>Restore from a backup</h2>
        <Banner kind="warn">Restoring replaces everything recorded since that backup. The current database is kept as a copy in the data folder. Everyone is logged out.</Banner>
        <Field label="Backup location" hint="The drive or folder that holds EnglishLab_Backup, e.g. E:\">
          <input type="text" value={src} onChange={(e) => setSrc(e.target.value)} />
        </Field>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div>
          <Button kind="danger" icon="restore" disabled={!src || a.busy} onClick={() => a.run(async () => setAsk(await api.post("/api/admin/restore", { source: src, confirm: false })))}>
            Check this backup
          </Button>
        </div>
      </div>
      <div className="panel">
        <h2>Who changed what</h2>
        <Loading s={log}>
          {(rows) => (
            <div className="table-wrap">
              <table className="t">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Who</th>
                    <th>Action</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td className="small">{when(r.ts)}</td>
                      <td>{r.display_name}</td>
                      <td>{r.action.replace(/_/g, " ")}</td>
                      <td className="small">{r.target}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loading>
      </div>
      {ask?.needs_confirm && (
        <Confirm
          title="Restore this backup?"
          message={
            <p>
              Backup made {when(ask.backup_made)}. {ask.message}
            </p>
          }
          yes="Restore"
          danger
          onNo={() => setAsk(null)}
          onYes={() =>
            a.run(async () => {
              setAsk(null);
              const r = await api.post("/api/admin/restore", { source: src, confirm: true });
              toast(`Restored. The old database was kept as ${r.previous_database}.`);
              setTimeout(() => location.reload(), 1500);
            })
          }
        />
      )}
    </>
  );
}
