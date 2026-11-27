# Bulk import guide

There are two kinds of import:

| What | File | Template |
|---|---|---|
| Students | One CSV file | `students.csv` |
| Lessons | One Excel workbook, plus an `audio` folder for MP3 lessons, zipped together | `lessons.xlsx` |

The app checks the whole file before saving anything. If any row has an error, nothing is imported. The app shows a list of errors with the sheet name and row number, so you can fix them and import again.

---

## 1. Students (`students.csv`)

### Columns

| Column | Required | Format / allowed values | Notes |
|---|---|---|---|
| `name` | Yes | Text | Full name as the student will see it at login. |
| `dob` | Yes | `DD-MM-YYYY` or `YYYY-MM-DD` | Date of birth. Used with the name to log in. |
| `father_name` | Only if needed | Text | Needed only when two students have the same name and date of birth. |
| `madrasa` | Yes | Text | Madrasa name. |
| `student_id` | No | Letters, digits, `-` (max 20) | The madrasa's own registration number. If blank, the app makes one (e.g. `S00042`). It must be unique and can never change. |
| `help_language` | No | `en`, `ur`, `ta`, `te`, `kn`, `bn`, `hi` | Language for help text. Blank means English. The student can change it later. |
| `email` | No | Text | |
| `phone` | No | Digits, `+`, spaces | |

The first line must be the column names exactly as above. Columns can be in any order. Optional columns can be left out.

### Example

```csv
name,dob,father_name,madrasa,student_id,help_language,email,phone
Mohammed Faiz,14-03-2008,,Jamia Example,JE-2025-001,ur,,
Abdul Rahman,02-11-2007,Abdul Kareem,Jamia Example,JE-2025-002,ta,,9876543210
Abdul Rahman,02-11-2007,Syed Ismail,Jamia Example,,te,,
```

The last two rows show why `father_name` exists. Both students are "Abdul Rahman" with the same date of birth. The father's name tells them apart at login.

### How to make it in Excel

1. Open `students.csv` in Excel and fill one student per row.
2. Type the dates as text, for example `14-03-2008`. If Excel changes how they look, format the `dob` column as **Text** first.
3. Use **File → Save As → CSV UTF-8 (Comma delimited)**. Plain "CSV" breaks Urdu and Tamil names.

### What the app checks

- Required columns are present and not blank.
- The date is real and the age is 10 to 40.
- `student_id` is not already used, in the file or in the app.
- **Look-alike report:** before saving, the app lists rows that may be the same person. Examples are "Mohd Faiz" vs "Mohammed Faiz" with the same date of birth. The teacher ticks keep or skip for each one.
- If the same name and date of birth appear with no `father_name`, the row is rejected.

---

## 2. Lessons (`lessons.xlsx` + `audio` folder)

### What to send

Zip these together:

```
lessons_import.zip
  lessons.xlsx
  audio/
    greeting_guest.mp3
    airport_checkin.mp3
```

The `audio` folder is needed only for lessons that use your own MP3.

The workbook has **three sheets**: `Lessons`, `Sentences` and `Vocabulary`. They are linked by `lesson_key`, a short code you choose, such as `L001`. The code only links the rows in this file. The app gives each lesson its own permanent Lesson ID.

### Sheet `Lessons`: one row per lesson

| Column | Required | Allowed values | Notes |
|---|---|---|---|
| `lesson_key` | Yes | e.g. `L001` | Unique within this file. |
| `title` | Yes | Text | |
| `category` | Yes | Text | A new category is created if it does not exist yet. |
| `type` | Yes | `practice` or `conversation` | `practice` is a list of sentences. `conversation` is a dialogue between two speakers, used for role-play and revise. A `conversation` with `audio_source` = `none` has practice only, because role-play needs a voice for the other speaker. The video review lesson is made in the app, not imported. |
| `difficulty` | Yes | `Beginner`, `Intermediate`, `Advanced` | |
| `audio_source` | Yes | `tts`, `mp3`, `none` | `tts` makes the instructor voice (George) for each sentence. `mp3` uses your file. `none` makes a text-only lesson. |
| `audio_file` | If `mp3` | File name in `audio/` | e.g. `greeting_guest.mp3` |
| `accent` | No | `British`, `American`, `Indian`, `Other` | For `mp3` lessons. `tts` lessons are always British. |
| `description` | No | Text | Shown under the title. |
| `guidance` | No | Formatted text, see below | The guidance panel: notes on difficult words, pronunciation tips and context. |

### Sheet `Sentences`: one row per sentence

| Column | Required | Allowed values | Notes |
|---|---|---|---|
| `lesson_key` | Yes | A key from `Lessons` | |
| `order` | Yes | 1, 2, 3, … | Order within the lesson. |
| `text` | Yes | English sentence | |
| `speaker` | For `conversation` | `A` or `B` | In role-play, the student speaks one side and the app speaks the other. Then they swap. |
| `start` | For `mp3` | Seconds, e.g. `12.5` | Where the sentence starts in the MP3. |
| `end` | For `mp3` | Seconds, e.g. `15.2` | Must be after `start`. |

Times are plain seconds with decimals (`75.3` means 1 min 15.3 s), so Excel will not change them into clock times. You can also leave `start` and `end` blank and set them later in the lesson editor, where you listen and click to mark each sentence.

### Sheet `Vocabulary`: one row per word

| Column | Required | Notes |
|---|---|---|
| `lesson_key` | Yes | |
| `word` | Yes | English word or phrase. |
| `arabic` | No | Arabic meaning, shown right-to-left. |
| `urdu` | No | Urdu meaning, shown right-to-left. |
| `example` | No | An example sentence in English. |

### Formatting the `guidance` text

Excel cells cannot hold bold or lists, so use these simple marks. The app shows them formatted.

| You type | The student sees |
|---|---|
| `**word**` | **word** (bold) |
| `*word*` | *word* (italic) |
| `- ` at the start of a line | a bullet point |
| A new line (Alt+Enter in Excel) | a new line |

Example cell:

```
**Madrasah** is said ma-DRA-sah, not "mad-rass".
- Say **Assalamu alaikum** slowly, in two parts.
- "Ustadh" means teacher; use it before the name.
```

After import you can also edit the guidance in the lesson editor, with bold, italic and list buttons.

### What happens on import

1. The app checks every sheet. Examples of what it checks:
   - every sentence and word has a `lesson_key` that exists in `Lessons`;
   - every `mp3` lesson has its file in `audio/`;
   - `end` comes after `start`, and neither is longer than the MP3;
   - `conversation` lessons have a speaker on every row.
2. Imported lessons are **not published**. They appear in the editor so the teacher can preview them.
3. For `tts` lessons, the app makes the voice clips in the background. The teacher listens to them in the preview.
4. The teacher presses **Publish** for each lesson.
5. If a lesson with the same title already exists in the same category, the app asks whether to skip it or import it as a separate lesson. It never overwrites an existing lesson.
