import { go } from "../App";
import { Banner, Button, Spinner, Stat } from "../ui";

export function StaffHome({ dash }: { dash: any }) {
  if (!dash) return <Spinner label="Loading…" />;
  const disk = dash.disk;
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Today in the lab</h1>
        <Button kind="primary" icon="headphones" onClick={() => go("review")}>
          Review recordings
        </Button>
      </div>
      {disk.level !== "normal" && (
        <Banner kind={disk.level === "critical" ? "error" : "warn"} icon="disk">
          The server disk is {disk.used_pct}% full ({disk.free_gb} GB free).{" "}
          {disk.level === "critical" ? "New recordings are blocked until space is freed." : "Plan to free space or move the data folder soon."}
        </Banner>
      )}
      {(dash.last_backup_days === null || dash.last_backup_days >= 7) && (
        <Banner kind="warn" icon="save">
          {dash.last_backup_days === null ? "No backup has been made yet." : `Last backup: ${dash.last_backup_days} days ago.`} <a href="#/backup">Back up now</a>
        </Banner>
      )}
      <div className="stats">
        <Stat k="Students practising today" v={dash.students_today} />
        <Stat k="Recordings today" v={dash.recordings_today} />
        <Stat k="New student replies" v={dash.new_replies} />
        <Stat k="Video reviews waiting" v={dash.video_reviews_waiting} />
        <Stat k="Low practice (7 days)" v={dash.low_practice} />
        <Stat k="Active students" v={dash.students} />
        <Stat k="Published lessons" v={dash.lessons_published} />
        <Stat k="Last backup" v={dash.last_backup_days === null ? "Never" : `${dash.last_backup_days} days ago`} />
      </div>
      {Object.keys(dash.audio_jobs || {}).length > 0 && (
        <Banner kind="info" icon="speaker">
          Lesson audio is being made in the background:{" "}
          {Object.entries(dash.audio_jobs)
            .map(([k, n]) => `${n} ${k === "tts_silma" ? "Arabic-voice clips" : k === "tts_kokoro" ? "English-voice clips" : k === "mp3_timings" ? "MP3 timings" : "word clips"}`)
            .join(", ")}
          .
        </Banner>
      )}
      <div className="row">
        <Button icon="users" onClick={() => go("students")}>Students</Button>
        <Button icon="book" onClick={() => go("lessons")}>Lessons</Button>
        <Button icon="chart" onClick={() => go("reports")}>Reports</Button>
        <Button icon="flag" onClick={() => go("reports/low")}>Low-practice list</Button>
      </div>
    </>
  );
}
