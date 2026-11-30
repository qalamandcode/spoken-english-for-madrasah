"""SQLite live store (ARCHITECTURE.md §5), through SQLAlchemy.

Schema changes are numbered SQL migrations in MIGRATIONS; `schema_version` records the
last one applied. Times are UTC ISO-8601 text; durations are integer milliseconds.
"""
from __future__ import annotations

import datetime as dt
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine

from . import config

_engine: Engine | None = None
_lock = threading.Lock()


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def engine() -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            path = config.CFG.data_root / "englishlab.db"
            _engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False,
                                                                       "timeout": 30})

            @event.listens_for(_engine, "connect")
            def _pragmas(dbapi_conn, _rec):
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.close()

            migrate(_engine)
        return _engine


def reset() -> None:
    """Forget the engine (tests, restore)."""
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None


@contextmanager
def tx() -> Iterator[Connection]:
    with engine().begin() as conn:
        yield conn


def rows(sql: str, conn: Connection | None = None, **params: Any) -> list[dict]:
    if conn is not None:
        return [dict(r._mapping) for r in conn.execute(text(sql), params)]
    with engine().connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), params)]


def row(sql: str, conn: Connection | None = None, **params: Any) -> dict | None:
    r = rows(sql, conn, **params)
    return r[0] if r else None


def scalar(sql: str, conn: Connection | None = None, **params: Any) -> Any:
    r = row(sql, conn, **params)
    return next(iter(r.values())) if r else None


def run(sql: str, conn: Connection | None = None, **params: Any) -> int | None:
    """Execute one statement; returns lastrowid."""
    if conn is not None:
        return conn.execute(text(sql), params).lastrowid
    with tx() as c:
        return c.execute(text(sql), params).lastrowid


DEFAULT_SETTINGS = {
    "max_recording_s": "180",
    "idle_timeout_s": "120",
    "session_timeout_min": "30",
    "disk_low_pct": "80",
    "disk_critical_pct": "95",
    "video_height": "480",
    "asr_model": "base.en",
    "asr_workers": "2",
    "low_practice_minutes_per_week": "30",
    "prob_ok": "0.45",
    "tts_speed": "0.9",
    "silma_enabled": "0",
}

