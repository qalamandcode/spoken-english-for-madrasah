# Spoken English for Madrasah

**A free, offline spoken-English lab for schools and madrasas.**

One computer acts as the server. Every other computer in the room opens Spoken English for Madrasah in Chrome or Edge, with no installation on the student PCs. After the one-time setup the internet is never needed again, so it works in places with poor or no connection.

Students listen to a sentence, record themselves saying it, and see straight away which words came through clearly. Teachers build the lessons, listen to recordings, leave comments and follow each student's progress.

Made for madrasa students learning English, and free for every school in the world.

---

## What it does

**For students**
- **Listen and repeat.** Press Play: each word lights up as it is spoken. Press Record and say it the same way.
- **Clear feedback, no scores.** After each recording the sentence is shown with words that were unclear in amber and words that were not heard in red. Tap a word to hear it again.
- **Conversations.** Listen to the whole dialogue, take one part in a role-play, then revise.
- **Voices.** A natural British English voice ("George"), the teacher's own recording, or George speaking with an Arabic accent, chosen per lesson.
- **Help in their language.** Every screen has a help note. It comes in English, and the admin can add Urdu, Hindi, Bengali, Tamil, Telugu or Kannada; each student sees their own language.
- **My recordings and My report.** Students hear their own attempts and see how much they have practised.
- Logs in with **name and date of birth**, no password to forget.

**For teachers**
- **Lesson builder.** Paste the text and the app splits it into sentences. Add audio with George's voice, or upload your own MP3 and tap to mark where each sentence starts. Add key words and guidance.
- **Import** students from CSV and lessons from Excel.
- **Review recordings.** Hear each attempt with the same highlights the student saw, write a comment, ask for another try.
- **Reports** with Excel export: all students, low practice, activity ranking, per lesson, trends. Every listen of every sentence is counted.
- **Backup** to a USB drive with one button.

**Private by design:** speech is checked on the server in the room (Whisper), voices are made on the server (Kokoro), and no recording or name ever leaves the building.

---

## Download and install

You need:
- **One server PC:** Windows 10 or 11, 8 GB RAM (16 GB is better for a big class), about 2 GB free disk space.
- **Student PCs:** any Windows PC with Chrome or Edge version 109 or later, and a headset with a microphone. Chrome 109 is the last version for Windows 7, so Windows 7 PCs should work, but this has not been tested in a lab yet.
- A network between them: a cable switch, a router, or Wi-Fi.
- The internet on the server **once**, for about 10 minutes during setup.

### Steps

1. Download **`SpokenEnglishForMadrasah-<version>.zip`** from the [Releases page](../../releases/latest).
2. Unzip it on the server PC, for example to `C:\EnglishLab`.
3. Right-click `deploy\1-install-server.bat` and choose **Run as administrator**. Wait until it says it is finished.
4. Open **`https://englishlab.local/`** on the server and create the admin account (a name and a 6-digit PIN).
5. Copy the folder `deploy\client-files` to a USB stick. On each student PC, right-click `client-setup.bat`, choose **Run as administrator** and answer its two questions.
6. Students open **Spoken English for Madrasah** from their desktop.

The full guide, with every screen and every setting, is in **[app/README.md](app/README.md)**. The formats for importing students and lessons are in **[import-templates/IMPORT_GUIDE.md](import-templates/IMPORT_GUIDE.md)**.

---

## Your first lesson

A new install starts empty. Log in as admin or teacher:
1. **Students:** add a few students, or import `import-templates/students.csv` to try it.
2. **Lessons → New lesson:** give it a title, paste a short text, choose **George's voice**, and publish. The voices are made on the server in a few seconds per sentence.
3. Log in on a student PC with a student's name and date of birth, and try it.

You can also import many lessons at once from `import-templates/lessons.xlsx`.

---

## The optional Arabic-accent voice

George can also speak with an Arabic accent using SILMA TTS. It is optional and slow (1–2 minutes per sentence, made in the background). Setup is in [app/README.md, section 4](app/README.md#4-the-arabic-voice-silma).

---

## For developers

The server is Python (FastAPI, SQLite) and the screens are React + TypeScript. See **[CONTRIBUTING.md](CONTRIBUTING.md)** to run it from source, run the tests and build the release zip.

Contributions are welcome: lessons, translations of the help text, bug reports and fixes.

---

## Licence

Spoken English for Madrasah is free software under the **GNU Affero General Public License v3.0** ([LICENSE](LICENSE)). You may use it, share it and change it. If you change it and let others use your changed version, you must share your changes under the same licence.

Third-party parts keep their own licences: see [THIRD_PARTY.md](THIRD_PARTY.md).
