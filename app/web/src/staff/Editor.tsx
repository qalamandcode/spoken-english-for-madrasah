import { useEffect, useRef, useState } from "react";
import { api, when } from "../api";
import { player } from "../audio";
import { go } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Confirm, Field, Spinner, useAction, useToast } from "../ui";

type S = { text: string; speaker: string | null; hint?: string | null; start_ms: number | null; end_ms: number | null; id?: number };
type V = { word: string; arabic: string | null; urdu: string | null; example: string | null };
type L = {
  title: string;
  category: string;
  type: "practice" | "conversation" | "video_review";
  difficulty: string;
  audio_source: "tts" | "mp3" | "none";
  also_tts: boolean;
  accent: string | null;
  description: string | null;
  guidance_md: string | null;
  video_prompt: string | null;
  sentences: S[];
  vocabulary: V[];
};
const EMPTY: L = { title: "", category: "", type: "practice", difficulty: "Beginner", audio_source: "tts", also_tts: false, accent: null, description: "", guidance_md: "", video_prompt: "", sentences: [], vocabulary: [] };
const FIELDS = ["title", "category", "type", "difficulty", "audio_source", "also_tts", "accent", "description", "guidance_md", "video_prompt"] as const;

function toEditor(p: any): L {
  const o: any = {};
  FIELDS.forEach((k) => (o[k] = p[k]));
  o.sentences = p.sentences.map((s: any) => ({ text: s.text, speaker: s.speaker, hint: s.hint, start_ms: s.start_ms, end_ms: s.end_ms, id: s.id }));
  o.vocabulary = p.vocabulary.map((v: any) => ({ word: v.word, arabic: v.arabic, urdu: v.urdu, example: v.example }));
  return o;
}

const secs = (ms: number | null) => (ms == null ? "" : (ms / 1000).toFixed(1));
const toMs = (s: string) => (s.trim() === "" || isNaN(Number(s)) ? null : Math.round(Number(s) * 1000));

