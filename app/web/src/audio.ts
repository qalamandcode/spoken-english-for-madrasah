// Audio playback with word highlighting, microphone/webcam recording, the IndexedDB upload
// queue (a recording is never lost or stored twice), and activity tracking.
import { api, uuid } from "./api";

export type WordTimes = [string, number, number][];

// ---------------- upload queue (IndexedDB) ----------------

type QueueItem = { id: string; url: string; kind: "form" | "json"; meta?: string; blob?: Blob; json?: unknown; tries: number };
const DB_NAME = "englishlab";
let dbp: Promise<IDBDatabase> | null = null;

function idb(): Promise<IDBDatabase> {
  if (!dbp)
    dbp = new Promise((res, rej) => {
      const r = indexedDB.open(DB_NAME, 1);
      r.onupgradeneeded = () => r.result.createObjectStore("queue", { keyPath: "id" });
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
  return dbp;
}

async function qput(item: QueueItem) {
  try {
    const d = await idb();
    await new Promise<void>((res, rej) => {
      const tx = d.transaction("queue", "readwrite");
      tx.objectStore("queue").put(item);
      tx.oncomplete = () => res();
      tx.onerror = () => rej(tx.error);
    });
  } catch {
    /* private mode: fall back to memory only */
  }
}
async function qdel(id: string) {
  try {
    const d = await idb();
    d.transaction("queue", "readwrite").objectStore("queue").delete(id);
  } catch {
    /* ignore */
  }
}
async function qall(): Promise<QueueItem[]> {
  try {
    const d = await idb();
    return await new Promise((res) => {
      const r = d.transaction("queue").objectStore("queue").getAll();
      r.onsuccess = () => res(r.result as QueueItem[]);
      r.onerror = () => res([]);
    });
  } catch {
    return [];
  }
}

async function send(item: QueueItem): Promise<any> {
  if (item.kind === "form") {
    const fd = new FormData();
    fd.append("meta", item.meta || "{}");
    if (item.blob) fd.append("file", item.blob, "rec.webm");
    return api.post(item.url, fd);
  }
  return api.post(item.url, item.json);
}

let flushing = false;
export async function flushQueue() {
  if (flushing) return;
  flushing = true;
  try {
    for (const item of await qall()) {
      try {
        await send(item);
        await qdel(item.id);
      } catch (e: any) {
        // 4xx other than 401/408/429 will never succeed: drop it so the queue does not jam
        if (e?.status && e.status >= 400 && e.status < 500 && ![401, 408, 429].includes(e.status)) await qdel(item.id);
      }
    }
  } finally {
    flushing = false;
  }
}
setInterval(flushQueue, 8000);
window.addEventListener("online", flushQueue);

/** Upload a recording. It is saved in IndexedDB first, so a network drop loses nothing. */
export async function uploadRecording(meta: Record<string, unknown>, blob: Blob | null): Promise<any> {
  const item: QueueItem = { id: String(meta.client_uuid), url: "/api/recordings", kind: "form", meta: JSON.stringify(meta), blob: blob || undefined, tries: 0 };
  await qput(item);
  try {
    const r = await send(item);
    await qdel(item.id);
    return r;
  } catch (e: any) {
    if (e?.status && e.status >= 400 && e.status < 500 && ![401, 408, 429].includes(e.status)) {
      await qdel(item.id);
      throw e;
    }
    throw new Error("The recording is saved on this PC and will upload when the server is reachable.");
  }
}

let trackingOn = false;
/** Activity is recorded for students only (teachers' previews are not counted). */
export function setTracking(on: boolean) {
  trackingOn = on;
}

/** Post an activity record; queued for retry if the server cannot be reached. */
export function track(url: string, body: unknown) {
  if (!trackingOn) return;
  const item: QueueItem = { id: uuid(), url, kind: "json", json: body, tries: 0 };
  send(item).catch((e) => {
    if (!e?.status || e.status >= 500) qput(item);
  });
}

// ---------------- playback with highlighting ----------------

/** Silence before audio and before "speak now", so the first word is never clipped. */
export const LEAD_MS = 300;
const wait = (ms: number) => new Promise<void>((res) => window.setTimeout(res, ms));

// An open, silent AudioContext wakes the sound card before the clip starts.
let wake: AudioContext | null = null;
function wakeSpeakers() {
  try {
    if (!wake) wake = new AudioContext();
    wake.resume().catch(() => {});
  } catch {
    /* the silent wait still applies */
  }
}

export type PlayOpts = {
  url: string;
  startMs?: number | null;
  endMs?: number | null;
  wordTimes?: WordTimes | null;
  onWord?: (i: number) => void;
  onEnd?: (completed: boolean) => void;
  track?: { version_id?: number; sentence_id?: number; part: string; media_kind?: string; recording_id?: number };
};

class Player {
  el = new Audio();
  raf = 0;
  cur: PlayOpts | null = null;
  playedMs = 0;
  lastT = 0;
  eventId = "";
  startedAt = "";
  /** Stops audio that does not go through the <audio> element (Mix & hear). */
  extraStop: (() => void) | null = null;
  /** The second <audio> element, used only while the app's voice goes into a recording. */
  private mixed: { el: HTMLAudioElement; node: MediaElementAudioSourceNode } | null = null;

  /** Play through the speakers and also into `dest`. Returns the function that undoes it. */
  routeInto(ctx: AudioContext, dest: AudioNode): () => void {
    if (!this.mixed) {
      const el = new Audio();
      const node = ctx.createMediaElementSource(el);
      node.connect(ctx.destination);
      this.mixed = { el, node };
    }
    const { el, node } = this.mixed;
    this.stop(false);
    const plain = this.el === el ? null : this.el;
    this.el = el;
    node.connect(dest);
    return () => {
      node.disconnect(dest);
      if (!plain || this.el !== el) return;
      this.stop(false);
      this.el = plain;
    };
  }

  play(o: PlayOpts): Promise<void> {
    this.stop(false);
    this.cur = o;
    this.playedMs = 0;
    this.eventId = uuid();
    this.startedAt = new Date().toISOString();
    const el = this.el;
    if (!el.src.endsWith(o.url)) el.src = o.url;
    el.preload = "auto";
    const start = (o.startMs || 0) / 1000;
    wakeSpeakers();
    el.pause();
    const go = async () => {
      await wait(LEAD_MS);
      if (this.cur !== o) return; // stopped or replaced during the lead-in
      el.currentTime = start;
      this.lastT = start;
      await el.play();
      if (this.cur === o) {
        cancelAnimationFrame(this.raf);
        this.tick();
      }
    };
    el.onended = () => this.finish(true);
    el.onerror = () => this.finish(false);
    const p = el.readyState >= 1 ? go() : new Promise<void>((res, rej) => {
      el.onloadedmetadata = () => go().then(res, rej);
    });
    return p.catch((e) => {
      if (this.cur === o) this.finish(false);
      throw e;
    });
  }

  tick = () => {
    const o = this.cur;
    if (!o) return;
    const el = this.el;
    const t = el.currentTime;
    if (!el.paused && t > this.lastT && t - this.lastT < 1) this.playedMs += (t - this.lastT) * 1000;
    this.lastT = t;
    const rel = t * 1000 - (o.startMs || 0);
    if (o.wordTimes && o.onWord) {
      let idx = -1;
      for (let i = 0; i < o.wordTimes.length; i++) if (rel >= o.wordTimes[i][1] - 30) idx = i;
      if (idx >= 0 && rel > o.wordTimes[o.wordTimes.length - 1][2] + 200) idx = -1;
      o.onWord(idx);
    }
    if (o.endMs != null && t * 1000 >= o.endMs) {
      this.finish(true);
      return;
    }
    this.raf = requestAnimationFrame(this.tick);
  };

  pause() {
    this.el.pause();
  }
  resume() {
    if (this.cur) this.el.play().catch(() => {});
  }
  get paused() {
    return this.el.paused;
  }

  finish(completed: boolean) {
    const o = this.cur;
    cancelAnimationFrame(this.raf);
    this.el.pause();
    this.cur = null;
    if (!o) return;
    o.onWord?.(-1);
    if (o.track) {
      track("/api/activity/playback", {
        event_uuid: this.eventId,
        started_at: this.startedAt,
        played_ms: Math.round(this.playedMs),
        completed,
        media_kind: o.track.media_kind || "lesson",
        ...o.track,
      });
    }
    o.onEnd?.(completed);
  }

  stop(report = true) {
    const x = this.extraStop;
    this.extraStop = null;
    x?.();
    if (this.cur) {
      if (report) this.finish(false);
      else {
        cancelAnimationFrame(this.raf);
        this.el.pause();
        const o = this.cur;
        this.cur = null;
        o.onWord?.(-1);
      }
    }
  }
}

export const player = new Player();

// ---------------- mix & hear: the lesson line and the student's recording together ----------------

export type MixPart = { url: string; startMs?: number | null; endMs?: number | null; track: NonNullable<PlayOpts["track"]> };

/** Where the speech starts (seconds), so the silence before it is skipped. */
function onset(buf: AudioBuffer, from: number, to: number): number {
  const x = buf.getChannelData(0);
  const step = Math.round(buf.sampleRate * 0.02);
  const levels: number[] = [];
  for (let i = Math.round(from * buf.sampleRate); i + step <= Math.min(x.length, to * buf.sampleRate); i += step) {
    let q = 0;
    for (let j = i; j < i + step; j++) q += x[j] * x[j];
    levels.push(Math.sqrt(q / step));
  }
  const max = levels.reduce((m, v) => Math.max(m, v), 0);
  const first = levels.findIndex((v) => v > max * 0.15);
  return Math.max(from, from + Math.max(0, first) * 0.02 - 0.05);
}

const decoded = new Map<string, AudioBuffer>();

/** A lesson file is used again and again, so it is downloaded and decoded only once. */
async function loadBuffer(ctx: AudioContext, url: string): Promise<AudioBuffer> {
  const hit = decoded.get(url);
  if (hit) return hit;
  const r = await fetch(url);
  if (!r.ok) throw new Error("audio " + r.status);
  const buf = await ctx.decodeAudioData(await r.arrayBuffer());
  if (decoded.size >= 8) decoded.delete(decoded.keys().next().value as string);
  decoded.set(url, buf);
  return buf;
}

/** The pause between the two voices in Mix & hear. */
const MIX_GAP_S = 0.5;

export async function playMix(lesson: MixPart, mine: MixPart, onEnd: () => void): Promise<void> {
  player.stop();
  wakeSpeakers();
  const ctx = wake;
  if (!ctx) throw new Error("This browser cannot mix audio.");
  const parts = [lesson, mine];
  const sources: AudioBufferSourceNode[] = [];
  const lengths: number[] = [];
  const starts: number[] = [];
  const startedAt = new Date().toISOString();
  let over = false;
  const finish = (completed: boolean) => {
    if (over) return;
    over = true;
    if (player.extraStop === cancel) player.extraStop = null;
    sources.forEach((s) => {
      s.onended = null;
      try {
        s.stop();
      } catch {
        /* never started */
      }
    });
    if (lengths.length) {
      parts.forEach((p, i) => {
        const heard = Math.min(ctx.currentTime - starts[i], lengths[i]);
        if (!(heard > 0)) return; // stopped before this part began
        track("/api/activity/playback", {
          event_uuid: uuid(),
          started_at: startedAt,
          played_ms: Math.round(heard * 1000),
          completed: completed || heard >= lengths[i],
          media_kind: "lesson",
          ...p.track,
        });
      });
    }
    onEnd();
  };
  const cancel = () => finish(false);
  player.extraStop = cancel;
  try {
    const bufs = await Promise.all(parts.map((p) => loadBuffer(ctx, p.url)));
    await ctx.resume();
    if (over) return;
    let at = ctx.currentTime + LEAD_MS / 1000; // the lesson voice first, then the student's
    let left = parts.length;
    parts.forEach((p, i) => {
      const buf = bufs[i];
      const end = p.endMs != null ? p.endMs / 1000 : buf.duration;
      const from = onset(buf, (p.startMs || 0) / 1000, end);
      // The lesson voice is lowered a little; a quiet microphone is raised.
      const gain = ctx.createGain();
      let gainValue = 0.7;
      if (i === 1) {
        const peak = buf.getChannelData(0).reduce((m, v) => Math.max(m, Math.abs(v)), 0);
        gainValue = Math.min(4, 0.8 / (peak || 1));
      }
      gain.gain.value = gainValue;
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(gain);
      gain.connect(ctx.destination);
      src.onended = () => {
        if (--left === 0) finish(true);
      };
      sources.push(src);
      lengths[i] = Math.max(0, end - from);
      starts[i] = at;
      src.start(at, from, lengths[i]);
      at += lengths[i] + MIX_GAP_S;
    });
  } catch (e) {
    finish(false);
    throw e;
  }
}

// ---------------- recording ----------------

export function micId(): string | undefined {
  try {
    return localStorage.getItem("el_mic") || undefined;
  } catch {
    return undefined;
  }
}
export function setMicId(id: string) {
  try {
    localStorage.setItem("el_mic", id);
  } catch {
    /* ignore */
  }
}

export async function listMics(): Promise<MediaDeviceInfo[]> {
  const all = await navigator.mediaDevices.enumerateDevices();
  return all.filter((d) => d.kind === "audioinput");
}

export type RecResult = { blob: Blob; durationMs: number; startedAt: string; endedAt: string };

export class Recorder {
  rec: MediaRecorder | null = null;
  stream: MediaStream | null = null;
  chunks: Blob[] = [];
  t0 = 0;
  startedAt = "";
  capTimer = 0;
  done: ((r: RecResult | null) => void) | null = null;
  cancelled = false;
  /** Disconnects the app's voice from this recording. */
  unmix: (() => void) | null = null;

  /** One sound track holding the microphone and the app's voice; the microphone alone if mixing cannot run. */
  private async withAppVoice(mic: MediaStream): Promise<MediaStream> {
    wakeSpeakers();
    const ctx = wake;
    if (!ctx) return mic;
    await Promise.race([ctx.resume().catch(() => {}), wait(1000)]);
    if (ctx.state !== "running") return mic;
    const dest = ctx.createMediaStreamDestination();
    const source = ctx.createMediaStreamSource(mic);
    source.connect(dest);
    const undo = player.routeInto(ctx, dest);
    this.unmix = () => {
      undo();
      source.disconnect();
    };
    return dest.stream;
  }

  async start(opts: { video?: boolean; height?: number; capMs: number; onCap?: () => void; preview?: HTMLVideoElement | null; appVoice?: boolean }) {
    const audio: MediaTrackConstraints = { echoCancellation: true, noiseSuppression: true };
    const mid = micId();
    if (mid) audio.deviceId = { ideal: mid };
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio,
      video: opts.video ? { height: { ideal: opts.height || 480 }, width: { ideal: Math.round(((opts.height || 480) * 4) / 3) }, frameRate: { ideal: 15 } } : false,
    });
    if (opts.preview) {
      opts.preview.srcObject = this.stream;
      opts.preview.muted = true;
      opts.preview.play().catch(() => {});
    }
    const mime = opts.video
      ? ["video/webm;codecs=vp8,opus", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m))
      : ["audio/webm;codecs=opus", "audio/webm"].find((m) => MediaRecorder.isTypeSupported(m));
    const input = opts.appVoice ? await this.withAppVoice(this.stream) : this.stream;
    this.rec = new MediaRecorder(input, mime ? { mimeType: mime, videoBitsPerSecond: 350_000 } : undefined);
    this.chunks = [];
    this.cancelled = false;
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.onstop = () => {
      const ended = new Date().toISOString();
      const durationMs = Date.now() - this.t0;
      this.stream?.getTracks().forEach((t) => t.stop());
      this.unmix?.();
      this.unmix = null;
      if (opts.preview) opts.preview.srcObject = null;
      const blob = new Blob(this.chunks, { type: this.rec?.mimeType || "audio/webm" });
      this.done?.(this.cancelled ? null : { blob, durationMs, startedAt: this.startedAt, endedAt: ended });
    };
    this.t0 = Date.now();
    this.startedAt = new Date().toISOString();
    this.rec.start(1000);
    this.capTimer = window.setTimeout(() => {
      opts.onCap?.();
      this.stop();
    }, opts.capMs + LEAD_MS);
    // A microphone delivers silence for its first moment: only then tell the student to speak.
    await wait(LEAD_MS);
  }

  elapsed() {
    return this.rec && this.rec.state === "recording" ? Date.now() - this.t0 : 0;
  }

  stop(): Promise<RecResult | null> {
    window.clearTimeout(this.capTimer);
    return new Promise((res) => {
      if (!this.rec || this.rec.state === "inactive") return res(null);
      this.done = res;
      this.rec.stop();
    });
  }

  cancel() {
    this.cancelled = true;
    return this.stop();
  }
}

