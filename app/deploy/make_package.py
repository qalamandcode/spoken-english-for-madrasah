"""Build the folder to copy to the lab server: dist/EnglishLab/.

Run on the development PC after `npm run build` in app/web:
    python app/deploy/make_package.py

Contents: server code with the built frontend, models (Whisper base.en, Kokoro), the SILMA
worker files, uv.exe, the deploy scripts, the guide, the licence and the fonts. Also writes
two zips: dist/SpokenEnglishForMadrasah-<version>.zip for the Releases page (no lessons),
and ...-with-lessons.zip for the school. The folder and the second zip carry the published
lessons of this PC (lessons-pack); a new install loads them. Never publish those two.
Not included: students, staff, recordings, activity, settings, config.json, certificates, server logs, the SILMA reference voice,
.venv and caches. Every install starts empty and makes its own.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
ROOT = APP.parent
OUT = ROOT / "dist" / "EnglishLab"
SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", "data", "client-files", "node_modules", "tests", ".cache"}
SKIP_FILES = {"server-log.txt", "george.wav"}
SKIP_SUFFIXES = {".pem", ".key", ".cer", ".crt", ".pyc", ".log", ".db", ".db-wal", ".db-shm"}


def copy_tree(src: Path, dst: Path) -> None:
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.is_file() and (p.name in SKIP_FILES or p.suffix.lower() in SKIP_SUFFIXES):
            continue
        t = dst / rel
        if p.is_dir():
            t.mkdir(parents=True, exist_ok=True)
        else:
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, t)


def main() -> int:
    static = APP / "server" / "englishlab" / "static" / "index.html"
    if not static.exists():
        print("Build the frontend first: cd app/web && npm run build")
        return 1
    models_src = APP / "models" if (APP / "models").exists() else ROOT / "phase0" / "models"
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    copy_tree(APP / "server", OUT / "server")
    copy_tree(APP / "deploy", OUT / "deploy")
    copy_tree(APP / "silma", OUT / "silma")
    copy_tree(APP / "tools", OUT / "tools")
    (OUT / "models").mkdir()
    for name in ("whisper-base.en", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        s = models_src / name
        if s.is_dir():
            copy_tree(s, OUT / "models" / name)
        else:
            shutil.copy2(s, OUT / "models" / name)
    shutil.copy2(APP / "README.md", OUT / "README.md")
    for f in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(ROOT / f, OUT / f)
    copy_tree(ROOT / "assets" / "fonts", OUT / "assets" / "fonts")
    for t in ("students.csv", "students.xlsx", "lessons.xlsx", "IMPORT_GUIDE.md"):
        src = ROOT / "import-templates" / t
        if src.exists():
            (OUT / "import-templates").mkdir(exist_ok=True)
            shutil.copy2(src, OUT / "import-templates" / t)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"Package ready: {OUT}  ({size / 1e6:.0f} MB)")
    version = re.search(r'^version = "([^"]+)"', (APP / "server" / "pyproject.toml").read_text(), re.M).group(1)
    name = str(OUT.parent / f"SpokenEnglishForMadrasah-{version}")

    def zip_to(base: str) -> None:
        z = shutil.make_archive(base, "zip", OUT.parent, OUT.name)
        print(f"Zip ready: {z}  ({Path(z).stat().st_size / 1e6:.0f} MB)")

    zip_to(name)                     # public release: made before the lessons go in
    subprocess.run([str(APP / "tools" / "uv.exe"), "run", "--frozen", "--directory", str(APP / "server"),
                    "python", "-m", "englishlab.lesson_pack", "export", str(OUT / "lessons-pack")], check=True)
    zip_to(name + "-with-lessons")
    print("Copy this whole folder to the server PC (for example to C:\\EnglishLab), then run")
    print("deploy\\1-install-server.bat as administrator.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