export function Editor({ id }: { id?: number }) {
  const [lid, setLid] = useState<number | undefined>(id);
  const [f, setF] = useState<L>(EMPTY);
  const [meta, setMeta] = useState<any>(null);
  const [step, setStep] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [restore, setRestore] = useState<any>(null);
  const [cats, setCats] = useState<string[]>([]);
  const [confirmPub, setConfirmPub] = useState(false);
  const a = useAction();
  const toast = useToast();
  const key = lid ? String(lid) : "new";
  const fRef = useRef(f);
  fRef.current = f;
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;

  // load + offer the hidden autosave
  useEffect(() => {
    api.get<any[]>("/api/staff/categories").then((c) => setCats(c.map((x) => x.name)));
    (async () => {
      let base = EMPTY;
      if (id) {
        const p = await api.get(`/api/staff/lessons/${id}`);
        setMeta(p);
        base = toEditor(p);
        setF(base);
      }
      const auto = await api.get(`/api/staff/autosave/${id || "new"}`).catch(() => null);
      if (auto && JSON.stringify(auto.payload) !== JSON.stringify(base)) setRestore(auto);
    })().catch((e) => a.setError(e.message));
  }, [id]);

  // hidden autosave every 10 seconds
  useEffect(() => {
    const t = setInterval(() => {
      if (dirtyRef.current) api.put(`/api/staff/autosave/${key}`, { payload: fRef.current }).catch(() => {});
    }, 10000);
    return () => clearInterval(t);
  }, [key]);

  const upd = (patch: Partial<L>) => {
    setF((x) => ({ ...x, ...patch }));
    setDirty(true);
  };

  const save = async (quiet = false) => {
    const body = { ...f, sentences: f.sentences.map(({ id: _id, ...s }) => s) };
    const p = lid ? await api.put(`/api/staff/lessons/${lid}`, body) : await api.post("/api/staff/lessons", body);
    await api.del(`/api/staff/autosave/${key}`).catch(() => {});
    if (!lid) {
      setLid(p.lesson_id);
      history.replaceState(null, "", `#/lessons/${p.lesson_id}`);
    }
    setMeta(p);
    setF(toEditor(p));
    setDirty(false);
    if (!quiet) toast("Saved");
    return p;
  };

  const steps = f.type === "video_review" ? ["Details", "Guidance", "Publish"] : ["Details", "Sentences", "Audio", "Words", "Guidance", "Publish"];
  const cur = steps[step] || steps[0];

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <a href="#/lessons" className="small">
            <Icon name="arrowleft" size={16} /> Lessons
          </a>
          <h1>{f.title || "New lesson"}</h1>
          {meta && (
            <div className="row small muted">
              <span>Lesson {meta.lesson_id}, version {meta.version_no}</span>
              {meta.status === "published" && !meta.has_unpublished_changes && <span className="tag">published</span>}
              {meta.has_unpublished_changes && <span className="tag blue">changes not published yet</span>}
              {meta.status === "unpublished" && <span className="tag amber">not published</span>}
            </div>
          )}
        </div>
        {lid && (
          <Button icon="eye" onClick={async () => { if (dirty) await a.run(() => save(true)); go(`lessons/${lid}/preview`); }}>
            Preview
          </Button>
        )}
        <Button kind="primary" icon="save" disabled={a.busy || !f.title || !f.category} onClick={() => a.run(() => save())}>
          Save
        </Button>
      </div>
      {restore && (
        <Banner kind="warn" icon="save">
          There is unsaved work from {when(restore.saved_at)}.{" "}
          <Button size="small" kind="primary" onClick={() => { setF(restore.payload); setDirty(true); setRestore(null); }}>
            Continue where you stopped
          </Button>{" "}
          <Button size="small" onClick={() => { api.del(`/api/staff/autosave/${key}`); setRestore(null); }}>
            Discard it
          </Button>
        </Banner>
      )}
      {meta?.has_unpublished_changes && (
        <Banner kind="info">
          Students still see version {meta.version_no - 1} until you publish. Old recordings stay linked to the version they were made on.
        </Banner>
      )}
      <div className="steps">
        {steps.map((s, i) => (
          <button key={s} className={i === step ? "on" : ""} onClick={() => setStep(i)}>
            {i + 1}. {s}
          </button>
        ))}
      </div>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      {cur === "Details" && <Details f={f} upd={upd} cats={cats} />}
      {cur === "Sentences" && <Sentences f={f} upd={upd} />}
      {cur === "Audio" && <AudioStep f={f} upd={upd} lid={lid} meta={meta} setMeta={setMeta} save={save} dirty={dirty} />}
      {cur === "Words" && <Words f={f} upd={upd} />}
      {cur === "Guidance" && <Guidance f={f} upd={upd} />}
      {cur === "Publish" && (
        <div className="panel stack" style={{ maxWidth: 720 }}>
          <h2>Publish</h2>
          <p>Publishing makes this version the one students see. Check it in Preview first.</p>
          {dirty && <Banner kind="warn">You have unsaved changes. They are saved before publishing.</Banner>}
          {meta?.audio && f.audio_source === "tts" && (
            <p className="muted">
              English voice ready for {meta.audio.english_ready} of {meta.audio.sentences} sentences. The Arabic voice is made in the background after publishing.
            </p>
          )}
          <div className="row">
            <Button kind="primary" size="big" icon="check" disabled={a.busy || !f.title} onClick={() => setConfirmPub(true)}>
              Publish
            </Button>
            {meta?.has_unpublished_changes && (
              <Button
                icon="restore"
                onClick={() =>
                  a.run(async () => {
                    const p = await api.post(`/api/staff/lessons/${lid}/discard-changes`);
                    setMeta(p);
                    setF(toEditor(p));
                    setDirty(false);
                    toast("Changes discarded");
                  })
                }
              >
                Discard unpublished changes
              </Button>
            )}
          </div>
        </div>
      )}
      {confirmPub && (
        <Confirm
          title="Publish this lesson?"
          message={<p>Students will see this version from now on.</p>}
          yes="Publish"
          onNo={() => setConfirmPub(false)}
          onYes={() =>
            a.run(async () => {
              setConfirmPub(false);
              const p = dirty || !lid ? await save(true) : meta;
              const r = await api.post(`/api/staff/lessons/${p.lesson_id}/publish`);
              setMeta(r);
              toast("Published");
            })
          }
        />
      )}
    </>
  );
}

