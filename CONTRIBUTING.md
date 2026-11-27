# Contributing to Spoken English for Madrasah

Thank you for helping. Lessons, translations of the help text, bug reports and code are all welcome.

- **Found a problem?** Open an issue. Say what you did, what you expected, and what happened. Add a screenshot and the end of `deploy\server-log.txt` if you can. Never post students' names or recordings.
- **Have a translation?** The help texts are in `app/server/englishlab/seed.py` (`HELP_EN`). Open an issue or a pull request with your language.
- **Changing code?** Open a pull request. Keep each one to one change, and make sure the tests pass.

## Layout

```
app/server    Python 3.12, FastAPI, SQLite. The speech check (faster-whisper) and the voices (Kokoro).
app/web       React 18 + TypeScript, built with Vite into app/server/englishlab/static.
app/silma     The optional Arabic-accent voice worker (runs in its own Python environment).
app/deploy    Windows install scripts, get_models.py and make_package.py.
assets/fonts  Urdu (Jameel Noori Nastaleeq) and Arabic (KhatalFaa) fonts.
import-templates  CSV and Excel templates for importing students and lessons.
```

## Run from source (Windows)

You need [uv](https://docs.astral.sh/uv/) and Node.js 20 or later.

```powershell
# 1. Models (about 270 MB, once)
python app\deploy\get_models.py

# 2. Screens
cd app\web
npm install
npm run build
cd ..\..

# 3. Server, without HTTPS, on http://127.0.0.1:8000
uv run --directory app\server python -m englishlab.run --dev
```

The development data goes into `app\data` (ignored by git). Delete that folder to start fresh.

While changing screens, `npm run dev` in `app\web` serves them with live reload and forwards `/api` to the server on port 8000.

## Tests

```powershell
uv run --directory app\server pytest
```

Set `REAL_MODELS=1` first to also run the test that uses the real Whisper and Kokoro models.

## Build the release zip

1. Put `uv.exe` (from the [uv releases](https://github.com/astral-sh/uv/releases), `uv-x86_64-pc-windows-msvc.zip`) in `app\tools\`.
2. Build the screens (`npm run build` in `app\web`) and get the models.
3. Run:

```powershell
python app\deploy\make_package.py
```

It writes `dist\EnglishLab\` and `dist\SpokenEnglishForMadrasah-<version>.zip`. The zip holds no school data, no certificates and no settings: every install starts empty and makes its own.

## Principles

- **Offline after setup.** Nothing may call the internet while the app runs.
- **No scores.** Students see which words were clear, unclear or not heard, never a number or a grade.
- **Plain words.** The users are students learning English and busy teachers. Short sentences, no jargon.
- **Old PCs.** Student screens must work in Chrome 109.
