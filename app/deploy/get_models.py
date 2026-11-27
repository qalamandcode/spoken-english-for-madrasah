"""Download the speech and voice models into app/models/ (for working from source).

    python app/deploy/get_models.py

The release zip already contains these files; this is only needed when you run Spoken English for Madrasah
from a git checkout. About 270 MB. Files that are already there are skipped.

- Whisper base.en (speech check), CTranslate2 build by Systran, MIT licence.
- Kokoro v1.0 int8 + voices (George's English voice), Apache-2.0 licence.
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

MODELS = Path(__file__).resolve().parent.parent / "models"
WHISPER = "https://huggingface.co/Systran/faster-whisper-base.en/resolve/main/"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"

FILES = [(WHISPER + f, MODELS / "whisper-base.en" / f)
         for f in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")]
FILES += [(KOKORO + f, MODELS / f) for f in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")]


def main() -> int:
    for url, dest in FILES:
        if dest.exists() and dest.stat().st_size > 0:
            print(f"have  {dest.relative_to(MODELS)}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        print(f"get   {dest.relative_to(MODELS)} ...", flush=True)
        urllib.request.urlretrieve(url, part)
        part.replace(dest)
    print(f"Models ready in {MODELS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