function Details({ f, upd, cats }: { f: L; upd: (p: Partial<L>) => void; cats: string[] }) {
  return (
    <div className="panel stack" style={{ maxWidth: 820 }}>
      <div className="grid2">
        <Field label="Title">
          <input type="text" value={f.title} onChange={(e) => upd({ title: e.target.value })} />
        </Field>
        <Field label="Category" hint="Type a new name to make a new category.">
          <input type="text" list="cats" value={f.category} onChange={(e) => upd({ category: e.target.value })} />
          <datalist id="cats">
            {cats.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </Field>
        <Field label="Type">
          <select value={f.type} onChange={(e) => upd({ type: e.target.value as L["type"], ...(e.target.value === "video_review" ? { audio_source: "none", category: f.category || "Final review" } : {}) })}>
            <option value="practice">Sentences (practice)</option>
            <option value="conversation">Conversation (A and B, with role-play)</option>
            <option value="video_review">Video review (final lesson)</option>
          </select>
        </Field>
        <Field label="Difficulty">
          <select value={f.difficulty} onChange={(e) => upd({ difficulty: e.target.value })}>
            <option>Beginner</option>
            <option>Intermediate</option>
            <option>Advanced</option>
          </select>
        </Field>
        {f.type !== "video_review" && (
          <Field label="Audio">
            <select value={f.audio_source} onChange={(e) => upd({ audio_source: e.target.value as L["audio_source"] })}>
              <option value="tts">George's voice (made by the app)</option>
              <option value="mp3">My own MP3</option>
              <option value="none">No audio (text only)</option>
            </select>
          </Field>
        )}
        {f.audio_source === "mp3" && (
          <Field label="Accent of the MP3">
            <select value={f.accent || ""} onChange={(e) => upd({ accent: e.target.value || null })}>
              <option value="">Not set</option>
              <option>British</option>
              <option>American</option>
              <option>Indian</option>
              <option>Other</option>
            </select>
          </Field>
        )}
      </div>
      {f.audio_source === "mp3" && (
        <label className="checkbox">
          <input type="checkbox" checked={!!f.also_tts} onChange={(e) => upd({ also_tts: e.target.checked })} />
          Also make George's voices (English and Arabic). Students can then choose your recording or George.
        </label>
      )}
      <Field label="Description" hint="Shown under the title.">
        <input type="text" value={f.description || ""} onChange={(e) => upd({ description: e.target.value })} />
      </Field>
      {f.type === "video_review" && (
        <Field label="Speaking prompt" hint="What the student talks about in the video, for 1–2 minutes.">
          <textarea value={f.video_prompt || ""} onChange={(e) => upd({ video_prompt: e.target.value })} />
        </Field>
      )}
      {f.type === "conversation" && f.audio_source === "none" && <Banner kind="info">A conversation with no audio has Practice only: role-play needs a voice for the other speaker.</Banner>}
    </div>
  );
}

function Sentences({ f, upd }: { f: L; upd: (p: Partial<L>) => void }) {
  const [paste, setPaste] = useState("");
  const conv = f.type === "conversation";
  const set = (i: number, p: Partial<S>) => upd({ sentences: f.sentences.map((s, j) => (j === i ? { ...s, ...p } : s)) });
  const move = (i: number, d: number) => {
    const s = [...f.sentences];
    const [x] = s.splice(i, 1);
    s.splice(i + d, 0, x);
    upd({ sentences: s });
  };
  const merge = (i: number) => {
    const s = [...f.sentences];
    s[i] = { ...s[i], text: `${s[i].text} ${s[i + 1].text}`, end_ms: s[i + 1].end_ms };
    s.splice(i + 1, 1);
    upd({ sentences: s });
  };
  const splitAt = (i: number) => {
    const t = f.sentences[i].text;
    const m = /^(.+?[.?!,])\s+(.+)$/.exec(t);
    if (!m) return;
    const s = [...f.sentences];
    s.splice(i, 1, { ...s[i], text: m[1], end_ms: null }, { text: m[2], speaker: s[i].speaker, start_ms: null, end_ms: s[i].end_ms });
    upd({ sentences: s });
  };
  return (
    <div className="stack">
      <div className="panel stack">
        <h2>Paste the transcript</h2>
        <p className="muted small">
          The app splits it at full stops, question marks and exclamation marks.
          {conv && ' For a conversation, start each line with the speaker, like "Guest: …" or "A: …".'} Use {"{NAME}"} where the student says his own name.
        </p>
        <textarea value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={conv ? "Guest: Assalamu alaikum.\nStudent: Wa alaikum assalam. Welcome to our madrasah." : "Welcome to our madrasah. My name is {NAME}."} />
        <div className="row">
          <Button
            icon="plus"
            disabled={!paste.trim()}
            onClick={async () => {
              const out = await api.post<any[]>("/api/staff/split", { text: paste, conversation: conv });
              upd({ sentences: [...f.sentences, ...out.map((o) => ({ text: o.text, speaker: o.speaker, start_ms: null, end_ms: null }))] });
              setPaste("");
            }}
          >
            Add these sentences
          </Button>
          <Button icon="plus" kind="ghost" onClick={() => upd({ sentences: [...f.sentences, { text: "", speaker: conv ? "A" : null, start_ms: null, end_ms: null }] })}>
            Add one empty sentence
          </Button>
        </div>
      </div>
      <div className="panel">
        <h2>Sentences ({f.sentences.length})</h2>
        {f.sentences.map((s, i) => (
          <div key={i} className={"srow " + (conv ? "plainspk" : "plain")}>
            <strong>{i + 1}</strong>
            <input type="text" value={s.text} onChange={(e) => set(i, { text: e.target.value })} aria-label={`Sentence ${i + 1}`} />
            {conv && (
              <select value={s.speaker || "A"} onChange={(e) => set(i, { speaker: e.target.value })} aria-label="Speaker">
                <option>A</option>
                <option>B</option>
              </select>
            )}
            <div className="row" style={{ gap: 2, flexWrap: "nowrap" }}>
              <Button size="small" kind="ghost" title="Move up" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}>↑</Button>
              <Button size="small" kind="ghost" title="Join with the next sentence" disabled={i === f.sentences.length - 1} onClick={() => merge(i)}>Join</Button>
              <Button size="small" kind="ghost" title="Split at the first full stop or comma" onClick={() => splitAt(i)}>Split</Button>
              <Button size="small" kind="ghost" title="Delete" aria-label="Delete" icon="trash" onClick={() => upd({ sentences: f.sentences.filter((_, j) => j !== i) })} />
            </div>
          </div>
        ))}
        {!f.sentences.length && <p className="muted">No sentences yet.</p>}
      </div>
    </div>
  );
}

