"""The lessons that ship with the install package: content only, never school data."""
from englishlab import config, db, files, lesson_pack, lessons, seed
from englishlab.security import Who


def _lesson(title, staff_id, publish):
    p = lessons.LessonIn(title=title, category="Spoken English", type="conversation",
                         sentences=[{"text": "Good morning.", "speaker": "A"}],
                         vocabulary=[{"word": "morning", "arabic": "صَبَاح", "urdu": "صبح"}])
    with db.tx() as c:
        lid = lessons.create_lesson(p, staff_id, c)
        if publish:
            db.run("""UPDATE lesson SET status='published', current_version=draft_version, draft_version=NULL
                      WHERE id=:i""", c, i=lid)
            db.run("UPDATE lesson_version SET published_by=:s WHERE lesson_id=:i", c, s=staff_id, i=lid)
    return lid


def test_pack_carries_lessons_without_school_data(tmp_path):
    config.reload(tmp_path / "school")
    db.reset()
    staff = db.run("INSERT INTO staff(display_name, pin_hash, role) VALUES ('Secret Teacher','x','admin')")
    db.run("""INSERT INTO student(student_id, full_name, name_key, dob, madrasa, created_at)
              VALUES ('S1','Secret Student','secret student','2010-01-01','M',:n)""", n=db.now())
    db.run("INSERT INTO arabic_term(term, arabic) VALUES ('Quran','القُرْآن')")
    lid = _lesson("Greetings", staff, publish=True)
    _lesson("Unfinished draft", staff, publish=False)
    db.run("INSERT INTO category(name, ord) VALUES ('Final review', 2000)")     # sorted after the lessons
    sid = db.scalar("""SELECT s.id FROM sentence s JOIN lesson l ON l.current_version=s.version_id
                       WHERE l.id=:i""", i=lid)
    clip = files.content_dir(lid, 1) / "s001_kokoro.ogg"
    clip.write_bytes(b"audio")
    (files.content_dir(lid, 1) / "old_unused.ogg").write_bytes(b"old")
    db.run("""INSERT INTO sentence_audio(sentence_id, voice, audio_path, audio_ms, word_times, text_hash)
              VALUES (:s,'kokoro',:p,500,'[]','h')""", s=sid, p=files.rel(clip))

    pack = tmp_path / "pack"
    assert lesson_pack.export(pack) == 1

    everything = b"".join(p.read_bytes() for p in pack.rglob("*") if p.is_file())
    assert b"Secret" not in everything
    assert "Unfinished draft".encode() not in everything
    assert not list(pack.rglob("old_unused.ogg"))

    config.reload(tmp_path / "fresh")
    db.reset()
    seed.run()                                  # as at install: seeds "Final review" first
    assert lesson_pack.load(pack) == 1
    assert [r["name"] for r in db.rows("SELECT name FROM category ORDER BY ord")] == ["Spoken English", "Final review"]
    got = db.row("""SELECT l.status, v.title, v.published_by, c.name AS category, a.audio_path, w.arabic
                    FROM lesson l JOIN category c ON c.id=l.category_id
                    JOIN lesson_version v ON v.id=l.current_version
                    JOIN sentence s ON s.version_id=v.id JOIN sentence_audio a ON a.sentence_id=s.id
                    JOIN vocabulary w ON w.version_id=v.id""")
    assert (got["status"], got["title"], got["category"]) == ("published", "Greetings", "Spoken English")
    assert got["published_by"] is None and got["arabic"] == "صَبَاح"
    assert files.abs_path(got["audio_path"]).read_bytes() == b"audio"
    # the school's spelling wins over the built-in default of the same word
    assert db.scalar("SELECT arabic FROM arabic_term WHERE term='Quran'") == "القُرْآن"
    assert db.scalar("SELECT COUNT(*) FROM staff") == 0 and db.scalar("SELECT COUNT(*) FROM student") == 0

    assert lesson_pack.load(pack) == 0          # a second install never adds or changes lessons
    assert db.scalar("SELECT COUNT(*) FROM lesson") == 1
    db.reset()


def test_missing_pack_is_ignored(tmp_path):
    config.reload(tmp_path / "fresh")
    db.reset()
    assert lesson_pack.load(tmp_path / "nothing") == 0
    db.reset()
