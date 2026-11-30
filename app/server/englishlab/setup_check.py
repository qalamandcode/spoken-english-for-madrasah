"""One-time server setup and health check (run by deploy/1-install-server.bat).

- writes config.json (data folder on D:\\EnglishLab when a D: drive exists),
- makes the local certificate authority and the server certificate,
- checks that the speech model and George's voice load and work,
- writes the files for the student PCs into deploy/client-files.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import time
from pathlib import Path

from . import config


def _fixed_disk(root: str) -> bool:
    """True only for an internal hard disk (not a USB stick, DVD or network drive)."""
    try:
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(root) == 3      # DRIVE_FIXED
    except Exception:
        return False


def main() -> int:
    cfg_file = config.CONFIG_FILE
    if not cfg_file.exists():
        data = Path("D:/EnglishLab") if _fixed_disk("D:\\") else config.APP_DIR / "data"
        cfg_file.write_text(json.dumps({"data_root": str(data), "models_dir": str(config.APP_DIR / "models"),
                                        "https_port": 443, "http_port": 8080}, indent=2), encoding="utf-8")
        print(f"  Data folder: {data}")
    cfg = config.reload()
    print(f"  Data folder: {cfg.data_root}")
    print(f"  Models:      {cfg.models_dir}")

    print("[a] Certificate...")
    from . import certs
    ips = certs.make_server_cert()
    print("    made for", ", ".join(ips), "+ englishlab.local")

    print("[b] Database...")
    from . import db, lesson_pack, seed
    db.engine()
    seed.run()
    added = lesson_pack.load(config.APP_DIR / "lessons-pack")
    print(f"    ok ({added} lessons added)" if added else "    ok")

    print("[c] Speech recognition (Whisper base.en)...")
    if not (cfg.models_dir / "whisper-base.en").exists():
        print("    MISSING: the models folder is not complete.")
        return 1
    from .speech import asr
    asr._init(str(cfg.models_dir), "base.en", max(1, (os.cpu_count() or 4) // 2))
    print("    loaded")

    print("[d] George's voice (Kokoro)...")
    from . import engine
    t = time.time()
    audio, sr = engine.kokoro_say("Welcome to our madrasah.", "bm_george")
    tmp = cfg.data_root / "setup-check.ogg"
    engine._save_clip(audio, sr, tmp)
    res = asr.transcribe(str(tmp))
    tmp.unlink(missing_ok=True)
    print(f"    made a test sentence in {time.time() - t:.1f} s; recognition heard: \"{res['text']}\"")
    if "welcome" not in res["text"].lower():
        print("    WARNING: the test sentence was not heard as expected.")

    print("[e] Files for the student PCs...")
    out = config.APP_DIR / "deploy" / "client-files"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cfg.data_root / "certs" / "rootCA.cer", out / "rootCA.cer")
    shutil.copyfile(config.APP_DIR / "deploy" / "client-setup.bat", out / "client-setup.bat")
    lan = [i for i in ips if i != "127.0.0.1"]
    (out / "server-ip.txt").write_text((lan[0] if lan else "192.168.50.10") + "\n", encoding="ascii")
    print(f"    {out}  (server address written: {lan[0] if lan else 'none found'})")
    print(f"    This PC's name: {socket.gethostname()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