function AudioStep({ f, upd, lid, meta, setMeta, save, dirty }: { f: L; upd: (p: Partial<L>) => void; lid?: number; meta: any; setMeta: (m: any) => void; save: (q?: boolean) => Promise<any>; dirty: boolean }) {
  const a = useAction();
  const toast = useToast();
  const [status, setStatus] = useState<any>(meta?.audio || null);
  const [marking, setMarking] = useState<{ k: number; startNext: boolean } | null>(null);
  const markRef = useRef(marking);
  markRef.current = marking;
  const fRef = useRef(f);
  fRef.current = f;

  useEffect(() => {
    if (!lid) return;
    const poll = () => api.get(`/api/staff/lessons/${lid}/audio`).then(setStatus).catch(() => {});
    poll();
    const t = setInterval(poll, 2500);
    return () => clearInterval(t);
  }, [lid]);

  // tap-to-mark: Space sets the start, then the end, of each sentence in turn
  useEffect(() => {
    if (!marking) return;
    const k = (e: KeyboardEvent) => {
      if (e.code !== "Space") return;
      e.preventDefault();
      const m = markRef.current!;
      const t = Math.round(player.el.currentTime * 1000);
      const ss = [...fRef.current.sentences];
      if (m.startNext) {
        ss[m.k] = { ...ss[m.k], start_ms: t };
        setMarking({ k: m.k, startNext: false });
      } else {
        ss[m.k] = { ...ss[m.k], end_ms: t };
        if (m.k + 1 >= ss.length) {
          player.stop();
          setMarking(null);
        } else setMarking({ k: m.k + 1, startNext: true });
      }
      upd({ sentences: ss });
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [!!marking]);

  if (!lid) return <Banner kind="info">Save the lesson first (the Save button at the top).</Banner>;
  if (f.audio_source === "none") return <Banner kind="info">This lesson has no audio. Students read the sentences and record themselves.</Banner>;

  const mp3url = meta?.version_id ? `/api/media/mp3/${meta.version_id}` : null;
  const busy = status?.busy > 0;
  const makeAudio = () =>
    a.run(async () => {
      if (dirty) await save(true);
      setStatus(await api.post(`/api/staff/lessons/${lid}/make-audio`));
    });

  return (
    <div className="stack">
      {(f.audio_source === "tts" || (f.audio_source === "mp3" && f.also_tts)) && (
        <div className="panel stack">
          <h2>George's voice{f.audio_source === "mp3" ? " (as well as your MP3)" : ""}</h2>
          <p className="muted">The app makes a clip for every sentence. Speaker B in conversations uses Lewis. The Arabic voice set is made in the background after you publish.</p>
          {status && (
            <p>
              English voice: <strong>{status.english_ready}</strong> of {status.sentences} sentences ready. Arabic voice: {status.arabic_ready} ready.
            </p>
          )}
          <div className="row">
            <Button kind="primary" icon="speaker" onClick={makeAudio} disabled={a.busy || busy}>
              Make audio
            </Button>
            {busy && <Spinner label="Making the audio…" />}
          </div>
          {status?.errors?.length > 0 && <Banner kind="error">Some clips failed: {status.errors[0].error}</Banner>}
        </div>
      )}
      {f.audio_source === "mp3" && (
        <>
          <div className="panel stack">
            <h2>Lesson MP3</h2>
            {meta?.mp3 ? <p>MP3 uploaded ({((meta.mp3_ms || 0) / 1000).toFixed(1)} s).</p> : <p className="muted">No MP3 yet.</p>}
            <input
              type="file"
              accept="audio/mpeg,.mp3"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const fd = new FormData();
                fd.append("file", file);
                a.run(async () => {
                  if (dirty) await save(true);
                  await api.post(`/api/staff/lessons/${lid}/mp3`, fd);
                  setMeta(await api.get(`/api/staff/lessons/${lid}`));
                  toast("MP3 uploaded");
                });
              }}
            />
          </div>
          {meta?.mp3 && mp3url && (
            <div className="panel stack">
              <h2>Sentence times</h2>
              <p className="muted small">
                Type the start and end of each sentence in seconds, or press <strong>Tap to mark</strong>: the MP3 plays and you press <kbd>Space</kbd> at each sentence's start and end. "Suggest times" fills them using speech recognition; check them by playing each sentence.
              </p>
              <div className="row">
                {!marking ? (
                  <Button kind="blue" icon="play" onClick={() => { setMarking({ k: 0, startNext: true }); player.play({ url: mp3url, onEnd: () => setMarking(null) }); }}>
                    Tap to mark
                  </Button>
                ) : (
                  <>
                    <span className="tag amber">
                      Press Space at the {marking.startNext ? "start" : "end"} of sentence {marking.k + 1}
                    </span>
                    <Button icon="stop" onClick={() => { player.stop(); setMarking(null); }}>
                      Stop
                    </Button>
                  </>
                )}
                <Button
                  icon="refresh"
                  disabled={a.busy}
                  onClick={() =>
                    a.run(async () => {
                      if (dirty) await save(true);
                      const r = await api.post(`/api/staff/lessons/${lid}/suggest-times`);
                      const by: Record<number, any> = Object.fromEntries(r.suggestions.map((s: any) => [s.id, s]));
                      const cur = await api.get(`/api/staff/lessons/${lid}`);
                      upd({ sentences: cur.sentences.map((s: any) => ({ text: s.text, speaker: s.speaker, hint: s.hint, id: s.id, start_ms: by[s.id]?.start_ms ?? s.start_ms, end_ms: by[s.id]?.end_ms ?? s.end_ms })) });
                      toast(`Times found for ${r.found} of ${r.total} sentences. Please check them.`);
                    })
                  }
                >
                  Suggest times
                </Button>
              </div>
              {f.sentences.map((s, i) => (
                <div key={i} className="srow nospk" style={marking?.k === i ? { background: "var(--amber-bg)" } : undefined}>
                  <strong>{i + 1}</strong>
                  <span>{s.text}</span>
                  <input type="text" inputMode="decimal" aria-label="Start (s)" placeholder="start s" value={secs(s.start_ms)} onChange={(e) => upd({ sentences: f.sentences.map((x, j) => (j === i ? { ...x, start_ms: toMs(e.target.value) } : x)) })} />
                  <input type="text" inputMode="decimal" aria-label="End (s)" placeholder="end s" value={secs(s.end_ms)} onChange={(e) => upd({ sentences: f.sentences.map((x, j) => (j === i ? { ...x, end_ms: toMs(e.target.value) } : x)) })} />
                  <Button size="small" icon="play" disabled={s.start_ms == null || s.end_ms == null} onClick={() => player.play({ url: mp3url, startMs: s.start_ms, endMs: s.end_ms })}>
                    Play
                  </Button>
                </div>
              ))}
              <div className="row">
                <Button kind="primary" icon="save" disabled={a.busy} onClick={makeAudio}>
                  Save times and make word timings
                </Button>
                {status && <span className="muted small">{status.mp3_timed} of {status.sentences} sentences have word timings.</span>}
                {busy && <Spinner label="Working…" />}
              </div>
            </div>
          )}
        </>
      )}
      {a.error && <Banner kind="error">{a.error}</Banner>}
    </div>
  );
}

