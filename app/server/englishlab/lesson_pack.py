"""Lessons that ship with the install package.

    python -m englishlab.lesson_pack export <folder>     on the development PC

`export` writes the published lessons, their audio and the pronunciation word lists to a
folder. `load` runs at install time and fills an install that has no lessons yet. Only the
columns named here are copied, so staff, students, recordings, activity and settings can
never be in the folder.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from . import db, files, lessons

PACK_FILE = "pack.json"
VERSION = ("title", "description", "type", "difficulty", "audio_source", "accent", "mp3_path", "mp3_ms",
           "guidance_md", "video_prompt", "also_tts")
SENTENCE = ("ord", "text", "speaker", "hint", "start_ms", "end_ms", "word_times")
AUDIO = ("voice", "audio_path", "audio_ms", "word_times", "text_hash")
VOCAB = ("ord", "word", "arabic", "urdu", "example", "audio_path")
WORD_LISTS = {"arabic_term": ("term", "arabic"), "tts_lexicon": ("word", "respell"),
              "alias": ("canonical", "variant")}


def _cols(names) -> str:
    return ", ".join(names)


def _insert(table: str, data: dict, conn) -> int:
    return db.run(f"INSERT INTO {table}({_cols(data)}) VALUES ({_cols(':' + k for k in data)})", conn, **data)


def export(dest: Path) -> int:
    """Write the published lessons to `dest` (which is replaced). Returns the lesson count."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    out = []
    published = db.rows("""SELECT l.ord, l.current_version AS vid, c.name AS category
                           FROM lesson l JOIN category c ON c.id = l.category_id
                           WHERE l.status = 'published' ORDER BY c.ord, l.ord, l.id""")
    for n, les in enumerate(published, 1):
        def take(row: dict, key: str) -> None:
            """Copy the file a row points at into the pack and point the row at the copy."""
            if row[key]:
                name = f"files/{n:03d}/{Path(row[key]).name}"
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(files.abs_path(row[key]), dest / name)
                row[key] = name

        vid = les.pop("vid")
        v = db.row(f"SELECT {_cols(VERSION)} FROM lesson_version WHERE id = :v", v=vid)
        take(v, "mp3_path")
        sentences = []
        for s in db.rows(f"SELECT id, {_cols(SENTENCE)} FROM sentence WHERE version_id = :v ORDER BY ord", v=vid):
            s["audio"] = db.rows(f"SELECT {_cols(AUDIO)} FROM sentence_audio WHERE sentence_id = :s", s=s.pop("id"))
            for a in s["audio"]:
                take(a, "audio_path")
            sentences.append(s)
        vocab = db.rows(f"SELECT {_cols(VOCAB)} FROM vocabulary WHERE version_id = :v ORDER BY ord", v=vid)
        for w in vocab:
            take(w, "audio_path")
        out.append({**les, "version": v, "sentences": sentences, "vocabulary": vocab})
    words = {t: db.rows(f"SELECT {_cols(c)} FROM {t}") for t, c in WORD_LISTS.items()}
    cats = db.rows("SELECT name, ord FROM category ORDER BY ord, name")
    (dest / PACK_FILE).write_text(json.dumps({"categories": cats, "lessons": out, "words": words},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    return len(out)


def load(src: Path) -> int:
    """Add the packed lessons to an install that has none. Returns how many were added."""
    if not (src / PACK_FILE).exists():
        return 0
    pack = json.loads((src / PACK_FILE).read_text(encoding="utf-8"))
    with db.tx() as c:
        if db.scalar("SELECT COUNT(*) FROM lesson", c):
            return 0
        for table, cols in WORD_LISTS.items():
            for r in pack["words"][table]:
                db.run(f"INSERT OR REPLACE INTO {table}({_cols(cols)}) VALUES ({_cols(':' + k for k in cols)})",
                       c, **{k: r[k] for k in cols})
        for cat in pack["categories"]:          # all of them, so the order on screen is the same
            cid = lessons.get_or_create_category(cat["name"], c)
            db.run("UPDATE category SET ord = :o WHERE id = :i", c, o=cat["ord"], i=cid)
        for les in pack["lessons"]:
            cid = lessons.get_or_create_category(les["category"], c)
            lid = _insert("lesson", {"category_id": cid, "ord": les["ord"], "status": "published",
                                     "created_at": db.now()}, c)
            folder = files.content_dir(lid, 1)

            def put(row: dict, key: str) -> None:
                if row[key]:
                    target = folder / Path(row[key]).name
                    shutil.copy2(src / row[key], target)
                    row[key] = files.rel(target)

            v = les["version"]
            put(v, "mp3_path")
            vid = _insert("lesson_version", {**{k: v[k] for k in VERSION}, "lesson_id": lid, "version_no": 1,
                                             "published_at": db.now()}, c)
            db.run("UPDATE lesson SET current_version = :v WHERE id = :l", c, v=vid, l=lid)
            for s in les["sentences"]:
                sid = _insert("sentence", {**{k: s[k] for k in SENTENCE}, "version_id": vid}, c)
                for a in s["audio"]:
                    put(a, "audio_path")
                    _insert("sentence_audio", {**{k: a[k] for k in AUDIO}, "sentence_id": sid}, c)
            for w in les["vocabulary"]:
                put(w, "audio_path")
                _insert("vocabulary", {**{k: w[k] for k in VOCAB}, "version_id": vid}, c)
    return len(pack["lessons"])


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "export":
        sys.exit(__doc__)
    print(f"{export(Path(sys.argv[2]))} lessons exported to {sys.argv[2]}")
