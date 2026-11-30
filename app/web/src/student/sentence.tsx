import React, { useEffect, useState } from "react";
import { player, WordTimes } from "../audio";

export type Sent = {
  id: number;
  ord: number;
  text: string;
  speaker: string | null;
  hint: string | null;
  audio: string | null;
  word_times: WordTimes | null;
  voice_used: string | null;
  audio_ms?: number;
  start_ms?: number | null;
  end_ms?: number | null;
  attempts?: number;
};

export type CheckWord = { word: string; status: "clear" | "unclear" | "not_heard"; heard?: string | null };

export function words(text: string): string[] {
  return text.replace(/\{\s*name\s*\}/gi, "{NAME}").split(/\s+/).filter(Boolean);
}

/** The sentence, word by word: the spoken word glows, checked words are amber/red. */
export function SentenceText(p: {
  text: string;
  now?: number;
  check?: CheckWord[] | null;
  small?: boolean;
  hidden?: boolean;
  onWord?: (i: number) => void;
}) {
  const ws = words(p.text);
  return (
    <p className={"sentence" + (p.small ? " small" : "") + (p.hidden ? " hidden-line" : "")} aria-live="off">
      {ws.map((w, i) => {
        const st = p.check?.[i]?.status;
        const cls = ["w", i === p.now ? "now" : "", st && st !== "clear" ? st : "", p.onWord ? "tap" : ""].join(" ");
        return (
          <React.Fragment key={i}>
            <span
              className={cls}
              onClick={p.onWord ? () => p.onWord!(i) : undefined}
              role={p.onWord ? "button" : undefined}
              tabIndex={p.onWord ? 0 : undefined}
              onKeyDown={p.onWord ? (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), p.onWord!(i)) : undefined}
              title={st === "unclear" ? "Not clear" : st === "not_heard" ? "Not heard" : undefined}
            >
              {w === "{NAME}" ? "(your name)" : w}
            </span>{" "}
          </React.Fragment>
        );
      })}
    </p>
  );
}

export function Legend() {
  return (
    <div className="legend">
      <span>
        <i style={{ background: "var(--amber-bg)", border: "1px solid #d9a227" }} /> Not clear
      </span>
      <span>
        <i style={{ background: "var(--red-bg)", border: "1px solid #c0352b" }} /> Not heard
      </span>
      <span>Plain words were heard clearly.</span>
    </div>
  );
}

/** Play a lesson sentence with word highlighting. */
export function useSentencePlayer(versionId: number | undefined, part: string) {
  const [now, setNow] = useState(-1);
  const [playingId, setPlayingId] = useState<number | null>(null);
  const [paused, setPaused] = useState(false);
  const [tapped, setTapped] = useState<{ id: number; i: number } | null>(null);
  useEffect(() => () => player.stop(), []);
  const play = (s: Sent, onEnd?: (completed: boolean) => void) => {
    if (!s.audio) return Promise.resolve();
    player.stop();
    setTapped(null);
    setPlayingId(s.id);
    setPaused(false);
    return player
      .play({
        url: s.audio,
        startMs: s.start_ms ?? null,
        endMs: s.end_ms ?? null,
        wordTimes: s.word_times,
        onWord: setNow,
        onEnd: (c) => {
          setPlayingId(null);
          setPaused(false);
          onEnd?.(c);
        },
        track: { version_id: versionId, sentence_id: s.id, part },
      })
      .catch(() => {
        setPlayingId(null);
      });
  };
  /** Play one word of the lesson audio (tap a highlighted word). */
  const playWord = (s: Sent, i: number) => {
    if (!s.audio || !s.word_times?.[i]) return;
    const base = s.start_ms || 0;
    const [, a, b] = s.word_times[i];
    player.stop(); // ends whatever is playing, so its buttons reset
    const mark = { id: s.id, i };
    setTapped(mark);
    const clear = () => setTapped((t) => (t === mark ? null : t));
    player
      .play({ url: s.audio, startMs: base + Math.max(0, a - 60), endMs: base + b + 120, onEnd: clear, track: { version_id: versionId, sentence_id: s.id, part: "word" } })
      .catch(clear);
  };
  const canTap = (s: Sent) => !!s.audio && !!s.word_times?.length;
  /** The word to light up in this sentence right now. */
  const nowFor = (s: Sent) => (tapped?.id === s.id ? tapped.i : playingId === s.id ? now : -1);
  const pause = () => {
    if (player.paused) {
      player.resume();
      setPaused(false);
    } else {
      player.pause();
      setPaused(true);
    }
  };
  const stop = () => {
    player.stop();
    setTapped(null);
    setPlayingId(null);
    setPaused(false);
  };
  return { now, nowFor, canTap, playingId, paused, play, playWord, pause, stop };
}
