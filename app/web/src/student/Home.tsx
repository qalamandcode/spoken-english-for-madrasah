import { api, mins, when } from "../api";
import { go, Help, useMe } from "../App";
import { Icon } from "../icons";
import { Banner, Button, Loading, Stat, useLoad } from "../ui";

export function Dashboard({ unread }: { unread: number }) {
  const { me } = useMe();
  const s = useLoad(() => api.get("/api/my/summary"), [unread]);
  if (!me || me.kind !== "student") return null;
  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>Assalamu alaikum, {me.full_name.split(" ")[0]}</h1>
          <div className="muted">
            Student ID {me.student_id}, {me.madrasa}
          </div>
        </div>
        <Button kind="primary" size="big" icon="book" onClick={() => go("lessons")}>
          Go to lessons
        </Button>
      </div>
      <Help k="dashboard" />
      {!me.mic_checked && (
        <Banner kind="info" icon="mic">
          Check your microphone once before you start. <a href="#/mic">Open the microphone check</a>
        </Banner>
      )}
      {unread > 0 && (
        <Banner kind="warn" icon="bell">
          Your teacher has written {unread} new comment{unread > 1 ? "s" : ""}. <a href="#/feedback">Read the feedback</a>
        </Banner>
      )}
      <Loading s={s}>
        {(d) => (
          <>
            <div className="stats">
              <Stat k="Lessons practised" v={d.totals.lessons_practised} />
              <Stat k="Listening time" v={mins(d.totals.listen_ms)} />
              <Stat k="Recordings" v={d.totals.rec_count} />
              <Stat k="Practice this week" v={mins(d.totals.active_ms_7d)} />
            </div>
            <div className="panel">
              <h2>Recent practice</h2>
              {d.recent.length ? (
                <table className="t">
                  <thead>
                    <tr>
                      <th>When</th>
                      <th>Lesson</th>
                      <th className="num">Time</th>
                      <th className="num">Recordings</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.recent.map((r: any, i: number) => (
                      <tr key={i} className="click" onClick={() => go(`lessons/${r.lesson_id}`)}>
                        <td>{when(r.opened_at)}</td>
                        <td>{r.title}</td>
                        <td className="num">{mins(r.session_ms)}</td>
                        <td className="num">{r.recordings}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="muted">Nothing yet. Open a lesson to begin.</p>
              )}
            </div>
          </>
        )}
      </Loading>
    </>
  );
}

const TYPE: Record<string, [string, string]> = {
  practice: ["Sentences", "list"],
  conversation: ["Conversation", "chat"],
  video_review: ["Video review", "video"],
};

export function Lessons() {
  const s = useLoad(() => api.get("/api/categories"));
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Lessons</h1>
      </div>
      <Help k="lesson" />
      <Loading s={s}>
        {(cats: any[]) =>
          cats.length ? (
            cats.map((c) => (
              <section key={c.id} style={{ marginBottom: 26 }}>
                <h2>{c.name}</h2>
                <div className="lesson-cards">
                  {c.lessons.map((l: any) => (
                    <button key={l.id} className="lesson-card" onClick={() => go(l.type === "video_review" ? `video/${l.id}` : `lessons/${l.id}`)}>
                      <span className="row" style={{ gap: 6 }}>
                        <Icon name={TYPE[l.type][1]} size={18} />
                        <span className="small muted">{TYPE[l.type][0]}</span>
                        <span className="tag grey" style={{ marginLeft: "auto" }}>
                          {l.difficulty}
                        </span>
                      </span>
                      <span className="t">{l.title}</span>
                      {l.description && <span className="small muted">{l.description}</span>}
                      <span className="small" style={{ marginTop: "auto", color: l.recordings ? "var(--green)" : "var(--ink-2)" }}>
                        {l.type === "video_review" ? (l.visits ? "Started" : "Optional") : l.recordings ? `${l.recordings} recordings` : "Not started"}
                      </span>
                    </button>
                  ))}
                </div>
              </section>
            ))
          ) : (
            <div className="empty">No lessons are published yet. Your teacher will add them.</div>
          )
        }
      </Loading>
    </>
  );
}
