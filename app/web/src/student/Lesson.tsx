import { useEffect, useRef, useState } from "react";
import { api, uuid, when } from "../api";
import { event, LessonActivity, micErrorText, player, playMix, Recorder, uploadRecording } from "../audio";
import { go, Help, useMe } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Loading, Spinner, Tabs, useLoad, useToast } from "../ui";
import { CheckWord, Sent, SentenceText, useSentencePlayer } from "./sentence";
import "./lesson.css";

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
                {preview && <div className="row small muted">
                  <span>{L.category}</span>
                  <span className="tag grey">{L.difficulty}</span>
                  {L.audio_source === "mp3" && L.accent && <span className="tag blue">{L.accent} accent</span>}
                  {L.audio_source === "none" && <span className="tag grey">Text only</span>}
                </div>}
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

type Attempt = { id: number; attempt_no: number; part: string; sentence_id: number | null; version_id: number; started_at: string; duration_ms: number; audio: string | null };

/** How many practice recordings each line has. */
function usePracticeCounts(L: LessonView, preview: boolean) {
  const [counts, setCounts] = useState<Record<number, number>>({});
  useEffect(() => {
    if (preview) return;
    api.get<Attempt[]>("/api/my/recordings", { lesson_id: L.lesson_id }).then((a) => {
      const n: Record<number, number> = {};
      const here = new Set(L.sentences.map((x) => x.id)); // older versions of the lesson have other lines
      for (const x of a) if (x.part === "practice" && here.has(x.sentence_id!)) n[x.sentence_id!] = (n[x.sentence_id!] || 0) + 1;
      setCounts((c) => ({ ...n, ...c })); // a count read for one line since then is newer
    });
  }, []);
  return [counts, setCounts] as const;
}

