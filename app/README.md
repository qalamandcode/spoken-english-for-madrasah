# Spoken English for Madrasah: setup and user guide

The offline spoken-English app for a school or madrasa computer lab. One **server PC** holds everything; the lab PCs open it in Chrome or Edge. The internet is never used after the server is set up.

This guide covers installing and using the app. To work on the code, see `../CONTRIBUTING.md`.

---

## 1. Install on the server PC (once)

You need: the server PC (Windows 10 or 11, 8 GB RAM), administrator rights, and the internet **once**, for about 10 minutes.

1. Download `SpokenEnglishForMadrasah-<version>.zip` from the project's Releases page and unzip it on the server, for example to `C:\EnglishLab`.
   - Keep the folder name and path short, with no special characters.
   - A school's own package (`...-with-lessons.zip`) also carries its lessons. A new install adds them; students and teachers are added in the app.
2. Right-click `deploy\1-install-server.bat` and choose **Run as administrator**. It does these steps:
   - installs Python and the libraries inside the folder (this is the only step that needs the internet);
   - creates the data folder: `D:\EnglishLab` if the PC has a D: drive, otherwise `EnglishLab\data`;
   - makes the lab's security certificate;
   - checks the speech recognition and George's voice;
   - opens the firewall for ports 443 and 8080;
   - sets the server to start by itself whenever the PC starts. It restarts by itself if it stops.
3. Open `https://englishlab.local/` on the server. The first time, the app asks you to create the **admin account** (a name and a 6-digit PIN). There is no default PIN.
4. In the app, go to **Teachers** and add each teacher with a 4–6 digit PIN.

Other scripts:
- `deploy\2-start-server.bat` runs the server in a window instead.
- `deploy\3-stop-server.bat` stops it.
- If something goes wrong, the server's messages are in `deploy\server-log.txt`.

### Server address

Give the server a fixed address so the student PCs can always find it:
- **Lab cable network (a switch, no router):** set the server to `192.168.50.10`, mask `255.255.255.0`. `client-setup.bat` then gives each student PC `192.168.50.<seat number + 10>`.
- **Router or Wi-Fi:** in the router's settings, reserve one address for the server.

If your router already uses `192.168.50.x`, pick another range for the cable plan and edit the address in `client-setup.bat`.

## 2. Set up each student PC (once per PC)

1. After step 1, the server has a folder `deploy\client-files` with three files: `client-setup.bat`, `rootCA.cer` and `server-ip.txt`. Copy the folder to a USB stick.
2. On the student PC, right-click `client-setup.bat` and choose **Run as administrator**. It asks two things:
   - **The server address.** Press Enter to use the one in `server-ip.txt`.
   - **How the PC is connected.** Choose **1** for a lab cable with a fixed address; it asks for the seat number. Choose **2** for an automatic address (Wi-Fi or a router).
3. The script then:
   - trusts the lab certificate;
   - points the name `englishlab.local` to the server;
   - allows the microphone and camera for the app in Chrome and Edge;
   - puts an **Spoken English for Madrasah** shortcut on the desktop.
4. Close every browser window, then open **Spoken English for Madrasah** from the desktop.

The student PC needs Chrome or Edge, version 109 or later. Windows 7's last version, 109, works.

## 3. Daily use

**Teachers**
- **Students:** add students one by one, or **Import CSV**. The CSV format is in `import-templates/IMPORT_GUIDE.md`. Before saving, the app lists names that look like the same person.
- **Lessons:** **New lesson**, or **Import lessons** from `lessons.xlsx`, or from a zip of the workbook plus an `audio` folder. A lesson is built in steps:
  1. Details.
  2. Sentences: paste the text and the app splits it.
  3. Audio: George's voice, your MP3 with tap-to-mark times, or text only.
  4. Words.
  5. Guidance.
  6. Publish.

  Editing a published lesson makes a new version. Students keep the old version until you publish.
  - **Archive** hides a lesson from students. Only the admin can **delete** one, and only if no student has used it. A category can be deleted when it has no lessons.
- **Recordings to review:** listen, see the same highlights the student saw, write a comment, and tick "practise again".
- **Reports:** all students, low practice, activity ranking, per lesson and trends. Each report has **Export to Excel**. Every student also has `Students\<ID>\Activity\Activity.xlsx`, which is made again after each session.
- **Backup:** choose a USB drive and press **Back up now**. The app asks before updating an old backup. Backups are never made automatically.

**Students** log in with their name and date of birth, with no password.
- In **Lessons**, they press **Play** (each word lights up as it is spoken), then **Record**, then see their sentence with unclear words in **amber** and unheard words in **red**. There is no score anywhere.
- Conversation lessons also have Listen, Role-play and Revise.
- The **Voice** dropdown switches between George's English voice and George's Arabic voice, and, for lessons with the teacher's own MP3, the teacher's recording.

**Admin only:**
- Teachers.
- Settings, such as the recording limit, disk warning levels and how sure the speech check must be.
- Help text in the 6 languages.
- Archived recordings and permanent delete.
- Voices and words: Arabic terms, the English-voice spellings, accepted spellings, and the Arabic voice switch.
- Restore from a backup.

## 4. The Arabic voice (SILMA)

The Arabic voice is a separate Python environment (torch and silma-tts). It takes 1–2 minutes per sentence. The app works fully without it: students hear the English voice until each Arabic clip is ready.

To switch it on:
1. Install the SILMA environment on the server, while the internet is connected. Run one test sentence so the SILMA and Vocos models are downloaded into the Hugging Face cache. After that, the worker runs with the internet blocked.
2. Add these two lines to `config.json`:
   ```json
   "silma_python": "C:\\path\\to\\silma-env\\Scripts\\python.exe",
   "silma_dir": "C:\\EnglishLab\\silma"
   ```
3. Restart the server.
4. In **Voices and words**, tick **Make Arabic-voice clips in the background**. It is best done after class hours.

SILMA copies the voice in `silma\ref\george.wav`, a 5–10 second sample; `silma\ref\george.txt` holds the words spoken in it. If the wav is missing, the app makes it from George's English voice the first time SILMA starts. To use your own teacher's voice instead, replace both files with a clear recording and its exact words.

## 5. Status: what has been tested

Spoken English for Madrasah is new. Before you rely on it for a whole school, try it with one class.

**Tested on the development PC:**
- 26 automatic server tests: the lessons packed with the install, logins, PIN lockout, idle logout, CSV and lesson import, lesson versions, recordings and highlights, feedback, reports and Excel, the video review, the disk-full block, backup and restore, and students not seeing each other's data.
- The real speech and voice models: George's voice made a lesson, word timings were made, and a recording was checked in about 1 second.
- The release package installed its own Python, passed the setup check and ran over HTTPS.
- A teacher's own MP3 lesson, the Arabic voice (with the internet blocked), and reports with 500 students and 30,000 recordings (under 0.2 s each).
- Every student, teacher and admin screen, in the browser.

**Not tested yet in a real lab:**
- Real microphones and webcams on many student PCs at once.
- Windows 7 student PCs.
- The install scripts run as administrator on a brand-new server, and the start-up task that starts the server with the PC.
- Running a full day with the internet cable unplugged.
- The Arabic voice on a lab server.
- How sure the speech check should be for your students. The admin can change it in **Settings**.

Please report problems on the project's Issues page.

## 6. Working on the code

See `../CONTRIBUTING.md`.
