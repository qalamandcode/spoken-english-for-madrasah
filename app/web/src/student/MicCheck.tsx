import { useEffect, useRef, useState } from "react";
import { api, uuid } from "../api";
import { event, listMics, micErrorText, micId, player, Recorder, setMicId, uploadRecording } from "../audio";
import { Help, useMe } from "../App";
import { Banner, Button, Field, Spinner } from "../ui";

/** Choose the microphone, record 3 seconds, play it back. The server says whether it heard speech. */
export function MicCheck() {
  const { refresh } = useMe();
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [mic, setMic] = useState(micId() || "");
  const [state, setState] = useState<"idle" | "rec" | "checking" | "done">("idle");
  const [level, setLevel] = useState(0);
  const [url, setUrl] = useState<string | null>(null);
  const [heard, setHeard] = useState<boolean | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const raf = useRef(0);

  const loadMics = () =>
    listMics()
      .then(setMics)
      .catch(() => {});
  useEffect(() => {
    // labels only appear after permission: ask once quietly
    navigator.mediaDevices
      ?.getUserMedia({ audio: true })
      .then((s) => {
        s.getTracks().forEach((t) => t.stop());
        loadMics();
      })
      .catch((e) => setErr(micErrorText(e).text));
    return () => cancelAnimationFrame(raf.current);
  }, []);

  const run = async () => {
    setErr(null);
    setHeard(null);
    setUrl(null);
    if (mic) setMicId(mic);
    const r = new Recorder();
    try {
      await r.start({ capMs: 3500 });
    } catch (e) {
      setErr(micErrorText(e).text);
      return;
    }
    setState("rec");
    // level meter
    const ctx = new AudioContext();
    const an = ctx.createAnalyser();
    ctx.createMediaStreamSource(r.stream!).connect(an);
    const buf = new Uint8Array(an.fftSize);
    let peak = 0;
    const loop = () => {
      an.getByteTimeDomainData(buf);
      let m = 0;
      for (const v of buf) m = Math.max(m, Math.abs(v - 128));
      peak = Math.max(peak, m);
      setLevel(m / 128);
      raf.current = requestAnimationFrame(loop);
    };
    loop();
    const res = await new Promise<any>((ok) => setTimeout(() => r.stop().then(ok), 3000));
    cancelAnimationFrame(raf.current);
    ctx.close();
    setLevel(0);
    if (!res) return setState("idle");
    setUrl(URL.createObjectURL(res.blob));
    setState("checking");
    try {
      const out = await uploadRecording({ client_uuid: uuid(), part: "mic_test", kind: "audio", outcome: "success", duration_ms: res.durationMs }, res.blob);
      let chk = out.check;
      for (let i = 0; i < 20 && chk?.status === "queued"; i++) {
        await new Promise((ok) => setTimeout(ok, 600));
        chk = (await api.get(`/api/recordings/${out.id}`)).check;
      }
      const ok = chk?.status === "done" ? !chk.no_speech : peak > 12;
      setHeard(ok);
      if (ok) {
        await api.put("/api/me/prefs", { mic_checked: true });
        event("mic_check", undefined, { ok: true });
        refresh();
      }
    } catch {
      setHeard(peak > 12);
    }
    setState("done");
  };

  return (
    <>
      <div className="page-head">
        <h1 className="grow">Microphone check</h1>
      </div>
      <div className="panel stack" style={{ maxWidth: 680 }}>
        <Help k="mic_check" />
        <Field label="Microphone">
          <select value={mic} onChange={(e) => setMic(e.target.value)} onFocus={loadMics}>
            <option value="">The computer's default microphone</option>
            {mics.map((m) => (
              <option key={m.deviceId} value={m.deviceId}>
                {m.label || "Microphone"}
              </option>
            ))}
          </select>
        </Field>
        <div className="row">
          <Button kind={"rec" + (state === "rec" ? " on" : "")} size="big" icon="mic" onClick={run} disabled={state === "rec" || state === "checking"}>
            {state === "rec" ? "Speak now: say your name" : "Record 3 seconds"}
          </Button>
          <div style={{ flex: 1, height: 14, background: "#e5ebe7", borderRadius: 7, overflow: "hidden" }} aria-label="Sound level">
            <div style={{ width: `${Math.min(100, level * 220)}%`, height: "100%", background: "var(--green)", transition: "width .05s" }} />
          </div>
        </div>
        {state === "checking" && <Spinner label="Listening to your recording…" />}
        {url && (
          <div>
            <Button icon="play" onClick={() => player.play({ url })}>
              Play it back
            </Button>
          </div>
        )}
        {heard === true && <Banner kind="ok">Your microphone works. You are ready to practise.</Banner>}
        {heard === false && (
          <Banner kind="warn" icon="mic">
            <Help k="mic_trouble" />
          </Banner>
        )}
        {err && <Banner kind="error">{err}</Banner>}
      </div>
    </>
  );
}