export function useRecording(maxS: number) {
  const rec = useRef<Recorder | null>(null);
  const [on, setOn] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setElapsed(rec.current?.elapsed() || 0), 250);
    return () => clearInterval(t);
  }, [on]);
  useEffect(() => () => void rec.current?.cancel(), []);
  const start = async (onCap: () => void, appVoice = false) => {
    setErr(null);
    player.stop();
    const r = new Recorder();
    rec.current = r;
    setStarting(true);
    try {
      await r.start({ capMs: maxS * 1000, onCap, appVoice });
      if (r.cancelled) return true; // cancelled during the lead-in
      setOn(true);
      setElapsed(0);
      return true;
    } catch (e) {
      const m = micErrorText(e);
      setErr(m.text);
      return m.reason;
    } finally {
      setStarting(false);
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
  return { on, starting, elapsed, left, err, start, stop, cancel };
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
  const [playingRec, setPlayingRec] = useState<"mine" | "mix" | null>(null);
  const [stale, setStale] = useState(false); // a new try is being made: "Play mine" must not play an older one
  const [uploadErr, setUploadErr] = useState<string | null>(null);
  const [counts, setCounts] = usePracticeCounts(L, preview);
  const pollRef = useRef(0);
  const [heard, setHeard] = useState<Record<number, boolean>>({});

  const loadAttempts = () => {
    if (preview || !s) return;
    api.get<Attempt[]>("/api/my/recordings", { sentence_id: s.id }).then((a) => {
      s.attempts = a.length; // recordings from any tab: the line need not be listened to again
      const own = a.filter((x) => x.part === "practice");
      setAttempts(own);
      setStale(false);
      setCounts((c) => ({ ...c, [s.id]: own.length }));
    });
  };
  useEffect(() => {
    setCheck(null);
    setAttempts([]);
    setStale(false);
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
      setUploadErr(null);
      sp.stop();
      setStale(true);
      const ok = await r.start(() => toast("The 3-minute limit was reached, so recording stopped."));
      if (ok !== true) loadAttempts(); // no new try: show the earlier one again
      if (ok !== true && !preview) {
        uploadRecording({ client_uuid: uuid(), version_id: L.version_id, sentence_id: s.id, part: "practice", outcome: "failed", fail_reason: ok, duration_ms: 0 }, null).catch(() => {});
      }
      activity?.busy();
    }
  };

  const latest = stale ? null : attempts.reduce<Attempt | null>((m, a) => (a.audio && (!m || a.attempt_no > m.attempt_no) ? a : m), null);
  const mineTrack = (a: Attempt) => ({ version_id: L.version_id, sentence_id: s.id, media_kind: "own_recording", recording_id: a.id });
  const playMine = (a: Attempt) => {
    sp.stop();
    setPlayingRec("mine");
    player.play({ url: a.audio!, onEnd: () => setPlayingRec(null), track: { ...mineTrack(a), part: "practice" } }).catch(() => setPlayingRec(null));
  };
  const mix = (a: Attempt) => {
    sp.stop();
    activity?.busy();
    setPlayingRec("mix");
    playMix(
      { url: s.audio!, startMs: s.start_ms, endMs: s.end_ms, track: { version_id: L.version_id, sentence_id: s.id, part: "mix" } },
      { url: a.audio!, track: { ...mineTrack(a), part: "mix" } },
      () => setPlayingRec(null),
    ).catch(() => toast("Mix & hear could not play these sounds."));
  };
  const stopMine = () => {
    player.stop();
    setPlayingRec(null);
  };
  const busy = r.on || r.starting;
  const playing = sp.playingId === s.id;
  // A new line (never recorded) must be played to the end once before the student records it.
  const mustListen = !!s.audio && !s.attempts && !counts[s.id] && !heard[s.id];

  return (
    <div className="practice">
      <LineList L={L} on={idx} counts={counts} locked={r.on} pick={setIdx} />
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
            now={sp.nowFor(s)}
            check={check?.status === "done" ? check.words : null}
            onWord={sp.canTap(s) && !busy ? (i) => sp.playWord(s, i) : undefined}
          />
          {sp.canTap(s) && <p className="tap-hint">Tap any word to hear it.</p>}
          <div className="controls">
            {s.audio && (
              <>
                {!playing ? (
                  <Button kind="blue" size="big" icon="play" onClick={() => { activity?.busy(); sp.play(s, (done) => done && setHeard((h) => ({ ...h, [s.id]: true }))); }} disabled={busy}>
                    Play
                  </Button>
                ) : (
                  <Button kind="blue" size="big" icon="stop" onClick={sp.stop}>
                    Stop
                  </Button>
                )}
              </>
            )}
            <Button kind={"rec" + (r.on ? " on" : "")} size="big" icon={r.on ? "stop" : "mic"} onClick={record} disabled={r.starting || (!r.on && (mustListen || check?.status === "queued"))}>
              {r.on ? "Stop" : "Record"}
            </Button>
            {r.on && (
              <>
                <Countdown left={r.left} elapsed={r.elapsed} />
                <Button kind="ghost" onClick={() => r.cancel().then(loadAttempts)}>
                  Cancel
                </Button>
              </>
            )}
            {latest && !busy && (
              <>
                {playingRec === "mine" ? (
                  <Button size="big" icon="stop" onClick={stopMine}>Stop</Button>
                ) : (
                  <Button size="big" icon="headphones" onClick={() => playMine(latest)}>Play mine</Button>
                )}
                {s.audio &&
                  (playingRec === "mix" ? (
                    <Button size="big" icon="stop" onClick={stopMine}>Stop</Button>
                  ) : (
                    <Button size="big" icon="compare" onClick={() => mix(latest)}>Mix &amp; hear</Button>
                  ))}
              </>
            )}
            <span className="grow" />
            <Button icon="arrowleft" onClick={() => setIdx(Math.max(0, idx - 1))} disabled={idx === 0 || r.on} aria-label="Previous sentence" />
            <Button icon="arrowright" onClick={() => setIdx(Math.min(L.sentences.length - 1, idx + 1))} disabled={idx === L.sentences.length - 1 || r.on}>
              Next
            </Button>
          </div>
        </div>
        {mustListen && <Banner kind="info" icon="headphones">Press Play and listen to this line once. Then you can record it.</Banner>}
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
        {!preview && <Recordings key={s.id} L={L} s={s} title="My practice recordings of this line" empty="No practice recordings of this line yet." attempts={attempts} disabled={busy} activity={activity} stopLine={sp.stop} />}
      </div>
    </div>
  );
}

// ---------------- the lists shared by practice, role-play and revise ----------------

/** A whole round may run this many times the normal limit (same number as the server). */
const ROUND_CAP_FACTOR = 5;

function LineList({ L, on, counts, locked, label, pick }: { L: LessonView; on: number; counts: Record<number, number>; locked?: boolean; label?: (x: Sent, i: number) => string; pick: (i: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  // keep the current line in view when a round moves on by itself (the page itself does not scroll)
  useEffect(() => {
    const el = box.current;
    const b = el?.querySelector("button.on");
    if (!el || !b || !locked) return;
    el.scrollTop += b.getBoundingClientRect().top - el.getBoundingClientRect().top - el.clientHeight / 3;
  }, [on, locked]);
  return (
    <div className="slist" role="list" aria-label="Sentences" ref={box}>
      {L.sentences.map((x, i) => (
        <button key={x.id} className={i === on ? "on" : ""} onClick={() => !locked && pick(i)} disabled={locked && i !== on}>
          <span className="n">{x.ord}</span>
          <span>
            {x.speaker && <strong style={{ color: "var(--lapis)" }}>{x.speaker}: </strong>}
            {label ? label(x, i) : x.text.replace(/\{\s*name\s*\}/gi, "(your name)")}
          </span>
          {!!counts[x.id] && <span className="att">{counts[x.id]} ✓</span>}
        </button>
      ))}
    </div>
  );
}

/** A recording's length, to the second: "45 s" or "2 min 30 s". */
function length(ms: number) {
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

/** A list of recordings (of one line, or of whole rounds): play each, or compare two. Give it a `key`. */
function Recordings({ L, s, title, empty, attempts, disabled, activity, stopLine }: { L: LessonView; s?: Sent; title: string; empty: string; attempts: Attempt[]; disabled: boolean; activity: LessonActivity | null; stopLine: () => void }) {
  const [playingTry, setPlayingTry] = useState<number | null>(null);
  const [sel, setSel] = useState<number[]>([]); // the two tries chosen to compare
  /** Play one try; `next` runs only if it was heard to the end. */
  const playTry = (a: Attempt, part: "practice" | "compare", next?: () => void) => {
    if (!a.audio) return;
    stopLine();
    activity?.busy();
    setPlayingTry(a.id);
    player
      .play({
        url: a.audio,
        track: { version_id: L.version_id, sentence_id: s?.id, media_kind: "own_recording", recording_id: a.id, part },
        onEnd: (done) => {
          setPlayingTry(null);
          if (done) next?.();
        },
      })
      .catch(() => setPlayingTry(null));
  };
  const compare = () => {
    const [a, b] = attempts.filter((x) => sel.includes(x.id)).sort((x, y) => x.attempt_no - y.attempt_no);
    if (a && b) playTry(a, "compare", () => playTry(b, "compare"));
  };
  const toggleSel = (id: number) => setSel((x) => (x.includes(id) ? x.filter((y) => y !== id) : [...x.slice(-1), id]));
  return (
    <div className="panel">
      <div className="row" style={{ marginBottom: 8 }}>
        <h3 className="grow" style={{ margin: 0 }}>
          {title}
        </h3>
        <Button size="small" icon="compare" disabled={sel.length !== 2 || disabled} onClick={compare}>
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
              <span className="small muted">
                {when(a.started_at)}, {length(a.duration_ms)}
              </span>
              <span className="grow" />
              {playingTry === a.id ? (
                <Button size="small" icon="stop" onClick={() => player.stop()}>
                  Stop
                </Button>
              ) : (
                <Button size="small" icon="play" onClick={() => playTry(a, "practice")} disabled={disabled || !a.audio}>
                  Play
                </Button>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="muted small">{empty}</p>
      )}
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
            <SentenceText small text={s.text} now={sp.nowFor(s)} onWord={sp.canTap(s) ? (w) => { stop(); sp.playWord(s, w); } : undefined} />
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
  const r = useRecording(L.max_recording_s * ROUND_CAP_FACTOR); // one recording for the whole round
  const [saving, setSaving] = useState(0);
  const toast = useToast();
  const part = revise ? "revise" : "roleplay";
  const s = L.sentences[i];
  const mine = s && s.speaker === side;
  const inRound = !!side && !finished;
  const [look, setLook] = useState(0); // the line chosen in the list between rounds
  const at = inRound ? i : look;
  const [rounds, setRounds] = useState<Attempt[]>([]);

  useEffect(() => {
    if (preview) return;
    let old = false;
    api.get<Attempt[]>("/api/my/recordings", { lesson_id: L.lesson_id }).then((a) => {
      if (!old) setRounds(a.filter((x) => x.part === part && !x.sentence_id && x.version_id === L.version_id));
    });
    return () => {
      old = true;
    };
  }, [saving]);

  useEffect(() => {
    if (!side || finished || !s) return;
    activity?.busy();
    if (!mine) sp.play(s, (done) => done && setTimeout(() => next(), 350));
  }, [side, i, finished]);

  /** Stop the microphone and save the round as one recording. */
  const saveRound = async () => {
    const res = await r.stop();
    activity?.busy();
    if (!res || preview) return;
    setSaving((n) => n + 1);
    uploadRecording({ client_uuid: uuid(), version_id: L.version_id, part, kind: "audio", outcome: "success", duration_ms: res.durationMs, started_at: res.startedAt, ended_at: res.endedAt }, res.blob)
      .catch((e) => toast(e.message))
      .finally(() => setSaving((n) => n - 1));
  };

  const next = () => {
    if (i + 1 >= L.sentences.length) {
      setLook(i); // stay on the line the round ended at
      setFinished(true);
      saveRound();
      event("part_complete", L.version_id, { part, side });
    } else setI(i + 1);
  };

  /** At the time limit the round ends and what was said is saved. */
  const atLimit = () => {
    saveRound(); // must come first: it takes the recording before the recorder stops itself
    sp.stop();
    setSide(null);
    toast("The time limit was reached. The round was saved.");
  };

  const begin = async (x: "A" | "B") => {
    sp.stop();
    // the microphone is on before the first line, so no word is lost; the app's voice is recorded too
    const ok = await r.start(atLimit, true);
    if (ok !== true && !preview) {
      uploadRecording({ client_uuid: uuid(), version_id: L.version_id, part, outcome: "failed", fail_reason: ok, duration_ms: 0 }, null).catch(() => {});
    }
    setI(0);
    setShown({});
    setFinished(false);
    setSide(x);
    event("part_start", L.version_id, { part, side: x });
  };
  const quit = () => {
    sp.stop();
    saveRound();
    setLook(i);
    setSide(null);
  };

  // In Revise the list must not give the lines away: only the hint shows until the round is over.
  const label = (x: Sent, n: number) => {
    const hide = revise && !(side && finished) && (!side || x.speaker === side) && !(side && shown[n]);
    if (hide) return x.hint ? `${x.hint} …` : "…";
    return x.text.replace(/\{\s*name\s*\}/gi, "(your name)");
  };

  const body = !side ? (
      <div className="panel stack">
        <Help k={revise ? "revise" : "roleplay"} />
        <h2>Which side will you speak?</h2>
        {r.starting && <Spinner label="Getting the microphone ready…" />}
        {r.err && <Banner kind="error">{r.err}</Banner>}
        <div className="row">
          <Button kind="primary" size="big" onClick={() => begin("A")} disabled={r.starting}>
            I am speaker A
          </Button>
          <Button kind="primary" size="big" onClick={() => begin("B")} disabled={r.starting}>
            I am speaker B
          </Button>
        </div>
      </div>
  ) : finished ? (
      <div className="panel stack">
        <h2>
          <Icon name="check" /> Round finished
        </h2>
        {saving > 0 && <Spinner label="Saving your recording…" />}
        <p>Now swap sides: speak the other person's lines.</p>
        <div className="row">
          <Button kind="primary" size="big" icon="swap" onClick={() => begin(side === "A" ? "B" : "A")} disabled={r.starting}>
            Swap to speaker {side === "A" ? "B" : "A"}
          </Button>
          <Button onClick={() => setSide(null)}>Done</Button>
        </div>
      </div>
  ) : (
    <div className="stack">
      <div className="row">
        <span className="tag blue">You are speaker {side}</span>
        <span className="muted small">
          Line {i + 1} of {L.sentences.length}
        </span>
        {r.on && (
          <span className="tag grey">
            Recording <Countdown left={r.left} elapsed={r.elapsed} />
          </span>
        )}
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
              <Button kind="rec on" size="big" icon="check" onClick={next}>
                I have said it
              </Button>
              {revise && !shown[i] && (
                <Button icon="eye" onClick={() => setShown({ ...shown, [i]: true })}>
                  Show line
                </Button>
              )}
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

  return (
    <div className="practice rolep">
      <LineList L={L} on={at} counts={{}} locked={inRound} label={label} pick={(n) => { sp.stop(); player.stop(); setLook(n); }} />
      <div className="stack">
        {body}
        {!preview && (
          <>
            <Recordings
              key={String(inRound)}
              L={L}
              title={revise ? "My revise rounds" : "My role-play rounds"}
              empty="No rounds recorded yet."
              attempts={rounds}
              disabled={inRound}
              activity={activity}
              stopLine={sp.stop}
            />
            {inRound && <p className="muted small">You can play your recordings when the round is over, or after you press "Stop the round".</p>}
          </>
        )}
      </div>
    </div>
  );
}

export { go };