function Words({ f, upd }: { f: L; upd: (p: Partial<L>) => void }) {
  const set = (i: number, p: Partial<V>) => upd({ vocabulary: f.vocabulary.map((v, j) => (j === i ? { ...v, ...p } : v)) });
  return (
    <div className="panel">
      <h2>Vocabulary</h2>
      <p className="muted small">Each word gets a clip in George's voice when you press Make audio.</p>
      <div className="vrow small muted">
        <span>English word</span>
        <span>Arabic meaning</span>
        <span>Urdu meaning</span>
        <span>Example sentence</span>
        <span></span>
      </div>
      {f.vocabulary.map((v, i) => (
        <div className="vrow" key={i}>
          <input type="text" value={v.word} onChange={(e) => set(i, { word: e.target.value })} aria-label="Word" />
          <input type="text" lang="ar" dir="rtl" value={v.arabic || ""} onChange={(e) => set(i, { arabic: e.target.value })} aria-label="Arabic" />
          <input type="text" lang="ur" dir="rtl" value={v.urdu || ""} onChange={(e) => set(i, { urdu: e.target.value })} aria-label="Urdu" style={{ lineHeight: 1.6 }} />
          <input type="text" value={v.example || ""} onChange={(e) => set(i, { example: e.target.value })} aria-label="Example" />
          <Button kind="ghost" icon="trash" aria-label="Delete" onClick={() => upd({ vocabulary: f.vocabulary.filter((_, j) => j !== i) })} />
        </div>
      ))}
      <Button icon="plus" onClick={() => upd({ vocabulary: [...f.vocabulary, { word: "", arabic: null, urdu: null, example: null }] })}>
        Add a word
      </Button>
    </div>
  );
}

