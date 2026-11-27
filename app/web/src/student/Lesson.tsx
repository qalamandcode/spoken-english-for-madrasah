import { useEffect, useRef, useState } from "react";
import { api, uuid, when } from "../api";
import { event, LessonActivity, micErrorText, player, Recorder, uploadRecording } from "../audio";
import { go, Help, useMe } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Loading, Spinner, Tabs, useLoad, useToast } from "../ui";
import { CheckWord, Sent, SentenceText, useSentencePlayer } from "./sentence";

export type LessonView = {
  lesson_id: number;
  version_id: number;
  version_no: number;
  title: string;
  description: string | null;
  category: string;
  type: "practice" | "conversation" | "video_review";
  difficulty: string;
  audio_source: "tts" | "mp3" | "none";
  accent: string | null;
  guidance_html: string;
  voice: string;
  voices: string[];
  arabic_voice_ready: number;
  sentences: Sent[];
  vocabulary: { id: number; word: string; arabic: string | null; urdu: string | null; example: string | null; audio: string | null }[];
  max_recording_s: number;
};

export function LessonPage({ id, preview }: { id: number; preview?: boolean }) {
  const { me, refresh } = useMe();
  const [voice, setVoice] = useState<string | null>(null);
  const s = useLoad<LessonView>(
    () => (preview ? api.get(`/api/staff/lessons/${id}/preview`, voice ? { voice } : {}) : api.get(`/api/lessons/${id}`)),
    [id, voice],
  );
  const L = s.data;
  const activity = useRef<LessonActivity | null>(null);
  useEffect(() => {
    if (!L || preview) return;
    if (activity.current?.versionId === L.version_id) return;
    activity.current?.stop();
    const a = new LessonActivity(L.version_id);
    a.start();
    activity.current = a;
  }, [L?.version_id]);
  useEffect(() => () => activity.current?.stop(), []);

  const hasAudio = L ? L.audio_source !== "none" : false;
  const parts: [string, string, string][] = !L
    ? []
    : L.type === "conversation" && hasAudio
      ? [["listen", "Listen", "headphones"], ["practice", "Practice", "mic"], ["roleplay", "Role-play", "chat"], ["revise", "Revise", "eyeoff"]]
      : [["practice", "Practice", "mic"]];
  const hasInfo = L && (L.guidance_html || L.vocabulary.length);
  const tabs = hasInfo ? [...parts, ["guide", "Guidance and words", "book"] as [string, string, string]] : parts;
  const [part, setPart] = useState("practice");
  useEffect(() => {
    if (L && !tabs.find((t) => t[0] === part)) setPart(tabs[0][0]);
  }, [L?.lesson_id]);

  const changeVoice = async (v: string) => {
    if (preview) return setVoice(v);
    await api.put("/api/me/prefs", v === "mp3" ? { teacher_audio: true } : { teacher_audio: false, voice_pref: v });
    event("voice_changed", L?.version_id, { voice: v });
    await refresh();
    s.reload();
  };

  return (
    <Loading s={s}>
      {(L) => {
        const silmaMissing = L.voice === "silma" && L.sentences.some((x) => x.voice_used !== "silma");
        const englishMissing = L.voice === "kokoro" && L.audio_source === "mp3" && L.sentences.some((x) => x.voice_used !== "kokoro");
        return (
          <>
            <div className="page-head">
              <div className="grow">
                {!preview && (
                  <a href="#/lessons" className="small">
                    <Icon name="arrowleft" size={16} /> Lessons
                  </a>
                )}
                <h1>{L.title}</h1>
                <div className="row small muted">
                  <span>{L.category}</span>
                  <span className="tag grey">{L.difficulty}</span>
                  {L.audio_source === "mp3" && L.accent && <span className="tag blue">{L.accent} accent</span>}
                  {L.audio_source === "none" && <span className="tag grey">Text only</span>}
                </div>
                {L.description && <p style={{ marginTop: 6 }}>{L.description}</p>}
              </div>
              {L.voices && L.voices.length > 0 && (
                <label className="field" style={{ minWidth: 260 }}>
                  <span>
                    <Icon name="speaker" size={18} /> Voice
                  </span>
                  <select value={L.voice} onChange={(e) => changeVoice(e.target.value)}>
                    {L.voices.includes("mp3") && <option value="mp3">Teacher's recording</option>}
                    <option value="kokoro">George, English voice</option>
                    <option value="silma">George, Arabic voice</option>
                  </select>
                </label>
              )}
            </div>
            {silmaMissing && (
              <Banner kind="info" icon="speaker">
                The Arabic voice is not ready yet for some sentences. Those sentences play in {L.audio_source === "mp3" ? "another voice" : "the English voice"} for now.
              </Banner>
            )}
            {englishMissing && (
              <Banner kind="info" icon="speaker">
                George's voice is not ready yet for some sentences. Those sentences play the teacher's recording for now.
              </Banner>
            )}
            {preview && <Banner kind="warn">Preview: this is what students see. Recordings made here are not saved.</Banner>}
            <Tabs value={part} onChange={setPart} items={tabs} />
            {part === "guide" && <GuidePanel L={L} />}
            {part === "practice" && <Practice L={L} preview={!!preview} activity={activity.current} micChecked={me?.kind === "student" ? !!me.mic_checked : true} />}
            {part === "listen" && <ListenAll L={L} activity={activity.current} />}
            {(part === "roleplay" || part === "revise") && <RolePlay L={L} revise={part === "revise"} preview={!!preview} activity={activity.current} key={part} />}
          </>
        );
      }}
    </Loading>
  );
}

function GuidePanel({ L }: { L: LessonView }) {
  const [now, setNow] = useState<number | null>(null);
  return (
    <div className="stack">
      {L.guidance_html && (
        <div className="panel guidance">
          <h2>Guidance</h2>
          <div dangerouslySetInnerHTML={{ __html: L.guidance_html }} />
        </div>
      )}
      {!!L.vocabulary.length && (
        <div className="panel">
          <h2>Words</h2>
          <div className="vocab">
            {L.vocabulary.map((v) => (
              <div className="v" key={v.id}>
                <div className="row" style={{ gap: 6 }}>
                  <strong style={{ fontSize: 18 }}>{v.word}</strong>
                  {v.audio && (
                    <Button
                      kind="ghost"
                      size="small"
                      icon="speaker"
                      aria-label={`Hear ${v.word}`}
                      onClick={() => {
                        setNow(v.id);
                        player.play({ url: v.audio!, onEnd: () => setNow(null), track: { version_id: L.version_id, part: "vocab" } }).catch(() => setNow(null));
                      }}
                      style={now === v.id ? { color: "var(--green)" } : undefined}
                    />
                  )}
                </div>
                {v.arabic && (
                  <div lang="ar" dir="rtl">
                    {v.arabic}
                  </div>
                )}
                {v.urdu && (
                  <div lang="ur" dir="rtl">
                    {v.urdu}
                  </div>
                )}
                {v.example && <div className="small muted">{v.example}</div>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------- recording hook ----------------

type Attempt = { id: number; attempt_no: number; started_at: string; duration_ms: number; audio: string | null };

export function useRecording(maxS: number) {
  const rec = useRef<Recorder | null>(null);
  const [on, setOn] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setElapsed(rec.current?.elapsed() || 0), 250);
    return () => clearInterval(t);
  }, [on]);
  useEffect(() => () => void rec.current?.cancel(), []);
  const start = async (onCap: () => void) => {
    setErr(null);
    player.stop();
    const r = new Recorder();
    rec.current = r;
    try {
      await r.start({ capMs: maxS * 1000, onCap });
      setOn(true);
      setElapsed(0);
      return true;
    } catch (e) {
      const m = micErrorText(e);
      setErr(m.text);
      return m.reason;
    }
  };
  const stop = async () => {
    const r = await rec.current?.stop();
    setOn(false);
    return r;
  };
  const cancel = async () => {
    await rec.current?.cancel();
    setOn(false);
  };
  const left = Math.max(0, maxS * 1000 - elapsed);
  return { on, elapsed, left, err, start, stop, cancel };
}

function Countdown({ left, elapsed }: { left: number; elapsed: number }) {
  const s = Math.ceil(left / 1000);
  return (
    <span className="timer" aria-live="polite">
      {left <= 30000 ? `${s} s left` : `${Math.floor(elapsed / 1000)} s`}
    </span>
  );
}

// ---------------- practice ----------------

function Practice({ L, preview, activity, micChecked }: { L: LessonView; preview: boolean; activity: LessonActivity | null; micChecked: boolean }) {
  const [idx, setIdx] = useState(0);
  const s = L.sentences[idx];
  const sp = useSentencePlayer(L.version_id, "practice");
  const r = useRecording(L.max_recording_s);
  const toast = useToast();
  const [check, setCheck] = useState<{ status: string; words?: CheckWord[]; no_speech?: boolean; ahead?: number } | null>(null);
  const [attempts, setAttempts] = useState<Attempt[]>([]);
  const [sel, setSel] = useState<number[]>([]);
  const [playingRec, setPlayingRec] = useState<number | null>(null);
  const [uploadErr, setUploadErr] = useState<string | null>(null);
  const [counts, setCounts] = useState<Record<number, number>>(() => Object.fromEntries(L.sentences.map((x) => [x.id, x.attempts || 0])));
  const pollRef = useRef(0);

  const loadAttempts = () => {
    if (preview || !s) return;
    api.get<Attempt[]>("/api/my/recordings", { sentence_id: s.id }).then((a) => {
      setAttempts(a);
      setCounts((c) => ({ ...c, [s.id]: a.length }));
    });
  };
  useEffect(() => {
    setCheck(null);
    setSel([]);
    setUploadErr(null);
    sp.stop();
    loadAttempts();
    event("part_start", L.version_id, { part: "practice", sentence: s?.ord });
    return () => window.clearTimeout(pollRef.current);
  }, [idx]);

  if (!s) return <div className="empty">This lesson has no sentences.</div>;

  const poll = (rid: number) => {
    api.get(`/api/recordings/${rid}`).then((x) => {
      setCheck(x.check);
      if (x.check && x.check.status === "queued") pollRef.current = window.setTimeout(() => poll(rid), 700);
    });
  };

  const record = async () => {
    if (r.on) {
      const res = await r.stop();
      activity?.busy();
      if (!res || preview) return;
      const meta = { client_uuid: uuid(), version_id: L.version_id, sentence_id: s.id, part: "practice", kind: "audio", outcome: "success", duration_ms: res.durationMs, started_at: res.startedAt, ended_at: res.endedAt };
      setCheck({ status: "queued" });
      try {
        const out = await uploadRecording(meta, res.blob);
        loadAttempts();
        setCheck(out.check);
        if (out.check?.status === "queued") poll(out.id);
        const all = Object.values({ ...counts, [s.id]: (counts[s.id] || 0) + 1 }).filter(Boolean).length;
        if (all === L.sentences.length) event("part_complete", L.version_id, { part: "practice" });
      } catch (e: any) {
        setCheck(null);
        setUploadErr(e.message);
      }
    } else {
      setCheck(null);
      const ok = await r.start(() => toast("The 3-minute limit was reached, so recording stopped."));
      if (ok !== true && !preview) {
        uploadRecording({ client_uuid: uuid(), version_id: L.version_id, sentence_id: s.id, part: "practice", outcome: "failed", fail_reason: ok, duration_ms: 0 }, null).catch(() => {});
      }
      activity?.busy();
    }
  };

  const playMine = (a: Attempt) => {
    if (!a.audio) return;
    setPlayingRec(a.id);
    player.play({ url: a.audio, onEnd: () => setPlayingRec(null), track: { version_id: L.version_id, sentence_id: s.id, part: "practice", media_kind: "own_recording", recording_id: a.id } }).catch(() => setPlayingRec(null));
  };
  const compare = () => {
    const [a, b] = sel.map((id) => attempts.find((x) => x.id === id)!).sort((x, y) => x.attempt_no - y.attempt_no);
    setPlayingRec(a.id);
    player.play({
      url: a.audio!,
      track: { version_id: L.version_id, sentence_id: s.id, part: "compare", media_kind: "own_recording", recording_id: a.id },
      onEnd: () => {
        setPlayingRec(b.id);
        player.play({ url: b.audio!, onEnd: () => setPlayingRec(null), track: { version_id: L.version_id, sentence_id: s.id, part: "compare", media_kind: "own_recording", recording_id: b.id } }).catch(() => setPlayingRec(null));
      },
    }).catch(() => setPlayingRec(null));
  };
  const toggleSel = (id: number) => setSel((x) => (x.includes(id) ? x.filter((y) => y !== id) : [...x.slice(-1), id]));
  const playing = sp.playingId === s.id;

  return (
    <div className="practice">
      <div className="slist" role="list" aria-label="Sentences">
        {L.sentences.map((x, i) => (
          <button key={x.id} className={i === idx ? "on" : ""} onClick={() => !r.on && setIdx(i)} disabled={r.on && i !== idx}>
            <span className="n">{x.ord}</span>
            <span>
              {x.speaker && <strong style={{ color: "var(--lapis)" }}>{x.speaker}: </strong>}
              {x.text.replace(/\{\s*name\s*\}/gi, "(your name)")}
            </span>
            {!!counts[x.id] && <span className="att">{counts[x.id]} ✓</span>}
          </button>
        ))}
      </div>
      <div className="stack">
        {!micChecked && !preview && (
          <Banner kind="info" icon="mic">
            First time here? <a href="#/mic">Check your microphone</a> so your recordings are clear.
          </Banner>
        )}
        <div className="sentence-card">
          {s.speaker && <div className="speaker">Speaker {s.speaker}</div>}
          <SentenceText
            text={s.text}
            now={playing ? sp.now : -1}
            check={check?.status === "done" ? check.words : null}
            onWord={check?.status === "done" && s.audio ? (i) => sp.playWord(s, i) : undefined}
          />
          <div className="controls">
            {s.audio && (
              <>
                {!playing ? (
                  <Button kind="blue" size="big" icon="play" onClick={() => { activity?.busy(); sp.play(s); }} disabled={r.on}>
                    Play
                  </Button>
                ) : (
                  <>
                    <Button size="big" icon={sp.paused ? "play" : "pause"} onClick={sp.pause}>
                      {sp.paused ? "Resume" : "Pause"}
                    </Button>
                    <Button size="big" icon="stop" onClick={sp.stop}>
                      Stop
                    </Button>
                  </>
                )}
              </>
            )}
            <Button kind={"rec" + (r.on ? " on" : "")} size="big" icon={r.on ? "stop" : "mic"} onClick={record} disabled={check?.status === "queued"}>
              {r.on ? "Stop" : "Record"}
            </Button>
            {r.on && (
              <>
                <Countdown left={r.left} elapsed={r.elapsed} />
                <Button kind="ghost" onClick={r.cancel}>
                  Cancel
                </Button>
              </>
            )}
            <span className="grow" />
            <Button icon="arrowleft" onClick={() => setIdx(Math.max(0, idx - 1))} disabled={idx === 0 || r.on} aria-label="Previous sentence" />
            <Button icon="arrowright" onClick={() => setIdx(Math.min(L.sentences.length - 1, idx + 1))} disabled={idx === L.sentences.length - 1 || r.on}>
              Next
            </Button>
          </div>
        </div>
        {r.err && <Banner kind="error" icon="mic">{r.err} <a href="#/mic">Microphone check</a></Banner>}
        {uploadErr && <Banner kind="warn">{uploadErr}</Banner>}
        {check?.status === "queued" && <Spinner label={check.ahead ? `Checking… ${check.ahead} ahead of you` : "Checking…"} />}
        {check?.status === "error" && <Banner kind="warn">The check could not run this time. Your recording is saved.</Banner>}
        {check?.status === "done" &&
          (check.no_speech ? (
            <Banner kind="warn" icon="mic">
              <Help k="no_speech" /> Your recording is saved.
            </Banner>
          ) : null)}
        {!preview && (
          <div className="panel">
            <div className="row" style={{ marginBottom: 8 }}>
              <h3 className="grow" style={{ margin: 0 }}>
                My attempts
              </h3>
              <Button size="small" icon="compare" disabled={sel.length !== 2} onClick={compare}>
                Compare the two chosen
              </Button>
            </div>
            {attempts.length ? (
              <div className="attempts">
                {attempts.map((a) => (
                  <div key={a.id} className={"attempt" + (sel.includes(a.id) ? " sel" : "")}>
                    <label className="checkbox">
                      <input type="checkbox" checked={sel.includes(a.id)} onChange={() => toggleSel(a.id)} aria-label={`Choose attempt ${a.attempt_no}`} />
                    </label>
                    <strong>Attempt {a.attempt_no}</strong>
                    <span className="small muted">{when(a.started_at)}</span>
                    <span className="grow" />
                    {playingRec === a.id ? (
                      <Button size="small" icon="stop" onClick={() => { player.stop(); setPlayingRec(null); }}>
                        Stop
                      </Button>
                    ) : (
                      <Button size="small" icon="play" onClick={() => playMine(a)}>
                        Play mine
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted small">No attempts yet for this sentence.</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------- listen to the whole conversation ----------------

function ListenAll({ L, activity }: { L: LessonView; activity: LessonActivity | null }) {
  const sp = useSentencePlayer(L.version_id, "listen_all");
  const [cur, setCur] = useState<number | null>(null);
  const stopRef = useRef(false);
  const runFrom = (i: number) => {
    if (stopRef.current || i >= L.sentences.length) {
      setCur(null);
      if (i >= L.sentences.length) event("part_complete", L.version_id, { part: "listen" });
      return;
    }
    setCur(i);
    activity?.busy();
    sp.play(L.sentences[i], (done) => done && setTimeout(() => runFrom(i + 1), 450));
  };
  const start = () => {
    stopRef.current = false;
    event("part_start", L.version_id, { part: "listen" });
    runFrom(0);
  };
  const stop = () => {
    stopRef.current = true;
    sp.stop();
    setCur(null);
  };
  return (
    <div className="stack">
      <Help k="listen" />
      <div className="row">
        {cur === null ? (
          <Button kind="blue" size="big" icon="play" onClick={start}>
            Play the conversation
          </Button>
        ) : (
          <Button size="big" icon="stop" onClick={stop}>
            Stop
          </Button>
        )}
      </div>
      <div className="stack">
        {L.sentences.map((s, i) => (
          <div key={s.id} className="sentence-card" style={{ padding: "12px 18px", borderColor: cur === i ? "var(--green)" : undefined, background: s.speaker === "B" ? "#f7faf8" : undefined, marginLeft: s.speaker === "B" ? 40 : 0, marginRight: s.speaker === "A" ? 40 : 0 }}>
            <div className="speaker small">{s.speaker === "B" ? "Speaker B" : "Speaker A"}</div>
            <SentenceText small text={s.text} now={cur === i ? sp.now : -1} />
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------- role-play and revise ----------------

function RolePlay({ L, revise, preview, activity }: { L: LessonView; revise: boolean; preview: boolean; activity: LessonActivity | null }) {
  const [side, setSide] = useState<"A" | "B" | null>(null);
  const [i, setI] = useState(0);
  const [shown, setShown] = useState<Record<number, boolean>>({});
  const [finished, setFinished] = useState(false);
  const sp = useSentencePlayer(L.version_id, revise ? "revise" : "roleplay");
  const r = useRecording(L.max_recording_s);
  const [saving, setSaving] = useState(0);
  const toast = useToast();
  const part = revise ? "revise" : "roleplay";
  const s = L.sentences[i];
  const mine = s && s.speaker === side;

  useEffect(() => {
    if (!side || finished || !s) return;
    activity?.busy();
    if (!mine) {
      sp.play(s, (done) => done && setTimeout(() => next(), 350));
    } else {
      r.start(() => toast("The 3-minute limit was reached."));
    }
  }, [side, i, finished]);

  const next = () => {
    if (i + 1 >= L.sentences.length) {
      setFinished(true);
      event("part_complete", L.version_id, { part, side });
    } else setI(i + 1);
  };

  const done = async () => {
    const res = await r.stop();
    activity?.busy();
    if (res && !preview) {
      setSaving((n) => n + 1);
      uploadRecording({ client_uuid: uuid(), version_id: L.version_id, sentence_id: s.id, part, kind: "audio", outcome: "success", duration_ms: res.durationMs, started_at: res.startedAt, ended_at: res.endedAt }, res.blob)
        .catch((e) => toast(e.message))
        .finally(() => setSaving((n) => n - 1));
    }
    next();
  };

  const begin = (x: "A" | "B") => {
    setI(0);
    setShown({});
    setFinished(false);
    setSide(x);
    event("part_start", L.version_id, { part, side: x });
  };
  const quit = () => {
    sp.stop();
    r.cancel();
    setSide(null);
  };

  if (!side)
    return (
      <div className="panel stack" style={{ maxWidth: 640 }}>
        <Help k={revise ? "revise" : "roleplay"} />
        <h2>Which side will you speak?</h2>
        <div className="row">
          <Button kind="primary" size="big" onClick={() => begin("A")}>
            I am speaker A
          </Button>
          <Button kind="primary" size="big" onClick={() => begin("B")}>
            I am speaker B
          </Button>
        </div>
      </div>
    );

  if (finished)
    return (
      <div className="panel stack" style={{ maxWidth: 640 }}>
        <h2>
          <Icon name="check" /> Round finished
        </h2>
        {saving > 0 && <Spinner label="Saving your recordings…" />}
        <p>Now swap sides: speak the other person's lines.</p>
        <div className="row">
          <Button kind="primary" size="big" icon="swap" onClick={() => begin(side === "A" ? "B" : "A")}>
            Swap to speaker {side === "A" ? "B" : "A"}
          </Button>
          <Button onClick={() => setSide(null)}>Done</Button>
        </div>
      </div>
    );

  return (
    <div className="stack">
      <div className="row">
        <span className="tag blue">You are speaker {side}</span>
        <span className="muted small">
          Line {i + 1} of {L.sentences.length}
        </span>
        <span className="grow" />
        <Button icon="x" onClick={quit}>
          Stop the round
        </Button>
      </div>
      {L.sentences.slice(Math.max(0, i - 2), i).map((p) => (
        <div key={p.id} className="muted small" style={{ paddingLeft: 8 }}>
          <strong>{p.speaker}:</strong> {revise && p.speaker === side ? "(your line)" : p.text.replace(/\{\s*name\s*\}/gi, "(your name)")}
        </div>
      ))}
      <div className="sentence-card" style={{ borderColor: mine ? "var(--red)" : "var(--lapis)" }}>
        <div className="speaker">{mine ? "Your line" : `Speaker ${s.speaker}`}</div>
        {mine && revise && !shown[i] ? (
          <>
            <p className="sentence" style={{ color: "var(--ink-2)" }}>
              {s.hint ? `${s.hint} …` : "…"}
            </p>
          </>
        ) : (
          <SentenceText text={s.text} now={!mine ? sp.now : -1} />
        )}
        <div className="controls">
          {mine ? (
            <>
              <Button kind="rec on" size="big" icon="stop" onClick={done} disabled={!r.on}>
                I have said it
              </Button>
              {r.on && <Countdown left={r.left} elapsed={r.elapsed} />}
              {revise && !shown[i] && (
                <Button icon="eye" onClick={() => setShown({ ...shown, [i]: true })}>
                  Show line
                </Button>
              )}
              <Button kind="ghost" onClick={() => { r.cancel(); next(); }}>
                Skip
              </Button>
            </>
          ) : (
            <span className="row muted">
              <Icon name="speaker" /> Listen…
            </span>
          )}
        </div>
      </div>
      {r.err && <Banner kind="error">{r.err}</Banner>}
    </div>
  );
}

export { go };
