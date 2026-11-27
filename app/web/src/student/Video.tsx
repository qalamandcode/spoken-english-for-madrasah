import { useEffect, useRef, useState } from "react";
import { api, uuid, when } from "../api";
import { event, LessonActivity, micErrorText, Recorder, track, uploadRecording } from "../audio";
import { Help } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Loading, Spinner, useAction, useLoad, useToast } from "../ui";

const STEPS = ["Record yourself", "Watch muted", "Correct mistakes", "Close your eyes and listen", "Correct further"];

/** The optional 5-step video self-review (final lesson). */
export function VideoReview({ lessonId }: { lessonId: number }) {
  const s = useLoad(() => api.get(`/api/video/${lessonId}`), [lessonId]);
  const act = useRef<LessonActivity | null>(null);
  useEffect(() => {
    if (s.data && !act.current) {
      act.current = new LessonActivity(s.data.version_id);
      act.current.start();
    }
  }, [s.data?.version_id]);
  useEffect(() => () => act.current?.stop(), []);
  return (
    <Loading s={s}>
      {(d) => (
        <>
          <div className="page-head">
            <div className="grow">
              <a href="#/lessons" className="small">
                <Icon name="arrowleft" size={16} /> Lessons
              </a>
              <h1>{d.title}</h1>
              <div className="muted">Optional. You can stop and continue later.</div>
            </div>
          </div>
          <Help k="video" />
          <Wizard d={d} lessonId={lessonId} reload={s.reload} />
          {!!d.submitted.length && (
            <div className="panel" style={{ marginTop: 16 }}>
              <h2>Sent to your teacher</h2>
              {d.submitted.map((r: any) => (
                <div key={r.id} className="row small" style={{ padding: "6px 0" }}>
                  <Icon name="check" /> Attempt {r.attempt_no}, {when(r.submitted_at)}
                  {r.video && <a href={r.video} target="_blank" rel="noreferrer">Watch</a>}
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </Loading>
  );
}

function Wizard({ d, lessonId, reload }: { d: any; lessonId: number; reload: () => void }) {
  const [rv, setRv] = useState<any>(d.current);
  const [step, setStep] = useState<number>(d.current ? Math.min(5, d.current.step_done + 1) : 0);
  const a = useAction();
  const toast = useToast();
  const begin = () =>
    a.run(async () => {
      const r = await api.post(`/api/video/${lessonId}/start`);
      setRv(r);
      setStep(1);
      event("part_start", d.version_id, { part: "video" });
    });
  const save = (body: any) =>
    a.run(async () => {
      const r = await api.put(`/api/video/review/${rv.id}`, body);
      setRv(r);
      if (body.step_done) event("video_step_done", d.version_id, { step: body.step_done });
      return r;
    });
  if (!rv || step === 0)
    return (
      <div className="panel stack" style={{ maxWidth: 680 }}>
        <h2>Speaking prompt</h2>
        <p style={{ fontSize: 19 }}>{d.prompt}</p>
        <ol>
          {STEPS.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ol>
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div>
          <Button kind="primary" size="big" icon="video" onClick={begin} disabled={a.busy}>
            Start the video review
          </Button>
        </div>
      </div>
    );
  return (
    <div className="stack">
      <div className="steps" aria-label="Steps">
        {STEPS.map((x, i) => (
          <button key={x} className={step === i + 1 ? "on" : ""} disabled={i + 1 > rv.step_done + 1} onClick={() => setStep(i + 1)}>
            {i + 1}. {x}
            {rv.step_done > i && " ✓"}
          </button>
        ))}
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      {step === 1 && (
        <RecordVideo
          prompt={d.prompt}
          height={d.video_height}
          versionId={d.version_id}
          existing={rv.video}
          onDone={async (vid) => {
            await save({ video_id: vid, step_done: 1 });
            setStep(2);
          }}
        />
      )}
      {step === 2 && (
        <div className="panel stack">
          <h2>2. Watch muted</h2>
          <p>Look at your face, hands, eyes and posture. The sound is off.</p>
          <TrackedVideo src={rv.video} muted versionId={d.version_id} recId={rv.video_id} part="video_step2" />
          <div>
            <Button kind="primary" icon="arrowright" onClick={() => save({ step_done: 2 }).then((r) => r && setStep(3))}>
              I have watched it
            </Button>
          </div>
        </div>
      )}
      {step === 3 && (
        <Notes
          title="3. Correct mistakes"
          hint="What will you change about your body language? Write a few notes."
          value={rv.notes_body}
          onSave={(t) => save({ notes_body: t, step_done: 3 }).then((r) => r && setStep(4))}
        />
      )}
      {step === 4 && <DarkListen src={rv.video} versionId={d.version_id} recId={rv.video_id} onDone={() => save({ step_done: 4 }).then((r) => r && setStep(5))} />}
      {step === 5 && (
        <div className="stack">
          <Notes title="5. Correct further" hint="What will you change about your voice and words?" value={rv.notes_voice} onSave={(t) => save({ notes_voice: t })} button="Save notes" />
          <RecordVideo
            prompt={d.prompt}
            height={d.video_height}
            versionId={d.version_id}
            existing={rv.rerecord}
            label="Record it again"
            onDone={async (vid) => {
              await save({ rerecord_id: vid, step_done: 5 });
            }}
          />
          <div className="panel row">
            <span className="grow">When you are happy with it, send it to your teacher.</span>
            <Button
              kind="primary"
              size="big"
              icon="check"
              disabled={rv.step_done < 5 || a.busy}
              onClick={() =>
                a.run(async () => {
                  await api.post(`/api/video/review/${rv.id}/submit`);
                  event("part_complete", d.version_id, { part: "video" });
                  toast("Sent to your teacher");
                  setRv(null);
                  setStep(0);
                  reload();
                })
              }
            >
              Send to my teacher
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function RecordVideo(p: { prompt: string; height: number; versionId: number; existing: string | null; label?: string; onDone: (videoId: number) => Promise<void> }) {
  const preview = useRef<HTMLVideoElement>(null);
  const rec = useRef<Recorder | null>(null);
  const [on, setOn] = useState(false);
  const [secs, setSecs] = useState(0);
  const [size, setSize] = useState(p.height || 480);
  const [len, setLen] = useState(120);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setSecs(Math.floor((rec.current?.elapsed() || 0) / 1000)), 300);
    return () => clearInterval(t);
  }, [on]);
  useEffect(() => () => void rec.current?.cancel(), []);
  const start = async () => {
    setErr(null);
    const r = new Recorder();
    rec.current = r;
    try {
      await r.start({ video: true, height: size, capMs: len * 1000, preview: preview.current, onCap: () => stop() });
      setOn(true);
    } catch (e) {
      setErr(micErrorText(e).text.replace("microphone", "camera or microphone"));
    }
  };
  const stop = async () => {
    const res = await rec.current?.stop();
    setOn(false);
    if (!res) return;
    setBusy(true);
    try {
      const out = await uploadRecording({ client_uuid: uuid(), version_id: p.versionId, part: "video", kind: "video", outcome: "success", duration_ms: res.durationMs, started_at: res.startedAt, ended_at: res.endedAt }, res.blob);
      await p.onDone(out.id);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="panel stack">
      <h2>{p.label || "1. Record yourself"}</h2>
      <p>
        <strong>Prompt:</strong> {p.prompt}
      </p>
      <div className="row">
        <label className="field">
          <span>Video size</span>
          <select value={size} onChange={(e) => setSize(Number(e.target.value))} disabled={on}>
            <option value={480}>480p</option>
            <option value={360}>360p (for slower computers)</option>
          </select>
        </label>
        <label className="field">
          <span>Length</span>
          <select value={len} onChange={(e) => setLen(Number(e.target.value))} disabled={on}>
            <option value={60}>1 minute</option>
            <option value={120}>2 minutes</option>
          </select>
        </label>
      </div>
      <video ref={preview} className="rec" playsInline muted style={{ display: on ? "block" : "none" }} />
      {!on && p.existing && <video className="rec" src={p.existing} controls />}
      <div className="row">
        {!on ? (
          <Button kind="rec" size="big" icon="video" onClick={start} disabled={busy}>
            {p.existing ? "Record again" : "Start recording"}
          </Button>
        ) : (
          <>
            <Button kind="rec on" size="big" icon="stop" onClick={stop}>
              Stop
            </Button>
            <span className="timer">
              {Math.floor(secs / 60)}:{String(secs % 60).padStart(2, "0")} / {len / 60}:00
            </span>
          </>
        )}
        {busy && <Spinner label="Uploading the video…" />}
      </div>
      {err && <Banner kind="error">{err}</Banner>}
    </div>
  );
}

function TrackedVideo({ src, muted, versionId, recId, part }: { src: string; muted?: boolean; versionId: number; recId: number; part: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const id = useRef(uuid());
  const t0 = useRef(0);
  const played = useRef(0);
  const send = (completed: boolean) =>
    track("/api/activity/playback", { event_uuid: id.current, version_id: versionId, part, media_kind: "own_video", recording_id: recId, played_ms: Math.round(played.current), completed });
  return (
    <video
      ref={ref}
      className="rec"
      src={src}
      controls
      muted={muted}
      onPlay={() => (t0.current = Date.now())}
      onPause={() => {
        played.current += Date.now() - t0.current;
        send(false);
      }}
      onEnded={() => send(true)}
    />
  );
}

function DarkListen({ src, versionId, recId, onDone }: { src: string; versionId: number; recId: number; onDone: () => void }) {
  const [dark, setDark] = useState(false);
  const el = useRef<HTMLAudioElement | null>(null);
  const t0 = useRef(0);
  const id = useRef(uuid());
  const finish = (completed: boolean) => {
    el.current?.pause();
    setDark(false);
    track("/api/activity/playback", { event_uuid: id.current, version_id: versionId, part: "video_step4", media_kind: "own_video", recording_id: recId, played_ms: Date.now() - t0.current, completed });
  };
  const start = () => {
    const a = new Audio(src);
    el.current = a;
    a.onended = () => finish(true);
    t0.current = Date.now();
    setDark(true);
    a.play().catch(() => setDark(false));
  };
  return (
    <div className="panel stack">
      <h2>4. Close your eyes and listen</h2>
      <p>The screen goes dark and only your voice plays. Listen to your words and how you say them.</p>
      <div className="row">
        <Button kind="blue" size="big" icon="headphones" onClick={start}>
          Darken the screen and listen
        </Button>
        <Button kind="primary" icon="arrowright" onClick={onDone}>
          I have listened
        </Button>
      </div>
      {dark && (
        <div className="dark-screen">
          <div className="stack" style={{ alignItems: "center" }}>
            <p>Close your eyes and listen…</p>
            <Button onClick={() => finish(false)}>Stop</Button>
          </div>
        </div>
      )}
    </div>
  );
}

function Notes({ title, hint, value, onSave, button }: { title: string; hint: string; value: string | null; onSave: (t: string) => void; button?: string }) {
  const [t, setT] = useState(value || "");
  return (
    <div className="panel stack">
      <h2>{title}</h2>
      <p className="muted">{hint}</p>
      <textarea value={t} onChange={(e) => setT(e.target.value)} style={{ minHeight: 120 }} />
      <div>
        <Button kind="primary" icon="save" disabled={!t.trim()} onClick={() => onSave(t)}>
          {button || "Save and continue"}
        </Button>
      </div>
    </div>
  );
}
