"""Paths and start-up configuration.

Everything that must be known before the database opens lives in config.json next to
the app folder (data folder, models folder, ports). Everything else is in the
`setting` table and is edited by the admin in the app.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent          # app/server
APP_DIR = SERVER_DIR.parent                                    # app/
PROJECT_DIR = APP_DIR.parent
CONFIG_FILE = APP_DIR / "config.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"       # built frontend
FONTS_DIR = next((p for p in (APP_DIR / "assets" / "fonts", PROJECT_DIR / "assets" / "fonts") if p.exists()),
                 PROJECT_DIR / "assets" / "fonts")         # release package / source checkout

os.environ.setdefault("HF_HUB_OFFLINE", "1")                  # never reach the internet


@dataclass
class Config:
    data_root: Path
    models_dir: Path
    https_port: int = 443
    http_port: int = 8080
    silma_python: str | None = None    # python.exe of the separate SILMA environment
    silma_dir: Path | None = None      # folder with gen script, stubs and ref/george.wav


def _default_models() -> Path:
    for p in (APP_DIR / "models", PROJECT_DIR / "phase0" / "models"):
        if (p / "whisper-base.en").exists():
            return p
    return APP_DIR / "models"


def load() -> Config:
    raw = {}
    if CONFIG_FILE.exists():
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    env_data = os.environ.get("ENGLISHLAB_DATA")
    cfg = Config(
        data_root=Path(env_data or raw.get("data_root") or APP_DIR / "data"),
        models_dir=Path(os.environ.get("ENGLISHLAB_MODELS") or raw.get("models_dir") or _default_models()),
        https_port=int(raw.get("https_port", 443)),
        http_port=int(raw.get("http_port", 8080)),
        silma_python=raw.get("silma_python"),
        silma_dir=Path(raw["silma_dir"]) if raw.get("silma_dir") else None,
    )
    cfg.data_root.mkdir(parents=True, exist_ok=True)
    for sub in ("Content", "Students", "Exports", "Uploads"):
        (cfg.data_root / sub).mkdir(exist_ok=True)
    return cfg


CFG: Config = load()


def reload(data_root: Path | None = None) -> Config:
    """Used by tests to point the app at a temporary data folder."""
    global CFG
    if data_root is not None:
        os.environ["ENGLISHLAB_DATA"] = str(data_root)
    CFG = load()
    return CFG
