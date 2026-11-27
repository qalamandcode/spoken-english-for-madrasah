import { useState } from "react";
import { api, mins, uuid, when } from "../api";
import { player, Recorder, micErrorText, uploadRecording } from "../audio";
import { go, Help, useMe } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Confirm, Field, Loading, Stat, useAction, useLoad, useToast } from "../ui";

type Rec = {
  id: number;
  attempt_no: number;
  part: string;
  kind: string;
  duration_ms: number;
  started_at: string;
  sentence_ord: number | null;
  sentence_text: string | null;
  lesson_id: number | null;
  lesson_title: string | null;
  version_no: number | null;
  feedback_count: number;
  audio: string | null;
  version_id: number | null;
  sentence_id: number | null;
};

const PART: Record<string, string> = { practice: "Practice", roleplay: "Role-play", revise: "Revise", video: "Video" };

export function MyRecordings() {
  const s = useLoad(() => api.get<Rec[]>("/api/my/recordings"));
  const [sel, setSel] = useState<number[]>([]);
  const [playing, setPlaying] = useState<number | null>(null);
  const [del, setDel] = useState<Rec | null>(null);
  const [lesson, setLesson] = useState<string>("");
  const toast = useToast();
  const a = useAction();
  const play = (r: Rec, after?: () => void) => {
    if (!r.audio) return;
    if (r.kind === "video") return window.open(r.audio, "_blank");
    setPlaying(r.id);
    player
      .play({ url: r.audio, onEnd: () => (after ? after() : setPlaying(null)), track: { version_id: r.version_id ?? undefined, sentence_id: r.sentence_id ?? undefined, part: r.part, media_kind: "own_recording", recording_id: r.id } })
      .catch(() => setPlaying(null));
  };
  return (
    <>
      <div className="page-head">
        <h1 className="grow">My recordings</h1>
        <Button icon="compare" disabled={sel.length !== 2} onClick={() => {
          const [x, y] = (s.data || []).filter((r) => sel.includes(r.id)).sort((p, q) => p.started_at.localeCompare(q.started_at));
          play(x, () => play(y));
        }}>
          Compare the two chosen
        </Button>
        <Button icon="download" disabled={!sel.length || a.busy} onClick={() => a.run(() => api.download("/api/my/recordings/export", undefined, { ids: sel }))}>
          Export chosen ({sel.length})
        </Button>
      </div>
      <Help k="recordings" />
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <Loading s={s}>
        {(rows) => {
          const lessons = Array.from(new Set(rows.map((r) => r.lesson_title || "")));
          const shown = rows.filter((r) => !lesson || r.lesson_title === lesson);
          return rows.length ? (
            <>
              <div className="row" style={{ marginBottom: 10 }}>
                <Field label="Lesson">
                  <select value={lesson} onChange={(e) => setLesson(e.target.value)} style={{ minWidth: 280 }}>
                    <option value="">All lessons</option>
                    {lessons.map((l) => (
                      <option key={l}>{l}</option>
                    ))}
                  </select>
                </Field>
              </div>
              <div className="table-wrap">
                <table className="t">
                  <thead>
                    <tr>
                      <th style={{ width: 40 }}></th>
                      <th>When</th>
                      <th>Lesson</th>
                      <th>Sentence</th>
                      <th>Part</th>
                      <th className="num">Attempt</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((r) => (
                      <tr key={r.id}>
                        <td>
                          <input type="checkbox" aria-label="Choose" checked={sel.includes(r.id)} onChange={() => setSel((x) => (x.includes(r.id) ? x.filter((y) => y !== r.id) : [...x, r.id]))} style={{ width: 20, height: 20 }} />
                        </td>
                        <td className="small">{when(r.started_at)}</td>
                        <td>{r.lesson_title}</td>
                        <td className="small">{r.sentence_ord ? `${r.sentence_ord}. ${r.sentence_text}` : "—"}</td>
                        <td>
                          {PART[r.part] || r.part} {r.feedback_count > 0 && <span className="tag blue">feedback</span>}
                        </td>
                        <td className="num">{r.attempt_no}</td>
                        <td>
                          <div className="row" style={{ flexWrap: "nowrap" }}>
                            {playing === r.id ? (
                              <Button size="small" icon="stop" onClick={() => { player.stop(); setPlaying(null); }}>Stop</Button>
                            ) : (
                              <Button size="small" icon="play" onClick={() => play(r)}>Play</Button>
                            )}
                            <Button size="small" kind="danger" icon="trash" aria-label="Delete" onClick={() => setDel(r)} />
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="empty">You have no recordings yet. <a href="#/lessons">Open a lesson</a> and press Record.</div>
          );
        }}
      </Loading>
      {del && (
        <Confirm
          title="Delete this recording?"
          message={<p>It moves to the archive. Your teacher can bring it back if you change your mind.</p>}
          yes="Delete"
          danger
          onNo={() => setDel(null)}
          onYes={async () => {
            await api.post(`/api/my/recordings/${del.id}/archive`);
            setDel(null);
            setSel((x) => x.filter((y) => y !== del.id));
            toast("Recording deleted");
            s.reload();
          }}
        />
      )}
    </>
  );
}

export function MyFeedback({ onRead }: { onRead: () => void }) {
  const s = useLoad(() => api.get<any[]>("/api/my/feedback"));
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Feedback from my teacher</h1>
      </div>
      <Help k="feedback" />
      <Loading s={s}>
        {(items) =>
          items.length ? (
            <div className="stack">
              {items.map((f) => (
                <FeedbackItem key={f.id} f={f} onChange={() => { s.reload(); onRead(); }} />
              ))}
            </div>
          ) : (
            <div className="empty">No feedback yet. Your teacher's comments will appear here.</div>
          )
        }
      </Loading>
    </>
  );
}

function FeedbackItem({ f, onChange }: { f: any; onChange: () => void }) {
  const [open, setOpen] = useState(f.unread > 0);
  const [reply, setReply] = useState("");
  const [rec, setRec] = useState<Recorder | null>(null);
  const a = useAction();
  const toast = useToast();
  const openIt = () => {
    setOpen(!open);
    if (!open && f.unread) api.post(`/api/my/feedback/${f.id}/seen`).then(onChange);
  };
  const recordAgain = async () => {
    if (rec) {
      const r = await rec.stop();
      setRec(null);
      if (!r) return;
      a.run(async () => {
        await uploadRecording({ client_uuid: uuid(), version_id: f.version_id, sentence_id: f.sentence_id, part: f.part === "video" ? "practice" : f.part, kind: "audio", outcome: "success", duration_ms: r.durationMs, started_at: r.startedAt, ended_at: r.endedAt, reply_to_feedback: f.thread[f.thread.length - 1].id }, r.blob);
        toast("New attempt saved and sent to your teacher");
      });
    } else {
      const r = new Recorder();
      try {
        await r.start({ capMs: 180000, onCap: () => recordAgain() });
        setRec(r);
      } catch (e) {
        a.setError(micErrorText(e).text);
      }
    }
  };
  return (
    <div className="panel">
      <div className="row" style={{ cursor: "pointer" }} onClick={openIt}>
        <Icon name="chat" />
        <div className="grow">
          <strong>{f.lesson_title}</strong>
          {f.sentence_ord && <span className="muted">, sentence {f.sentence_ord}</span>}
          <div className="small muted">{when(f.last_at)}</div>
        </div>
        {f.follow_up && <span className="tag amber">Practise again</span>}
        {f.unread > 0 && <span className="badge">{f.unread}</span>}
        <Icon name={open ? "x" : "arrowright"} size={18} />
      </div>
      {open && (
        <div className="stack" style={{ marginTop: 12 }}>
          {f.sentence_text && <p className="sentence small">{f.sentence_text}</p>}
          {f.audio && (
            <div>
              <Button size="small" icon="play" onClick={() => player.play({ url: f.audio, track: { version_id: f.version_id, sentence_id: f.sentence_id, part: "feedback", media_kind: "own_recording", recording_id: f.id } })}>
                Play my recording
              </Button>
            </div>
          )}
          {f.thread.map((m: any) => (
            <div key={m.id} className="panel tight" style={{ background: m.from_staff ? "var(--green-soft)" : "#fff", marginLeft: m.from_staff ? 0 : 40 }}>
              <div className="small muted">
                {m.from_staff ? m.staff_name : "You"}, {when(m.created_at)}
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div>
            </div>
          ))}
          <textarea placeholder="Write a reply to your teacher" value={reply} onChange={(e) => setReply(e.target.value)} />
          {a.error && <Banner kind="error">{a.error}</Banner>}
          <div className="row">
            <Button kind="primary" icon="chat" disabled={!reply.trim() || a.busy} onClick={() => a.run(async () => { await api.post(`/api/my/feedback/${f.id}/reply`, { body: reply }); setReply(""); onChange(); })}>
              Send reply
            </Button>
            {f.sentence_id && (
              <Button kind={"rec" + (rec ? " on" : "")} icon={rec ? "stop" : "mic"} onClick={recordAgain}>
                {rec ? "Stop and send" : "Record it again"}
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function MyReport() {
  const s = useLoad(() => api.get("/api/my/report"));
  const [lesson, setLesson] = useState<number | null>(null);
  const sents = useLoad(() => (lesson ? api.get(`/api/my/report/lesson/${lesson}`) : Promise.resolve([])), [lesson]);
  return (
    <>
      <div className="page-head">
        <h1 className="grow">My report</h1>
      </div>
      <Loading s={s}>
        {(r) => (
          <>
            <div className="stats">
              <Stat k="Lessons practised" v={r.totals.lessons_practised} />
              <Stat k="Active practice" v={mins(r.totals.active_ms)} />
              <Stat k="Time in lessons" v={mins(r.totals.session_ms)} />
              <Stat k="Times listened" v={r.totals.listen_count} />
              <Stat k="Listening time" v={mins(r.totals.listen_ms)} />
              <Stat k="Recordings" v={r.totals.rec_count} />
              <Stat k="Recording time" v={mins(r.totals.rec_ms)} />
              <Stat k="Teacher comments" v={r.feedback.comments - r.feedback.replies} />
            </div>
            <div className="panel">
              <h2>Lesson by lesson</h2>
              {r.lessons.length ? (
                <div className="table-wrap">
                  <table className="t">
                    <thead>
                      <tr>
                        <th>Lesson</th>
                        <th>Last opened</th>
                        <th className="num">Visits</th>
                        <th className="num">Time</th>
                        <th className="num">Listens</th>
                        <th className="num">Recordings</th>
                        <th className="num">Sentences recorded</th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.lessons.map((l: any) => (
                        <tr key={l.lesson_id} className="click" onClick={() => setLesson(l.lesson_id)}>
                          <td>{l.title}</td>
                          <td className="small">{when(l.last_opened)}</td>
                          <td className="num">{l.sessions}</td>
                          <td className="num">{mins(l.session_ms)}</td>
                          <td className="num">{l.listens}</td>
                          <td className="num">{l.recordings}</td>
                          <td className="num">
                            {l.sentences_recorded} of {l.sentences_total}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted">No lessons practised yet.</p>
              )}
            </div>
            {lesson && (
              <div className="panel">
                <h2>Sentence by sentence</h2>
                <Loading s={sents}>
                  {(rows: any[]) => (
                    <table className="t">
                      <thead>
                        <tr>
                          <th>No.</th>
                          <th>Sentence</th>
                          <th className="num">Listens</th>
                          <th className="num">Recordings</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((x, i) => (
                          <tr key={i}>
                            <td>{x.ord}</td>
                            <td>{x.text}</td>
                            <td className="num">{x.listens}</td>
                            <td className="num">{x.recordings}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </Loading>
              </div>
            )}
          </>
        )}
      </Loading>
    </>
  );
}

const LANGS: [string, string][] = [
  ["en", "English"],
  ["ur", "اردو Urdu"],
  ["ta", "தமிழ் Tamil"],
  ["te", "తెలుగు Telugu"],
  ["kn", "ಕನ್ನಡ Kannada"],
  ["bn", "বাংলা Bengali"],
  ["hi", "हिन्दी Hindi"],
];

export function Settings() {
  const { me, refresh } = useMe();
  const a = useAction();
  const toast = useToast();
  if (!me || me.kind !== "student") return null;
  const save = (body: Record<string, string>) =>
    a.run(async () => {
      await api.put("/api/me/prefs", body);
      await refresh();
      toast("Saved");
    });
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Voice and help</h1>
      </div>
      <div className="panel stack" style={{ maxWidth: 620 }}>
        <Field label="Instructor's voice" hint="The Arabic voice says Arabic and Islamic words properly. Both voices are George.">
          <select value={me.voice_pref} onChange={(e) => save({ voice_pref: e.target.value })}>
            <option value="kokoro">George, English voice (second speaker: Lewis)</option>
            <option value="silma">George, Arabic voice (same voice for both speakers)</option>
          </select>
        </Field>
        <label className="checkbox">
          <input type="checkbox" checked={!!(me as any).teacher_audio} onChange={(e) => a.run(async () => { await api.put("/api/me/prefs", { teacher_audio: e.target.checked }); await refresh(); toast("Saved"); })} />
          When a lesson has the teacher's own recording, play that first
        </label>
        <Help k="voice" />
        <Field label="Help language" hint="Help text appears in this language. Buttons stay in English.">
          <select value={me.help_language} onChange={(e) => save({ help_language: e.target.value })}>
            {LANGS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div>
          <Button icon="mic" onClick={() => go("mic")}>
            Check my microphone
          </Button>
        </div>
      </div>
    </>
  );
}
