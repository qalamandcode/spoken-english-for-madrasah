import { useState } from "react";
import { api, mins, when } from "../api";
import { player } from "../audio";
import { go } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Loading, Tabs, useAction, useLoad, useToast } from "../ui";
import { Legend, SentenceText, useSentencePlayer } from "../student/sentence";

const PART: Record<string, string> = { practice: "Practice", roleplay: "Role-play", revise: "Revise", video: "Video" };

export function ReviewList({ studentId }: { studentId?: number }) {
  const [show, setShow] = useState<"unreviewed" | "new_reply" | "follow_up" | "all">("unreviewed");
  const s = useLoad(() => api.get<any[]>("/api/staff/review", { show, student_id: studentId }), [show, studentId]);
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Recordings to review</h1>
      </div>
      {studentId && (
        <Banner kind="info">
          Showing one student only. <a href="#/review">Show everyone</a>
        </Banner>
      )}
      <Tabs
        value={show}
        onChange={setShow}
        items={[
          ["unreviewed", "Not reviewed yet", "headphones"],
          ["new_reply", "New replies", "chat"],
          ["follow_up", "Practise again", "flag"],
          ["all", "All", "list"],
        ]}
      />
      <Loading s={s}>
        {(rows) =>
          rows.length ? (
            <div className="table-wrap">
              <table className="t">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Student</th>
                    <th>Lesson</th>
                    <th>Sentence</th>
                    <th>Part</th>
                    <th className="num">Attempt</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="click" onClick={() => go(`review/${r.id}`)}>
                      <td className="small">{when(r.started_at)}</td>
                      <td>
                        {r.full_name}
                        <div className="small muted">{r.code}</div>
                      </td>
                      <td>{r.lesson_title}</td>
                      <td className="small">{r.sentence_ord ? `${r.sentence_ord}. ${r.sentence_text}` : "—"}</td>
                      <td>{PART[r.part] || r.part}</td>
                      <td className="num">{r.attempt_no}</td>
                      <td>
                        {r.new_replies > 0 && <span className="tag blue">reply</span>} {r.follow_up ? <span className="tag amber">follow-up</span> : null}{" "}
                        {r.staff_comments > 0 && <span className="tag">reviewed</span>} {r.archived_at && <span className="tag grey">archived</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty">Nothing here.</div>
          )
        }
      </Loading>
    </>
  );
}