MIGRATIONS: list[str] = [
    # 1: the schema of ARCHITECTURE.md §5, plus session and job tables
    """
CREATE TABLE staff (
  id           INTEGER PRIMARY KEY,
  display_name TEXT NOT NULL UNIQUE,
  pin_hash     TEXT NOT NULL,
  role         TEXT NOT NULL CHECK (role IN ('admin','teacher')),
  failed_pins  INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  active       INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE student (
  id            INTEGER PRIMARY KEY,
  student_id    TEXT NOT NULL UNIQUE,
  full_name     TEXT NOT NULL,
  name_key      TEXT NOT NULL,
  dob           TEXT NOT NULL,
  father_name   TEXT,
  madrasa       TEXT NOT NULL,
  email         TEXT, phone TEXT,
  help_language TEXT NOT NULL DEFAULT 'en' CHECK (help_language IN ('en','ur','ta','te','kn','bn','hi')),
  voice_pref    TEXT NOT NULL DEFAULT 'kokoro' CHECK (voice_pref IN ('kokoro','silma')),
  active        INTEGER NOT NULL DEFAULT 1,
  mic_checked   INTEGER NOT NULL DEFAULT 0,
  created_by    INTEGER REFERENCES staff(id),
  created_at    TEXT NOT NULL
);
CREATE UNIQUE INDEX student_identity ON student(name_key, dob, IFNULL(father_name, ''));
CREATE INDEX student_name ON student(name_key);

CREATE TABLE session (
  token      TEXT PRIMARY KEY,
  kind       TEXT NOT NULL CHECK (kind IN ('student','staff')),
  user_id    INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  last_seen  TEXT NOT NULL
);

CREATE TABLE category (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, ord INTEGER NOT NULL
);
CREATE TABLE lesson (
  id          INTEGER PRIMARY KEY,
  category_id INTEGER NOT NULL REFERENCES category(id),
  ord         INTEGER NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('unpublished','published','archived')),
  current_version INTEGER,
  draft_version   INTEGER,
  duplicated_from INTEGER REFERENCES lesson(id),
  created_at  TEXT NOT NULL
);
CREATE TABLE lesson_version (
  id           INTEGER PRIMARY KEY,
  lesson_id    INTEGER NOT NULL REFERENCES lesson(id),
  version_no   INTEGER NOT NULL,
  title        TEXT NOT NULL,
  description  TEXT,
  type         TEXT NOT NULL CHECK (type IN ('practice','conversation','video_review')),
  difficulty   TEXT NOT NULL CHECK (difficulty IN ('Beginner','Intermediate','Advanced')),
  audio_source TEXT NOT NULL CHECK (audio_source IN ('tts','mp3','none')),
  accent       TEXT CHECK (accent IN ('British','American','Indian','Other')),
  mp3_path     TEXT,
  mp3_ms       INTEGER,
  guidance_md  TEXT,
  video_prompt TEXT,
  published_by INTEGER REFERENCES staff(id),
  published_at TEXT,
  UNIQUE (lesson_id, version_no)
);
CREATE TABLE sentence (
  id          INTEGER PRIMARY KEY,
  version_id  INTEGER NOT NULL REFERENCES lesson_version(id),
  ord         INTEGER NOT NULL,
  text        TEXT NOT NULL,
  speaker     TEXT CHECK (speaker IN ('A','B')),
  hint        TEXT,
  start_ms    INTEGER, end_ms INTEGER,
  word_times  TEXT,
  UNIQUE (version_id, ord)
);
CREATE TABLE vocabulary (
  id         INTEGER PRIMARY KEY,
  version_id INTEGER NOT NULL REFERENCES lesson_version(id),
  ord        INTEGER NOT NULL,
  word       TEXT NOT NULL,
  arabic     TEXT, urdu TEXT, example TEXT,
  audio_path TEXT
);
CREATE TABLE lesson_autosave (
  staff_id   INTEGER NOT NULL REFERENCES staff(id),
  lesson_key TEXT NOT NULL,
  payload    TEXT NOT NULL,
  saved_at   TEXT NOT NULL,
  PRIMARY KEY (staff_id, lesson_key)
);
CREATE TABLE alias (
  canonical TEXT NOT NULL, variant TEXT NOT NULL, PRIMARY KEY (canonical, variant)
);
CREATE TABLE sentence_audio (
  sentence_id INTEGER NOT NULL REFERENCES sentence(id),
  voice       TEXT NOT NULL CHECK (voice IN ('kokoro','silma')),
  audio_path  TEXT,
  audio_ms    INTEGER,
  word_times  TEXT,
  text_hash   TEXT,
  PRIMARY KEY (sentence_id, voice)
);
CREATE TABLE arabic_term (term TEXT PRIMARY KEY, arabic TEXT NOT NULL);
CREATE TABLE tts_lexicon (word TEXT PRIMARY KEY, respell TEXT NOT NULL);
CREATE TABLE help_text (
  key TEXT NOT NULL, lang TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY (key, lang)
);

CREATE TABLE recording (
  id          INTEGER PRIMARY KEY,
  client_uuid TEXT NOT NULL UNIQUE,
  student_id  INTEGER NOT NULL REFERENCES student(id),
  version_id  INTEGER REFERENCES lesson_version(id),
  sentence_id INTEGER REFERENCES sentence(id),
  part        TEXT NOT NULL CHECK (part IN ('practice','roleplay','revise','video','mic_test')),
  attempt_no  INTEGER NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('audio','video')),
  outcome     TEXT NOT NULL CHECK (outcome IN ('success','cancelled','failed')),
  fail_reason TEXT,
  path        TEXT,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  bytes       INTEGER NOT NULL DEFAULT 0,
  reply_to_feedback INTEGER REFERENCES feedback(id),
  started_at  TEXT NOT NULL,
  ended_at    TEXT,
  archived_at TEXT,
  deleted_at  TEXT
);
CREATE INDEX recording_student ON recording(student_id, version_id, sentence_id);
CREATE TABLE recognition (
  recording_id INTEGER PRIMARY KEY REFERENCES recording(id),
  status       TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','done','error')),
  transcript   TEXT,
  no_speech    INTEGER NOT NULL DEFAULT 0,
  asr_model    TEXT,
  aligner_ver  TEXT,
  latency_ms   INTEGER,
  error        TEXT
);
CREATE TABLE recognition_word (
  recording_id INTEGER REFERENCES recording(id),
  idx      INTEGER NOT NULL,
  expected TEXT NOT NULL,
  heard    TEXT,
  status   TEXT NOT NULL CHECK (status IN ('clear','unclear','not_heard','extra')),
  PRIMARY KEY (recording_id, idx)
);
CREATE TABLE feedback (
  id           INTEGER PRIMARY KEY,
  recording_id INTEGER NOT NULL REFERENCES recording(id),
  author_staff INTEGER REFERENCES staff(id),
  author_student INTEGER REFERENCES student(id),
  parent_id    INTEGER REFERENCES feedback(id),
  body         TEXT NOT NULL,
  follow_up    INTEGER NOT NULL DEFAULT 0,
  seen_by_student_at TEXT,
  seen_by_staff_at   TEXT,
  created_at   TEXT NOT NULL,
  CHECK ((author_staff IS NULL) <> (author_student IS NULL))
);
CREATE INDEX feedback_rec ON feedback(recording_id);

CREATE TABLE lesson_session (
  event_uuid  TEXT PRIMARY KEY,
  student_id  INTEGER NOT NULL REFERENCES student(id),
  version_id  INTEGER NOT NULL REFERENCES lesson_version(id),
  opened_at   TEXT NOT NULL,
  last_beat_at TEXT NOT NULL,
  active_ms   INTEGER NOT NULL DEFAULT 0,
  idle_ms     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX lesson_session_student ON lesson_session(student_id, opened_at);
CREATE TABLE playback (
  event_uuid   TEXT PRIMARY KEY,
  student_id   INTEGER NOT NULL REFERENCES student(id),
  version_id   INTEGER REFERENCES lesson_version(id),
  sentence_id  INTEGER REFERENCES sentence(id),
  part         TEXT NOT NULL,
  media_kind   TEXT NOT NULL CHECK (media_kind IN ('lesson','own_recording','own_video')),
  recording_id INTEGER REFERENCES recording(id),
  started_at   TEXT NOT NULL,
  played_ms    INTEGER NOT NULL DEFAULT 0,
  completed    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX playback_student ON playback(student_id, started_at);
CREATE TABLE event (
  event_uuid TEXT PRIMARY KEY,
  student_id INTEGER REFERENCES student(id),
  staff_id   INTEGER REFERENCES staff(id),
  type       TEXT NOT NULL,
  version_id INTEGER,
  payload    TEXT,
  ts         TEXT NOT NULL
);
CREATE INDEX event_student_ts ON event(student_id, ts);

CREATE TABLE video_review (
  id           INTEGER PRIMARY KEY,
  student_id   INTEGER NOT NULL REFERENCES student(id),
  version_id   INTEGER NOT NULL REFERENCES lesson_version(id),
  attempt_no   INTEGER NOT NULL,
  video_id     INTEGER REFERENCES recording(id),
  step_done    INTEGER NOT NULL DEFAULT 0,
  notes_body   TEXT,
  notes_voice  TEXT,
  rerecord_id  INTEGER REFERENCES recording(id),
  submitted_at TEXT,
  created_at   TEXT NOT NULL
);
CREATE TABLE setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE backup_log (
  id INTEGER PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id),
  destination TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  outcome TEXT CHECK (outcome IN ('ok','failed')), bytes INTEGER, note TEXT
);
CREATE TABLE staff_action (
  id INTEGER PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id),
  action TEXT NOT NULL, target TEXT, ts TEXT NOT NULL
);
CREATE TABLE job (
  id         INTEGER PRIMARY KEY,
  kind       TEXT NOT NULL,          -- 'tts_kokoro','tts_silma','mp3_timings','vocab_audio'
  target_id  INTEGER NOT NULL,
  status     TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','error')),
  error      TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX job_status ON job(status, kind);
""",
    # 2: SQL views shared by screens, reports and Excel (§5.6)
    """
CREATE VIEW v_listening AS
  SELECT student_id, version_id, sentence_id, part, started_at, played_ms, completed
  FROM playback WHERE media_kind = 'lesson';
CREATE VIEW v_recording_ok AS
  SELECT * FROM recording WHERE outcome = 'success' AND part != 'mic_test';
CREATE VIEW v_student_totals AS
  SELECT s.id AS student_id,
    (SELECT COUNT(*) FROM v_listening l WHERE l.student_id = s.id) AS listen_count,
    (SELECT IFNULL(SUM(played_ms),0) FROM v_listening l WHERE l.student_id = s.id) AS listen_ms,
    (SELECT COUNT(*) FROM v_recording_ok r WHERE r.student_id = s.id) AS rec_count,
    (SELECT IFNULL(SUM(duration_ms),0) FROM v_recording_ok r WHERE r.student_id = s.id) AS rec_ms,
    (SELECT COUNT(*) FROM recording r WHERE r.student_id = s.id AND r.outcome='cancelled') AS rec_cancelled,
    (SELECT COUNT(*) FROM recording r WHERE r.student_id = s.id AND r.outcome='failed') AS rec_failed,
    (SELECT COUNT(DISTINCT lv.lesson_id) FROM lesson_session ls JOIN lesson_version lv ON lv.id = ls.version_id
       WHERE ls.student_id = s.id) AS lessons_practised,
    (SELECT IFNULL(SUM(active_ms + idle_ms),0) FROM lesson_session ls WHERE ls.student_id = s.id) AS session_ms,
    (SELECT IFNULL(SUM(active_ms),0) FROM lesson_session ls WHERE ls.student_id = s.id) AS active_ms
      FROM student s;
""",
    # 3: MP3 lessons can also have George's voices; a student can prefer the teacher's recording
    """
ALTER TABLE lesson_version ADD COLUMN also_tts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE student ADD COLUMN teacher_audio INTEGER NOT NULL DEFAULT 1;
""",
    # 4: gentler "not clear" threshold for non-British accents (a changed setting is kept)
    """
UPDATE setting SET value = '0.45' WHERE key = 'prob_ok' AND value = '0.60';
""",
    # 5: students can no longer delete recordings (an edited help text is kept)
    """
UPDATE help_text SET text = 'All your recordings. Play them, compare two, or export.'
 WHERE key = 'recordings' AND lang = 'en' AND text = 'All your recordings. Play, compare two, export, or delete (your teacher can bring it back).';
""",
]


def migrate(eng: Engine) -> None:
    with eng.begin() as c:
        c.exec_driver_sql("CREATE TABLE IF NOT EXISTS schema_version (v INTEGER NOT NULL)")
        cur = c.exec_driver_sql("SELECT MAX(v) FROM schema_version").scalar() or 0
        for i, script in enumerate(MIGRATIONS, 1):
            if i <= cur:
                continue
            raw = c.connection.dbapi_connection
            raw.executescript("BEGIN;" + script + f";INSERT INTO schema_version VALUES ({i});COMMIT;")
        for k, v in DEFAULT_SETTINGS.items():
            c.execute(text("INSERT OR IGNORE INTO setting(key, value) VALUES (:k, :v)"), {"k": k, "v": v})


def setting(key: str, default: str | None = None) -> str | None:
    v = scalar("SELECT value FROM setting WHERE key = :k", k=key)
    return v if v is not None else default


def setting_int(key: str) -> int:
    return int(float(setting(key, DEFAULT_SETTINGS.get(key, "0"))))


def setting_float(key: str) -> float:
    return float(setting(key, DEFAULT_SETTINGS.get(key, "0")))