function renderMd(md: string): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inline = (s: string) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\*(?!\s)(.+?)(?<!\s)\*/g, "<em>$1</em>");
  const out: string[] = [];
  let list = false;
  for (const line of md.split("\n")) {
    const m = /^\s*[-•]\s+(.*)$/.exec(line);
    if (m) {
      if (!list) out.push("<ul>");
      list = true;
      out.push(`<li>${inline(m[1])}</li>`);
    } else {
      if (list) out.push("</ul>");
      list = false;
      if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
  }
  if (list) out.push("</ul>");
  return out.join("");
}

function Guidance({ f, upd }: { f: L; upd: (p: Partial<L>) => void }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const wrap = (before: string, after = before) => {
    const t = ref.current!;
    const v = f.guidance_md || "";
    const [a, b] = [t.selectionStart, t.selectionEnd];
    upd({ guidance_md: v.slice(0, a) + before + v.slice(a, b) + after + v.slice(b) });
    setTimeout(() => t.focus(), 0);
  };
  const bullet = () => {
    const t = ref.current!;
    const v = f.guidance_md || "";
    const start = v.lastIndexOf("\n", t.selectionStart - 1) + 1;
    upd({ guidance_md: v.slice(0, start) + "- " + v.slice(start) });
  };
  return (
    <div className="grid2">
      <div className="panel">
        <h2>Guidance</h2>
        <p className="muted small">Notes on difficult words, pronunciation tips and context.</p>
        <div className="toolbar">
          <Button size="small" onClick={() => wrap("**")}>
            <strong>Bold</strong>
          </Button>
          <Button size="small" onClick={() => wrap("*")}>
            <em>Italic</em>
          </Button>
          <Button size="small" icon="list" onClick={bullet}>
            List
          </Button>
        </div>
        <textarea ref={ref} value={f.guidance_md || ""} onChange={(e) => upd({ guidance_md: e.target.value })} style={{ minHeight: 260 }} />
      </div>
      <div className="panel guidance">
        <h2>How students see it</h2>
        <div dangerouslySetInnerHTML={{ __html: renderMd(f.guidance_md || "") }} />
      </div>
    </div>
  );
}