export function ReviewDetail({ id }: { id: number }) {
  const s = useLoad(() => api.get(`/api/staff/recordings/${id}`), [id]);
  const [body, setBody] = useState("");
  const [follow, setFollow] = useState(false);
  const [playing, setPlaying] = useState<number | null>(null);
  const a = useAction();
  const toast = useToast();
  const sp = useSentencePlayer(undefined, "teacher");
  const playRec = (rid: number, url: string) => {
    setPlaying(rid);
    player.play({ url, onEnd: () => setPlaying(null) }).catch(() => setPlaying(null));
  };
  return (
    <Loading s={s}>
      {(d) => {
        const r = d.recording;
        return (
          <>
            <div className="page-head">
              <div className="grow">
                <a href="#/review" className="small">
                  <Icon name="arrowleft" size={16} /> Recordings to review
                </a>
                <h1>
                  {r.full_name} <span className="muted" style={{ fontSize: 18 }}>{r.code}</span>
                </h1>
                <div className="muted">
                  {r.lesson_title} (version {r.version_no}), {PART[r.part] || r.part}
                  {r.sentence_ord ? `, sentence ${r.sentence_ord}` : ""}, attempt {r.attempt_no}, {when(r.started_at)}, {mins(r.duration_ms)}
                </div>
              </div>
              {r.archived_at && (
                <Button icon="restore" onClick={() => a.run(async () => { await api.post(`/api/staff/recordings/${id}/restore`); toast("Recording restored"); s.reload(); })}>
                  Restore from archive
                </Button>
              )}
            </div>
            {r.archived_at && <Banner kind="warn">The student deleted this recording. It is in the archive.</Banner>}
            {r.kind === "video" || d.video_review ? (
              <div className="panel stack">
                {d.audio && <video className="rec" src={d.audio} controls />}
                {d.video_review && (
                  <>
                    {d.video_review.notes_body && (
                      <p>
                        <strong>Body language notes:</strong> {d.video_review.notes_body}
                      </p>
                    )}
                    {d.video_review.notes_voice && (
                      <p>
                        <strong>Voice and words notes:</strong> {d.video_review.notes_voice}
                      </p>
                    )}
                    {d.video_review.rerecord_id && (
                      <>
                        <h3>Recorded again</h3>
                        <video className="rec" src={`/api/media/recording/${d.video_review.rerecord_id}`} controls />
                      </>
                    )}
                  </>
                )}
              </div>
            ) : (
              <div className="sentence-card">
                {r.sentence_text && (
                  <SentenceText
                    text={r.sentence_text}
                    now={sp.playingId ? sp.now : -1}
                    check={d.check?.status === "done" ? d.check.words : null}
                    onWord={d.lesson_sentence && d.check?.status === "done" ? (i) => sp.playWord(d.lesson_sentence, i) : undefined}
                  />
                )}
                <div className="controls">
                  {d.audio && (
                    <Button kind="rec" size="big" icon={playing === id ? "stop" : "play"} onClick={() => (playing === id ? (player.stop(), setPlaying(null)) : playRec(id, d.audio))}>
                      Student's recording
                    </Button>
                  )}
                  {d.lesson_sentence?.audio && (
                    <Button kind="blue" size="big" icon="play" onClick={() => sp.play(d.lesson_sentence)}>
                      Lesson audio
                    </Button>
                  )}
                </div>
                {d.check?.status === "done" && (
                  <div style={{ marginTop: 10 }}>
                    <Legend />
                    {d.check.transcript && <p className="small muted">The app heard: "{d.check.transcript}"</p>}
                  </div>
                )}
                {d.check?.no_speech && <Banner kind="warn">The app heard no speech in this recording.</Banner>}
              </div>
            )}
            {!!d.other_attempts.length && (
              <div className="panel">
                <h3>Other attempts at this sentence</h3>
                <div className="row">
                  {d.other_attempts.map((o: any) => (
                    <Button key={o.id} size="small" icon={playing === o.id ? "stop" : "play"} onClick={() => (playing === o.id ? (player.stop(), setPlaying(null)) : playRec(o.id, o.audio))}>
                      Attempt {o.attempt_no}
                    </Button>
                  ))}
                  <Button size="small" kind="ghost" onClick={() => go(`review/${d.other_attempts[0].id}`)}>
                    Open
                  </Button>
                </div>
              </div>
            )}
            <div className="panel stack">
              <h2>Feedback</h2>
              {d.thread.length ? (
                d.thread.map((m: any) => (
                  <div key={m.id} className="panel tight" style={{ background: m.from_staff ? "var(--green-soft)" : "#fff", marginLeft: m.from_staff ? 0 : 40 }}>
                    <div className="small muted">
                      {m.from_staff ? m.staff_name : `${m.student_name} (student)`}, {when(m.created_at)} {m.follow_up ? <span className="tag amber">practise again</span> : null}{" "}
                      {m.from_staff && (m.seen_by_student_at ? <span className="tag">read</span> : <span className="tag grey">not read yet</span>)}
                    </div>
                    <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div>
                  </div>
                ))
              ) : (
                <p className="muted">No comments yet.</p>
              )}
              <textarea placeholder="Write a comment for the student" value={body} onChange={(e) => setBody(e.target.value)} />
              <label className="checkbox">
                <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> Ask the student to practise this again
              </label>
              {a.error && <Banner kind="error">{a.error}</Banner>}
              <div className="row">
                <Button
                  kind="primary"
                  icon="chat"
                  disabled={!body.trim() || a.busy}
                  onClick={() =>
                    a.run(async () => {
                      await api.post(`/api/staff/recordings/${id}/feedback`, { body, follow_up: follow });
                      setBody("");
                      setFollow(false);
                      toast("Comment sent");
                      s.reload();
                    })
                  }
                >
                  Send comment
                </Button>
                {d.thread.some((m: any) => m.follow_up) && (
                  <Button onClick={() => a.run(async () => { await api.post(`/api/staff/recordings/${id}/follow-up`, undefined, { on: false }); s.reload(); })}>
                    Clear "practise again"
                  </Button>
                )}
              </div>
            </div>
          </>
        );
      }}
    </Loading>
  );
}

export function VideoReviews() {
  const s = useLoad(() => api.get<any[]>("/api/staff/video-reviews"));
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Video reviews</h1>
      </div>
      <Loading s={s}>
        {(rows) =>
          rows.length ? (
            <table className="t">
              <thead>
                <tr>
                  <th>Sent</th>
                  <th>Student</th>
                  <th className="num">Attempt</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="click" onClick={() => go(`review/${r.video_id}`)}>
                    <td>{when(r.submitted_at)}</td>
                    <td>
                      {r.full_name} <span className="muted small">{r.code}</span>
                    </td>
                    <td className="num">{r.attempt_no}</td>
                    <td>{r.comments ? <span className="tag">commented</span> : <span className="tag amber">waiting</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="empty">No video reviews have been sent yet. The video review is optional for students.</div>
          )
        }
      </Loading>
    </>
  );
}