export function micErrorText(e: any): { reason: string; text: string } {
  const n = e?.name || "";
  if (n === "NotAllowedError") return { reason: "no_permission", text: "The browser is not allowed to use the microphone. Click the lock icon in the address bar and allow the microphone." };
  if (n === "NotFoundError" || n === "OverconstrainedError") return { reason: "no_mic", text: "No microphone was found. Check that the headset is plugged in, then try again." };
  if (n === "NotReadableError") return { reason: "mic_busy", text: "The microphone is being used by another program. Close it and try again." };
  return { reason: "error", text: "The microphone could not start. Ask your teacher for help." };
}

// ---------------- lesson session activity ----------------

export class LessonActivity {
  id = uuid();
  lastInput = Date.now();
  lastBeat = Date.now();
  timer = 0;
  idleMs: number;

  constructor(public versionId: number, idleTimeoutS = 120) {
    this.idleMs = idleTimeoutS * 1000;
  }

  start() {
    track("/api/activity/session", { event_uuid: this.id, version_id: this.versionId });
    const mark = () => (this.lastInput = Date.now());
    this.mark = mark;
    ["pointerdown", "keydown", "mousemove", "wheel"].forEach((ev) => window.addEventListener(ev, mark, { passive: true }));
    this.timer = window.setInterval(() => this.beat(), 15000);
    document.addEventListener("visibilitychange", this.vis);
  }
  mark: () => void = () => {};
  vis = () => {
    if (document.visibilityState === "hidden") this.beat();
    else this.lastBeat = Date.now();
  };
  /** Playing audio or recording counts as activity even without input. */
  busy() {
    this.lastInput = Date.now();
  }
  beat() {
    const now = Date.now();
    const span = now - this.lastBeat;
    this.lastBeat = now;
    if (span <= 0) return;
    const visible = document.visibilityState === "visible";
    const active = visible && now - this.lastInput < this.idleMs ? span : 0;
    track("/api/activity/beat", { event_uuid: this.id, active_ms: active, idle_ms: span - active });
  }
  stop() {
    this.beat();
    window.clearInterval(this.timer);
    ["pointerdown", "keydown", "mousemove", "wheel"].forEach((ev) => window.removeEventListener(ev, this.mark));
    document.removeEventListener("visibilitychange", this.vis);
  }
}

export function event(type: string, version_id?: number, payload: Record<string, unknown> = {}) {
  track("/api/activity/events", { events: [{ event_uuid: uuid(), type, version_id, payload, ts: new Date().toISOString() }] });
}
